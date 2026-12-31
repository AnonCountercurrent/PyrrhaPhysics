"""Review one checked snapshot, fit asynchronously and approve a static shape."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import fit_run
from .i18n import current_text, left_to_right, tr
from .locate import selected_vertices
from .pose_report import hint, label
from .widgets import LocalizedDialog, button, combo, description, fit_caption, row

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
    points = tr("触及预算 {:,} 点").format(final["atBudget"])
    self_gap = final["self"]
    body = final["targets"]
    caption = tr("通过") if doc["accepted"] else tr("超限 · 未生成点列")
    lines = [
        tr("{}    P95  {:.3f} mm    上限 {:g} mm").format(caption, errors[-1], settings["maximumP95Mm"]),
        tr("原低模、无约束、最终 P95（mm）"),
        left_to_right("{:.3f}   →   {:.3f}   →   {:.3f}".format(*errors)),
        tr("最大偏差 {:.3f} mm · 高模点 {}").format(after["maximumMm"], after["worst"]),
        tr("最大位移 {:.3f} mm · 低模点 {}").format(final["movementMm"], final["furthest"]),
        tr("{} · 锁定 {:,} 点").format(points, len(settings["locked"])),
        tr("最小间隙    自身 {}    身体 {}").format(
            left_to_right("{:.4f} mm".format(self_gap["mm"])) if self_gap else tr("无分离面"),
            left_to_right("{:.4f} mm".format(min(item["mm"] for item in body))) if body else tr("无目标"))]
    if "refinement" in report:
        detail = report["refinement"]
        base = detail["baseline"]
        reason = {"refined": tr("采用第 {} 步").format(detail["selectedStep"]),
                  "baseline-error": tr("保留常规拟合，误差未同时达标"),
                  "baseline-stationary": tr("保留常规拟合，未找到更优步")}[detail["decision"]]
        lines.extend([tr("精细拟合 · {}").format(reason),
                      tr("常规拟合 P95 {:.3f} mm · 最大 {:.3f} mm").format(base["p95Mm"], base["maximumMm"]),
                      tr("加权 RMS  {:.3f} → {:.3f} mm").format(base["rmsMm"], after["rmsMm"])])
    if not doc["accepted"]:
        lines.append(tr("检查锁点和原低模的偏差，评估能否增加位移预算。") if final["atBudget"] else
                     tr("检查锁点和原低模的偏差，复查绑定、姿势与局部接触。"))
    return "\n".join(lines)


def info(text=""):
    field = description(text)
    field.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    return field


class FitDialog(LocalizedDialog):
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
        self.bind_language()
        self.frame.currentIndexChanged.connect(self.edited)
        self.refine.toggled.connect(self.edited)
        for field in (self.clearance, self.budget, self.maximum):
            field.valueChanged.connect(self.edited)
        self.controller.changed.connect(self.refresh)
        self.sync = QtCore.QTimer(self)
        self.sync.timeout.connect(self.refresh)
        self.sync.start(350)
        self.translate_controls()

    def translate_controls(self):
        self.title.setText(tr("{} → {} · {:,} 点").format(
            label(self.request.source), label(self.request.shape), self.capture["receiver"]["vertices"]))
        self.shown = None
        self.refresh()

    def _build(self):
        outer = QtWidgets.QVBoxLayout(self)
        self.title = info()
        self.title.setStyleSheet("font-weight: bold;")
        self.title.setToolTip(self.request.source+"\n"+self.request.shape+"\n"+self.capture["source"]["jobId"])
        outer.addWidget(self.title)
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
                      (self.controls, (self.run, self.cancel, self.jump)),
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
        width = self.fontMetrics().horizontalAdvance("0"*55)
        screen = QtWidgets.QApplication.desktop().availableGeometry(self.page)
        self.resize(min(max(445, width), int(screen.width()*.9)), min(max(638, self.fontMetrics().height()*40), int(screen.height()*.82)))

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
                raise RuntimeError(tr(STALE))
            self.locked = selected_vertices(self.request.shape, self.capture["receiver"]["vertices"],
                                            tr("请只选当前接收低模的顶点。"))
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
                raise RuntimeError(tr(STALE))
            self.edited()
            self.controller.fit_pose(**self.settings())
        except ERRORS as exc:
            self.fail(exc)

    def go(self, kind=None):
        try:
            if self.controller.active or not self.current():
                raise RuntimeError(tr(STALE))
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
                raise RuntimeError(tr(STALE))
            self.job.inspect(self.shown)
            self.approved = self.shown
            self.error = ""
            self.refresh()
        except ERRORS as exc:
            self.fail(exc)

    def install(self):
        try:
            if not self.approved or not self.matches() or not self.current():
                raise RuntimeError(tr(STALE))
            result = self.controller.install_pose(self.approved)
            self.page.notice(tr("已安装 {}，请重新采集并检查后再烘焙。").format(result["deformer"]))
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
        self.count.setText(tr("{:,} 点").format(len(self.locked)))
        self.count.setToolTip(", ".join(map(str, self.locked[:100])))
        self.clear.setEnabled(bool(self.locked))
        self.progress.setVisible(running)
        self.progress.setValue(job.completed)
        self.progress.setFormat(tr("复核 %p%") if running and job.replay else tr("拟合 %p%"))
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
            note = tr(STALE)
        elif running:
            note = (tr("正在取消…") if job.cancel_pending else
                    tr("独立重算并逐项比对…") if job.replay else tr("正在拟合，不会自动修改场景。"))
        elif self.error:
            note = self.error
        elif same and job.phase in ("failed", "cancelled", "rejected"):
            note = hint(current_text(job.message)) or tr("已取消")
        elif can_check:
            if not at_frame:
                note = tr("请跳到第 {} 帧再核对网格。").format(self.frame.currentData())
            elif self.approved:
                note = tr("将添加可撤销的 blendShape。\n安装后请重新采集并烘焙。")
            else:
                note = tr("拟合通过。请检查峰值，再核对当前网格。")
        else:
            note = tr("仅限同源三角低模。拟合和复核不会修改场景。")
        self.note.setToolTip(note)
        if len(note) > 360:
            note = note[:357] + "…"
        if self.note.text() != note:
            self.note.setText(note)
        self._resize_content(self.width())

    def _resize_content(self, width):
        available = width - self.scroll.verticalScrollBar().sizeHint().width() - 30
        fit_caption(self.refine, available - self.fontMetrics().height())
        for control in (self.lock, self.high, self.low):
            fit_caption(control, available)
        for layout, items in self.pairs:
            needed = sum(w.minimumSizeHint().width() for w in items if not w.isHidden()) + 16 * len(items) + 60
            layout.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < needed else
                                QtWidgets.QBoxLayout.LeftToRight)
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
