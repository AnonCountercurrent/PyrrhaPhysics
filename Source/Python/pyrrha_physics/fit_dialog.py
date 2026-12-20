"""Review one checked snapshot, fit asynchronously and approve a static shape."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import fit_run
from .locate import selected_vertices
from .pose_report import hint, label
from .widgets import button, combo, description, row

ERRORS = (TypeError, ValueError, KeyError, RuntimeError, OSError)
STALE = "场景、衣件或输出设置已变，请返回姿势烘焙页重新采集并检查。"


def distance(value, maximum):
    field = QtWidgets.QDoubleSpinBox()
    field.setDecimals(3)
    field.setRange(.001, maximum)
    field.setValue(value)
    field.setSingleStep(.1 if value < 5 else 1)
    field.setSuffix(" mm")
    field.setKeyboardTracking(False)
    return field


def result_text(doc):
    report, settings = doc["report"], doc["request"]
    after, final = report["after"], report["final"]
    errors = [report[key]["p95Mm"] for key in ("before", "unconstrained", "after")]
    points = "触及预算 {:,} 点".format(final["atBudget"])
    self_gap = final["self"]
    body = final["targets"]
    caption = "通过" if doc["accepted"] else "超限 · 未生成点列"
    lines = [
        "{}    P95  {:.3f} mm    上限 {:g} mm".format(caption, errors[-1], settings["maximumP95Mm"]),
        "原低模、无约束、最终 P95（mm）",
        "{:.3f}   →   {:.3f}   →   {:.3f}".format(*errors),
        "最大偏差 {:.3f} mm · 高模点 {}".format(after["maximumMm"], after["worst"]),
        "最大位移 {:.3f} mm · 低模点 {}".format(final["movementMm"], final["furthest"]),
        "{} · 锁定 {:,} 点".format(points, len(settings["locked"])),
        "最小间隙    自身 {}    身体 {}".format(
            "{:.4f} mm".format(self_gap["mm"]) if self_gap else "无分离面",
            "{:.4f} mm".format(min(item["mm"] for item in body)) if body else "无目标")]
    if "refinement" in report:
        detail = report["refinement"]
        base = detail["baseline"]
        reason = {"refined": "采用第 {} 步".format(detail["selectedStep"]),
                  "baseline-error": "保留常规拟合，误差未同时达标",
                  "baseline-stationary": "保留常规拟合，未找到更优步"}[detail["decision"]]
        lines.extend(["精细拟合 · " + reason,
                      "常规拟合 P95 {:.3f} mm · 最大 {:.3f} mm".format(base["p95Mm"], base["maximumMm"]),
                      "加权 RMS  {:.3f} → {:.3f} mm".format(base["rmsMm"], after["rmsMm"])])
    if not doc["accepted"]:
        lines.append("检查锁点和原低模偏差，" +
                     ("评估位移预算能否增加。" if final["atBudget"] else "复查绑定、姿势与局部接触。"))
    return "\n".join(lines)


def info(text=""):
    field = description(text)
    field.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    return field


class FitDialog(QtWidgets.QDialog):
    def __init__(self, page):
        super().__init__(page)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle("Pyrrha · 单帧低模拟合")
        self.page = page
        self.controller = page.controller
        self.job = self.controller.fit
        self.request = page.job.request
        self.capture = self.request.capture.info
        self.locked = []
        self.shown = self.approved = None
        self.error = ""
        job = self.job
        previous = job.params if job.request is self.request else None
        frames = self.capture["frames"]
        chosen = previous["frame"] if previous else cmds.currentTime(q=True)
        self.frame = combo()
        self.frame.setMinimumContentsLength(2)
        for t in frames:
            self.frame.addItem(str(t), t)
        self.frame.setCurrentIndex(frames.index(chosen) if chosen in frames else 0)
        self.clearance = distance(1, 1000)
        self.budget = distance(80, 10000)
        self.maximum = distance(5, 10000)
        self.refine = QtWidgets.QCheckBox("精细拟合（耗时更长）")
        self.refine.setToolTip("再尝试最多 40 步。仅在加权 RMS 减小且 P95 和最大偏差均未增大时采用。")
        if previous:
            self.refine.setChecked(previous.get("refinement") == "bind-area")
            self.clearance.setValue(previous["clearanceMm"])
            self.budget.setValue(previous["budgetMm"])
            self.maximum.setValue(previous["maximumP95Mm"])
            self.locked = list(previous["locked"])
        self.lock = button("锁定所选低模点", self.pick)
        self.clear = button("清空", self.clear_locks)
        self.count = QtWidgets.QLabel()
        self.run = button("拟合并复核", self.start)
        self.cancel = button("取消拟合", job.cancel)
        self.jump = button("跳到姿势帧", self.go)
        self.high = button("选高模偏差峰值", lambda: self.go("source"))
        self.low = button("选低模位移峰值", lambda: self.go("receiver"))
        self.check = button("核对当前网格", self.check_pose)
        self.apply = button("确认安装修正", self.install)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 8)
        self.report = info()
        self.note = info()
        self.footer = info("仅修正选定的整数帧。权重保持到下一帧，不检查帧间运动、相邻面或完全包裹。")
        self._build()
        self.frame.currentIndexChanged.connect(self.edited)
        self.refine.toggled.connect(self.edited)
        for field in (self.clearance, self.budget, self.maximum):
            field.valueChanged.connect(self.edited)
        self.controller.changed.connect(self.refresh)
        self.sync = QtCore.QTimer(self)
        self.sync.timeout.connect(self.refresh)
        self.sync.start(350)
        self.refresh()

    def _build(self):
        outer = QtWidgets.QVBoxLayout(self)
        title = info("{}  →  {}    ·    {:,} 点".format(
            label(self.request.source), label(self.request.shape), self.capture["receiver"]["vertices"]))
        title.setStyleSheet("font-weight: bold;")
        title.setToolTip(self.request.source+"\n"+self.request.shape+"\n"+self.capture["source"]["jobId"])
        outer.addWidget(title)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        body = QtWidgets.QWidget()
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll)
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(8)
        self.form = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        form.addRow("已采集帧", self.frame)
        form.addRow("最小间隙", self.clearance)
        form.addRow("位移预算", self.budget)
        form.addRow("P95 上限", self.maximum)
        form.addRow(self.refine)
        self.locks = row(self.lock, self.count, self.clear)
        self.controls = row(self.run, self.cancel, self.jump)
        self.locate = row(self.high, self.low)
        self.approval = row(self.check, self.apply)
        self.pairs = [(self.locks, (self.lock, self.clear, self.count)),
                      (self.controls, (self.cancel, self.jump)),
                      (self.locate, (self.high, self.low)),
                      (self.approval, (self.check, self.apply))]
        form.addRow(self.locks)
        layout.addWidget(self.form)
        layout.addLayout(self.controls)
        layout.addWidget(self.progress)
        layout.addWidget(self.report)
        layout.addLayout(self.locate)
        layout.addWidget(self.footer)
        layout.addStretch(1)
        outer.addWidget(self.note)
        outer.addLayout(self.approval)
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
            btn.setDefault(False)
        width = self.fontMetrics().horizontalAdvance("低模拟合") * 7
        screen = QtWidgets.QApplication.desktop().availableGeometry(self.page)
        self.resize(max(412, width), min(max(638, self.fontMetrics().height()*40), int(screen.height()*.82)))

    def settings(self):
        return dict(frame=self.frame.currentData(), clearance=self.clearance.value(),
                    budget=self.budget.value(), maximum=self.maximum.value(), locked=self.locked,
                    refine=self.refine.isChecked())

    def matches(self):
        return (self.job.request is self.request and self.job.params ==
                fit_run.options(self.capture, **self.settings()))

    def current(self):
        try:
            return bool(self.page.job.request is self.request and self.page.job.ready()
                        and self.page.isVisible() and self.page.matches())
        except ERRORS:
            return False

    def edited(self, *_):
        self.error = ""
        self.approved = None
        self.refresh()

    def clear_locks(self):
        self.locked = []
        self.edited()

    def pick(self):
        try:
            if not self.current():
                raise RuntimeError(STALE)
            self.locked = selected_vertices(self.request.shape, self.capture["receiver"]["vertices"],
                                            "请只选当前接收低模的顶点。")
            self.edited()
        except ERRORS as exc:
            self.fail(exc)

    def fail(self, exc):
        self.error = hint(exc)
        self.approved = None
        self.refresh()

    def start(self):
        try:
            if not self.current():
                raise RuntimeError(STALE)
            self.edited()
            self.controller.fit_pose(**self.settings())
        except ERRORS as exc:
            self.fail(exc)

    def go(self, kind=None):
        try:
            if self.controller.active or not self.current():
                raise RuntimeError(STALE)
            cmds.currentTime(self.frame.currentData())
            if kind and self.matches() and self.job.result and self.current():
                report = self.job.result["report"]
                shape, i = ((self.request.source, report["after"]["worst"]) if kind == "source"
                            else (self.request.shape, report["final"]["furthest"]))
                cmds.select("{}.vtx[{}]".format(shape, i), replace=True)
            self.error = ""
            self.refresh()
        except ERRORS as exc:
            self.fail(exc)

    def check_pose(self):
        try:
            if not self.matches() or not self.current():
                raise RuntimeError(STALE)
            self.job.inspect(self.shown)
            self.approved = self.shown
            self.error = ""
            self.refresh()
        except ERRORS as exc:
            self.fail(exc)

    def install(self):
        try:
            if not self.approved or not self.matches() or not self.current():
                raise RuntimeError(STALE)
            result = self.controller.install_pose(self.approved)
            self.page.notice("已安装 {}。请重新采集并检查后再烘焙。".format(result["deformer"]))
            self.close()
        except ERRORS as exc:
            self.fail(exc)

    def refresh(self):
        job = self.job
        running = job.request is self.request and job.active
        valid = self.controller.phase != "capture" and self.current()
        idle = valid and not self.controller.active
        same = valid and self.matches()
        has_result = same and job.result is not None
        can_check = has_result and idle and job.ready()
        at_frame = can_check and cmds.currentTime(q=True) == self.frame.currentData()
        if not at_frame:
            self.approved = None
        self.form.setEnabled(idle)
        self.count.setText("{:,} 点".format(len(self.locked)))
        self.count.setToolTip(", ".join(map(str, self.locked[:100])))
        self.clear.setEnabled(bool(self.locked))
        self.progress.setVisible(running)
        self.progress.setValue(job.completed)
        self.progress.setFormat(("复核 " if running and job.replay else "拟合 ") + "%p%")
        self.cancel.setVisible(running)
        self.cancel.setEnabled(not job.cancel_pending)
        self.run.setVisible(not running)
        self.run.setEnabled(idle)
        self.jump.setEnabled(idle)
        self.report.setVisible(has_result)
        for btn in (self.low, self.high):
            btn.setVisible(has_result)
            btn.setEnabled(idle)
        if has_result and self.shown != job.token:
            self.shown = job.token
            self.report.setText(result_text(job.result))
            self.report.setToolTip(str(job.folder))
        self.check.setEnabled(at_frame)
        self.apply.setEnabled(bool(at_frame and self.approved == self.shown and job.proof))
        if not valid:
            note = STALE
        elif running:
            note = ("正在取消…" if job.cancel_pending else
                    "独立重算并逐项比对…" if job.replay else "正在拟合，不会自动修改场景。")
        elif self.error:
            note = self.error
        elif same and job.phase in ("failed", "cancelled", "rejected"):
            note = hint(job.message) or "已取消。"
        elif can_check:
            if not at_frame:
                note = "请跳到第 {} 帧再核对网格。".format(self.frame.currentData())
            elif self.approved:
                note = "将添加可撤销的 blendShape。\n安装后请重新采集并烘焙。"
            else:
                note = "拟合通过。请检查峰值，再核对当前网格。"
        else:
            note = "仅限同源三角低模。拟合和复核不会修改场景。"
        self.note.setToolTip(note)
        if len(note) > 126:
            note = note[:120] + "…"
        if self.note.text() != note:
            self.note.setText(note)
        self._resize_content(self.width())

    def _resize_content(self, width):
        for layout, items in self.pairs:
            needed = sum(w.minimumSizeHint().width() for w in items) + 16 * len(items) + 60
            layout.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < needed else
                                QtWidgets.QBoxLayout.LeftToRight)
        self.form.layout().setRowWrapPolicy(
            QtWidgets.QFormLayout.WrapAllRows if width < 90 + self.fontMetrics().horizontalAdvance(
                "最小间隙 10000.000 mm   ") else QtWidgets.QFormLayout.DontWrapRows)
        self._note_height()

    def _note_height(self):
        width = self.note.width()
        if width > 0:
            self.note.setMinimumHeight(max(self.note.fontMetrics().height(),
                                           self.note.heightForWidth(width)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "pairs"):
            self._resize_content(event.size().width())
