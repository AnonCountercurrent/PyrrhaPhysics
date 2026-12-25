"""Preview and navigate differences without rebinding either cache."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import motion, scene
from .appearance import role
from .compare_plot import Plot
from .compare_run import ERRORS, Pair, Review, STALE, require
from .widgets import align_labels, button, combo, description, fields, row


class CompareDialog(QtWidgets.QDialog):
    def __init__(self, panel, other_job=None):
        source = motion.Source()
        entries = panel.comparable
        require(source.relative in entries and source.relative == panel.current, STALE)
        a = entries[source.relative]
        options = {v.job: v for v in entries.values() if v.compatible(source)}
        require(options, "没有可比较的版本。请检查衣件、拓扑、帧率和重叠帧段。")
        require(other_job is None or other_job in options, "指定的比较版本不兼容或已变更。")
        super().__init__(panel)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle("Pyrrha · 比较缓存版本")
        self.controller, self.source = panel.controller, source
        self.a, self.options = a, options
        self.closed = self.stale = False
        self.job = self.report = None
        layout = QtWidgets.QVBoxLayout(self)
        self.heading = description("A   当前挂载    {}    ·    {}".format(
            a.label(panel.labels[source.relative]), scene.current()))
        role(self.heading, "section")
        self.heading.setToolTip(a.job)
        layout.addWidget(self.heading)
        self.choose = combo()
        for path, version in entries.items():
            if version.job in options:
                self.choose.addItem(version.label(panel.labels[path]), version.job)
                self.choose.setItemData(self.choose.count()-1, version.job, QtCore.Qt.ToolTipRole)
        selected = entries.get(panel.selected())
        preferred = other_job or (selected.job if selected and selected.job in options else None)
        if preferred:
            self.choose.setCurrentIndex(self.choose.findData(preferred))
        targets = fields(self, ("B   对照版本", self.choose))
        layout.addLayout(targets)
        self.span = description()
        layout.addWidget(self.span)
        self.threshold = QtWidgets.QDoubleSpinBox()
        self.threshold.setRange(0, 1.e6)
        self.threshold.setDecimals(4)
        self.threshold.setSingleStep(.1)
        self.threshold.setValue(1.)
        self.threshold.setSuffix(" mm")
        self.threshold.setKeyboardTracking(False)
        self.threshold.setToolTip("统计位移严格大于该值的点。阈值仅用于比较，不影响求解。")
        self.run = role(button("比较两版", self.start), "primary")
        self.stop = button("取消", self.cancel)
        self.stop.hide()
        threshold = fields(self, ("位移阈值", row(self.threshold, self.run, self.stop)))
        layout.addLayout(threshold)
        self.note = description()
        layout.addWidget(self.note)
        self.plot = Plot()
        layout.addWidget(self.plot, 1)
        self.first = button("首次超限", self.preview_first)
        self.worst = button("最大偏差", self.preview_worst)
        self.frame = QtWidgets.QSpinBox()
        self.frame.setPrefix("F")
        self.frame.setKeyboardTracking(False)
        self.frame.setAccessibleName("预览帧")
        preview = fields(self, ("预览帧", row(self.frame, self.first, self.worst)))
        align_labels(targets, threshold, preview)
        layout.addLayout(preview)
        self.detail = description()
        self.detail.setMinimumHeight(2*self.fontMetrics().height()+6)
        layout.addWidget(self.detail)
        self.jump = button("跳至预览帧", self.locate)
        self.pick = button("跳帧并选中最大偏差点", lambda: self.locate(True))
        layout.addLayout(row(self.jump, self.pick))
        self.info = role(description(), "note")
        layout.addWidget(self.info)
        for control in self.findChildren(QtWidgets.QPushButton):
            control.setAutoDefault(False)
        self.plot.picked.connect(self.frame.setValue)
        self.frame.valueChanged.connect(self.preview)
        self.choose.currentIndexChanged.connect(self.reset)
        self.threshold.valueChanged.connect(self.reset)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.guard)
        self.timer.start(500)
        self.reset()
        unit = self.fontMetrics().height()
        screen = QtWidgets.QApplication.desktop().availableGeometry(panel)
        self.resize(min(int(screen.width()*.9), max(620, unit*37)),
                    min(int(screen.height()*.88), max(520, unit*32)))

    def clear(self):
        self.report = None
        self.plot.bind(None)
        self.first.setText("首次超限")
        self.worst.setText("最大偏差")
        for control in (self.frame, self.first, self.worst, self.jump, self.pick):
            control.setEnabled(False)
        self.detail.setText("点击或拖动曲线可预览帧数据。")
        self.info.setText("只读比较。仅跳帧操作会改变时间或选择，不切换缓存。")

    def reset(self, *_):
        self.clear()
        if self.job:
            self.cancel()
            return
        other = self.options[self.choose.currentData()]
        self.choose.setToolTip(other.job)
        start, end = max(self.source.start, other.start), min(self.source.end, other.end)
        self.frame.setRange(start, end)
        self.frame.setValue(start)
        self.span.setText("共同帧段  F{} – {}    ·    {} 帧    ·    {:g} fps    ·    {:,} 个顶点".format(
            start, end, end-start+1, self.source.fps, self.source.count))
        self.note.setText("按相同帧号和顶点编号比较世界坐标。")
        self.guard()

    def guard(self):
        if self.closed or self.stale:
            return
        review = self.job or self.report
        if not (review.source.current() if review else self.source.current()):
            self.stale = True
            self.timer.stop()
            self.cancel()
            self.clear()
            self.note.setText(STALE)
        available = not self.stale and not self.job
        self.choose.setEnabled(available)
        self.threshold.setEnabled(available)
        available = available and not self.controller.active and not cmds.play(query=True, state=True)
        self.run.setEnabled(available)
        self.jump.setEnabled(bool(available and self.report))
        self.pick.setEnabled(self.jump.isEnabled())

    def start(self):
        self.guard()
        if self.closed or not self.run.isEnabled():
            return
        self.clear()
        try:
            pair = Pair(self.source, self.a, self.options[self.choose.currentData()])
            self.job = Review(pair, self.threshold.value())
            self.job.progress.connect(self.progress)
            self.job.finished.connect(self.complete)
            self.destroyed.connect(self.job.cancel)
            self.guard()
            self.stop.setEnabled(True)
            self.stop.show()
            self.note.setText("正在读取两个版本…")
            self.job.start()
        except ERRORS as exc:
            self.complete("无法比较两版。" + str(exc), None)

    def progress(self, text):
        if self.job and not self.job.stopping and not self.closed and not self.stale:
            self.note.setText(text)

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.stop.setEnabled(False)
            self.note.setText("正在取消比较…")

    def done(self, code):
        self.closed = True
        self.timer.stop()
        self.cancel()
        super().done(code)

    def complete(self, error, result):
        job, self.job = self.job, None
        if self.closed:
            return
        self.stop.hide()
        self.guard()
        if self.stale:
            return
        if error or not result:
            self.note.setText(error or "未取得完整报告。")
            return
        self.report = job
        self.guard()
        if self.stale:
            return
        status = "求解输入相同" if result["sameSolveInput"] else (
            "本件输入相同，联合输入不同" if result["sameMemberInput"] else "本件输入不同")
        self.note.setText("{}    ·    超限 {} / {} 帧    ·    最大偏差 {:.6g} mm".format(
            status, job.frames_over, len(job.peak), job.worst["mm"]))
        self.plot.bind(job)
        self.first.setText("首次超限  F{}".format(job.first) if job.first is not None else "没有超限帧")
        self.first.setEnabled(job.first is not None)
        self.worst.setText("最大偏差  F{}".format(job.worst["frame"]))
        self.worst.setEnabled(True)
        self.frame.setEnabled(True)
        self.preview_worst()
        self.preview()

    def preview_first(self):
        if self.report and self.report.first is not None:
            self.frame.setValue(self.report.first)

    def preview_worst(self):
        if self.report:
            self.frame.setValue(self.report.worst["frame"])

    def preview(self, *_):
        job = self.report
        if not job:
            return
        frame = self.frame.value()
        i = frame-job.source.start
        self.plot.select(frame)
        self.detail.setText(
            "F{}    ·    最大 {:.6g} mm    ·    顶点 {}    ·    超限 {:,} / {:,} 点\n"
            "P95  {:.6g} mm    ·    均方根  {:.6g} mm".format(
                frame, job.peak[i], job.vertex[i], job.over[i], self.source.count, job.p95[i], job.rms[i]))

    def locate(self, vertex=False):
        self.guard()
        if self.closed or not self.jump.isEnabled():
            return
        try:
            job = self.report
            frame = self.frame.value()
            point = job.vertex[frame-job.source.start] if vertex else None
            job.source.locate(frame, point)
            self.info.setText("已定位当前挂载的 A 版  F{}".format(frame) +
                              ("  ·  顶点 {}".format(point) if vertex else ""))
        except ERRORS as exc:
            self.info.setText("定位失败。" + str(exc))
