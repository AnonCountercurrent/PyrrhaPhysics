"""Settings for a contiguous range of a reviewed pose capture."""
from PySide2 import QtCore, QtWidgets

from . import clip_meta
from .fit_dialog import ERRORS, distance, info
from .i18n import left_to_right, tr
from .locate import selected_vertices
from .pose_report import label
from .widgets import button, fit_caption, row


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
        # Maya draws this arrow on the left even in a right-to-left dock.
        self.more.setLayoutDirection(QtCore.Qt.LeftToRight)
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
        self.correction.setToolTip("仅限制帧间子步相对线性插值的修正量，单位为 mm。")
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
        form.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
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
            self.translate_controls()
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

    def translate_controls(self):
        if self.request:
            self.title.setText(tr("{}  →  {}    ·    已采集 {} 帧").format(
                label(self.request.source), label(self.request.shape), len(self.request.capture.info["frames"])))
        self.count.setText(tr("{:,} 点").format(len(self.locked)))
        self._caption(self.more.width())

    def expand(self, opened):
        self.form.setVisible(opened)
        self.more.setArrowType(QtCore.Qt.DownArrow if opened else QtCore.Qt.RightArrow)

    def _edit(self, *_):
        self.count.setText(tr("{:,} 点").format(len(self.locked)))
        self.count.setToolTip(", ".join(map(str, self.locked[:100])))
        self.clear.setEnabled(bool(self.locked))
        self._caption(self.more.width())
        self.edited.emit()

    def pick(self):
        try:
            req = self.request
            self.locked = tuple(selected_vertices(req.shape, req.capture.info["receiver"]["vertices"],
                                                  tr("请只选当前接收低模的顶点。")))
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

    def _caption(self, width):
        first, last = self.first.value(), self.last.value()
        title = tr("拟合设置   ·   {} 至 {} 帧").format(first, last)
        span = left_to_right("{} – {}".format(first, last))
        short = tr("拟合设置") + "  ·  " + span
        metrics = self.more.fontMetrics()
        room = width - 2 * metrics.height() - 12
        label = next((s for s in (title, short) if metrics.horizontalAdvance(s) <= room), span)
        self.more.setText(label)
        self.more.setToolTip(title)
        self.more.setAccessibleName(title)

    def arrange(self, width):
        if self.request:
            self._caption(width)
        fit_caption(self.lock, width)
        fit_caption(self.refine, width - self.fontMetrics().height())
        need = sum(w.minimumSizeHint().width() for w in (self.lock, self.count, self.clear))+32
        self.locks.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < need else QtWidgets.QBoxLayout.LeftToRight)
