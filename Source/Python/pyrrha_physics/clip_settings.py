"""Settings for a contiguous range of a reviewed pose capture."""
from PySide2 import QtCore, QtWidgets

from . import clip_meta
from .fit_dialog import ERRORS, distance, info
from .locate import selected_vertices
from .pose_report import label
from .widgets import button, row


def longest(frames):
    start = 0
    best = (frames[0], frames[0])
    for i, t in enumerate(frames):
        if i and frames[i-1]+1 != t:
            start = i
        if t-frames[start] > best[1]-best[0] and i-start < 4096:
            best = (frames[start], t)
    return best


def frame():
    field = QtWidgets.QSpinBox()
    field.setKeyboardTracking(False)
    field.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
    field.setMinimumWidth(50)
    return field


class Settings(QtWidgets.QWidget):
    edited = QtCore.Signal()
    invalid = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.request = None
        self.locked = ()
        self.title = info()
        self.title.setStyleSheet("font-weight: bold;")
        self.more = QtWidgets.QToolButton()
        self.more.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.more.setAutoRaise(True)
        self.more.setCheckable(True)
        self.more.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.more.setText("拟合设置")
        self.first, self.last = frame(), frame()
        self.clearance = distance(1., 1000.)
        self.budget = distance(80., 10000.)
        self.maximum = distance(5., 10000.)
        self.correction = distance(1.5, 1.5)
        self.correction.setToolTip("仅限制帧间子步相对线性插值的修正量，单位为毫米。")
        self.refine = QtWidgets.QCheckBox("精细拟合（耗时更长）")
        self.lock = button("锁定所选低模点", self.pick)
        self.clear = button("清空", self.forget)
        self.count = QtWidgets.QLabel()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.title)
        layout.addWidget(self.more)
        self.form = QtWidgets.QWidget()
        layout.addWidget(self.form)
        form = QtWidgets.QFormLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        bounds = row(self.first, QtWidgets.QLabel("至"), self.last)
        bounds.setStretch(0, 1)
        bounds.setStretch(2, 1)
        form.addRow("连续区间", bounds)
        form.addRow("最小间隙", self.clearance)
        form.addRow("位移预算", self.budget)
        form.addRow("P95 上限", self.maximum)
        form.addRow("子步修正上限", self.correction)
        form.addRow(self.refine)
        self.locks = row(self.lock, self.count, self.clear)
        form.addRow(self.locks)
        self.more.toggled.connect(self.expand)
        self.more.setChecked(True)
        self.refine.toggled.connect(self._edit)
        for field in (self.first, self.last, self.clearance, self.budget, self.maximum, self.correction):
            field.valueChanged.connect(self._edit)

    def bind(self, request, previous):
        self.blockSignals(True)
        self.request = request
        try:
            if not request:
                return
            doc = request.capture.info
            frames = doc["frames"]
            a, b = longest(frames)
            prior = previous or {}
            self.title.setText("{}  →  {}    ·    已采集 {} 帧".format(
                label(request.source), label(request.shape), len(frames)))
            self.title.setToolTip("{}\n{}\n{}".format(request.source, request.shape, doc["id"]))
            self.first.setRange(frames[0], frames[-1])
            self.last.setRange(frames[0], frames[-1])
            self.first.setValue(prior.get("firstFrame", a))
            self.last.setValue(prior.get("lastFrame", b))
            self.clearance.setValue(prior.get("clearanceMm", 1.))
            self.budget.setValue(prior.get("budgetMm", 80.))
            self.maximum.setValue(prior.get("maximumP95Mm", 5.))
            self.correction.setValue(prior.get("maxCorrectionMm", 1.5))
            self.refine.setChecked(prior.get("refinement") == "bind-area")
            self.locked = prior.get("locked", ())
            self._edit()
            self.more.setChecked(not previous)
        finally:
            self.blockSignals(False)

    def expand(self, opened):
        self.form.setVisible(opened)
        self.more.setArrowType(QtCore.Qt.DownArrow if opened else QtCore.Qt.RightArrow)

    def _edit(self, *_):
        self.count.setText("{:,} 点".format(len(self.locked)))
        self.count.setToolTip(", ".join(map(str, self.locked[:100])))
        self.clear.setEnabled(bool(self.locked))
        self.more.setText("拟合设置   ·   {} 至 {} 帧".format(self.first.value(), self.last.value()))
        self.more.setToolTip(self.more.text())
        self.edited.emit()

    def pick(self):
        try:
            req = self.request
            self.locked = tuple(selected_vertices(req.shape, req.capture.info["receiver"]["vertices"],
                                                  "请只选当前接收低模的顶点。"))
            self._edit()
        except ERRORS as exc:
            self.invalid.emit(str(exc))

    def forget(self):
        self.locked = ()
        self._edit()

    def values(self):
        return dict(first=self.first.value(), last=self.last.value(), correction=self.correction.value(),
                    clearance=self.clearance.value(), budget=self.budget.value(), maximum=self.maximum.value(),
                    locked=self.locked, refine=self.refine.isChecked())

    def validated(self):
        return clip_meta.options(self.request.capture.info, **self.values())

    def matches(self, job):
        if not self.request or job.request is not self.request or not job.submission:
            return False
        p = job.submission
        return self.values() == dict(first=p["firstFrame"], last=p["lastFrame"], correction=p["maxCorrectionMm"],
                                     clearance=p["clearanceMm"], budget=p["budgetMm"], maximum=p["maximumP95Mm"],
                                     locked=p["locked"], refine=p["refinement"] == "bind-area")

    def arrange(self, width):
        policy = QtWidgets.QFormLayout
        self.form.layout().setRowWrapPolicy(policy.WrapAllRows if width < self.fontMetrics().horizontalAdvance(
            "子步修正上限  10000.000 mm  ")+60 else policy.DontWrapRows)
        need = sum(w.minimumSizeHint().width() for w in (self.lock, self.count, self.clear))+32
        self.locks.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < need else QtWidgets.QBoxLayout.LeftToRight)
