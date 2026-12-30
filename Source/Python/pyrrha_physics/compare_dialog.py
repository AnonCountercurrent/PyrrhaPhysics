"""Preview and navigate differences without rebinding either cache."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import motion, scene
from .appearance import role
from .i18n import tr
from .compare_plot import Plot
from .compare_run import ERRORS, Pair, Review, STALE, common_rate, frame_label, require, sample_count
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
        self.setWindowTitle(tr("Pyrrha · 比较缓存版本"))
        self.controller, self.source = panel.controller, source
        self.a, self.options = a, options
        self.closed = self.stale = False
        self.job = self.report = None
        layout = QtWidgets.QVBoxLayout(self)
        self.heading = description(tr("A   当前挂载    {}    ·    {}").format(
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
        targets = fields(self, (tr("B   对照版本"), self.choose))
        layout.addLayout(targets)
        self.span = description()
        layout.addWidget(self.span)
        self.substeps = QtWidgets.QCheckBox(tr("比较共同记录的子步"))
        self.substeps.setToolTip(tr("仅比较双方都实际记录的时刻。频率不同取最大公约数，忽略插值。"))
        self.vertices = None
        self.use_selection = button(tr("使用所选点"), self.capture_vertices)
        self.use_selection.setToolTip(tr("仅支持当前挂载的模拟输出顶点。点此记录或替换范围，定位峰值不会改变记录的范围。"))
        self.whole = button(tr("恢复整件"), self.use_whole)
        layout.addLayout(row(self.substeps, self.use_selection, self.whole))
        self.threshold = QtWidgets.QDoubleSpinBox()
        self.threshold.setRange(0, 1.e6)
        self.threshold.setDecimals(4)
        self.threshold.setSingleStep(.1)
        self.threshold.setValue(1.)
        self.threshold.setSuffix(" mm")
        self.threshold.setKeyboardTracking(False)
        self.threshold.setToolTip(tr("统计位移严格大于该值的点。阈值仅用于比较，不影响求解。"))
        self.run = role(button(tr("比较两版"), self.start), "primary")
        self.stop = button(tr("取消"), self.cancel)
        self.stop.hide()
        threshold = fields(self, (tr("位移阈值"), row(self.threshold, self.run, self.stop)))
        layout.addLayout(threshold)
        self.note = description()
        layout.addWidget(self.note)
        self.plot = Plot()
        layout.addWidget(self.plot, 1)
        self.first = button(tr("首次超限"), self.preview_first)
        self.worst = button(tr("最大偏差"), self.preview_worst)
        self.frame = QtWidgets.QDoubleSpinBox()
        self.frame.setPrefix("F")
        self.frame.setKeyboardTracking(False)
        self.frame.setAccessibleName(tr("预览帧"))
        preview = fields(self, (tr("预览帧"), row(self.frame, self.first, self.worst)))
        align_labels(targets, threshold, preview)
        layout.addLayout(preview)
        self.detail = description()
        self.detail.setMinimumHeight(2*self.fontMetrics().height()+6)
        layout.addWidget(self.detail)
        self.jump = button(tr("跳至预览帧"), self.locate)
        self.pick = button(tr("跳帧并选中最大偏差点"), lambda: self.locate(True))
        layout.addLayout(row(self.jump, self.pick))
        self.info = role(description(), "note")
        layout.addWidget(self.info)
        for control in self.findChildren(QtWidgets.QPushButton):
            control.setAutoDefault(False)
        self.plot.picked.connect(self.frame.setValue)
        self.frame.valueChanged.connect(self.preview)
        self.choose.currentIndexChanged.connect(self.reset)
        self.threshold.valueChanged.connect(self.reset)
        self.substeps.toggled.connect(self.reset)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.guard)
        self.timer.start(500)
        self.reset()
        unit = self.fontMetrics().height()
        screen = QtWidgets.QApplication.desktop().availableGeometry(panel)
        self.resize(min(int(screen.width()*.9), max(620, unit*37)),
                    min(int(screen.height()*.88), max(520, unit*32)))

    def capture_vertices(self):
        self.guard()
        if self.closed or not self.use_selection.isEnabled():
            return
        try:
            vertices = self.source.selected_vertices()
        except ERRORS as exc:
            self.info.setText(tr("未更改比较范围。{}").format(exc))
            return
        self.vertices = vertices
        self.reset()

    def use_whole(self):
        self.guard()
        if not self.closed and self.whole.isEnabled():
            self.vertices = None
            self.reset()

    def clear(self):
        self.report = None
        self.plot.bind(None)
        self.first.setText(tr("首次超限"))
        self.worst.setText(tr("最大偏差"))
        for control in (self.frame, self.first, self.worst, self.jump, self.pick):
            control.setEnabled(False)
        self.detail.setText(tr("点击或拖动曲线可预览帧数据。"))
        self.info.setText(tr("只读比较。仅跳帧操作会改变时间或选择，不切换缓存。"))

    def reset(self, *_):
        self.clear()
        if self.job:
            self.cancel()
            return
        other = self.options[self.choose.currentData()]
        self.choose.setToolTip(other.job)
        start, end = max(self.source.start, other.start), min(self.source.end, other.end)
        rate = common_rate(self.a, other)
        reason = ""
        if rate == 1 or start == end:
            reason = tr("两版没有共同的中间记录。请仅比较整帧。")
        elif sample_count(start, end, rate) > 1000000:
            reason = tr("共同时刻超过一百万。请仅比较整帧。")
        self.can_sample = not reason
        if reason and self.substeps.isChecked():
            block = QtCore.QSignalBlocker(self.substeps)
            self.substeps.setChecked(False)
            del block
        active = self.substeps.isChecked()
        self.frame.setDecimals(6 if active else 0)
        self.frame.setSingleStep(1./rate if active else 1.)
        self.frame.setRange(start, end)
        self.frame.setValue(start)
        if self.vertices is None:
            self.span.setText(tr("共同帧段  F{} – {}    ·    {} 帧    ·    {:g} fps    ·    {:,} 个顶点").format(
                start, end, end-start+1, self.source.fps, self.source.count))
            self.span.setToolTip("")
        else:
            self.span.setText(tr("选区 {:,} / {:,} 点    ·    F{} – {}    ·    {} 帧    ·    {:g} fps").format(
                len(self.vertices), self.source.count, start, end, end-start+1, self.source.fps))
            self.span.setToolTip("vtx  " + ", ".join(map(str, self.vertices[:16])) +
                                 (" …" if len(self.vertices) > 16 else ""))
        if active:
            self.note.setText(tr("A ×{}，B ×{}　·　每帧比较 {} 次，共 {:,} 个实算时刻，含末帧。").format(
                self.a.rate, other.rate, rate, sample_count(start, end, rate)))
        else:
            self.note.setText(reason or tr("按相同帧号和顶点编号比较世界坐标。"))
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
            self.note.setText(tr(STALE))
        available = not self.stale and not self.job
        self.choose.setEnabled(available)
        self.threshold.setEnabled(available)
        self.substeps.setEnabled(available and self.can_sample)
        available = available and not self.controller.active and not cmds.play(query=True, state=True)
        self.use_selection.setEnabled(available)
        self.whole.setEnabled(available and self.vertices is not None)
        self.run.setEnabled(available)
        self.jump.setEnabled(bool(available and self.report))
        self.pick.setEnabled(self.jump.isEnabled())

    def start(self):
        self.guard()
        if self.closed or not self.run.isEnabled():
            return
        self.clear()
        try:
            pair = Pair(self.source, self.a, self.options[self.choose.currentData()],
                        substeps=self.substeps.isChecked(), vertices=self.vertices)
            self.job = Review(pair, self.threshold.value())
            self.job.progress.connect(self.progress)
            self.job.finished.connect(self.complete)
            self.destroyed.connect(self.job.cancel)
            self.guard()
            self.stop.setEnabled(True)
            self.stop.show()
            self.note.setText(tr("正在读取两个版本…"))
            self.job.start()
        except ERRORS as exc:
            self.complete(tr("无法比较两版。") + str(exc), None)

    def progress(self, text):
        if self.job and not self.job.stopping and not self.closed and not self.stale:
            self.note.setText(text)

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.stop.setEnabled(False)
            self.note.setText(tr("正在取消比较…"))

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
            self.note.setText(error or tr("未取得完整报告。"))
            return
        self.report = job
        self.guard()
        if self.stale:
            return
        status = tr("求解输入相同") if result["sameSolveInput"] else (
            tr("本件输入相同，联合输入不同") if result["sameMemberInput"] else tr("本件输入不同"))
        if job.source.rate > 1:
            self.note.setText(tr("{}    ·    ×{}    ·    超限 {} / {} 个时刻    ·    最大偏差 {:.6g} mm").format(
                status, job.source.rate, job.frames_over, len(job.peak), job.worst["mm"]))
        else:
            self.note.setText(tr("{}    ·    超限 {} / {} 帧    ·    最大偏差 {:.6g} mm").format(
                status, job.frames_over, len(job.peak), job.worst["mm"]))
        self.plot.bind(job)
        self.first.setText(tr("首次超限  F{}").format(frame_label(job.first))
                           if job.first is not None else tr("没有超限帧"))
        self.first.setEnabled(job.first is not None)
        self.worst.setText(tr("最大偏差  F{}").format(frame_label(job.worst["frame"])))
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
        i = job.index(self.frame.value())
        frame = job.time(i)
        # A typed decimal is only a request. Keep the integer sample for navigation.
        block = QtCore.QSignalBlocker(self.frame)
        self.frame.setValue(frame)
        del block
        self.plot.select(frame)
        self.detail.setText(
            tr("F{}    ·    最大 {:.6g} mm    ·    顶点 {}    ·    超限 {:,} / {:,} 点\nP95  {:.6g} mm    ·    均方根  {:.6g} mm").format(
                frame_label(frame), job.peak[i], job.vertex[i], job.over[i], job.source.count, job.p95[i], job.rms[i]))

    def locate(self, vertex=False):
        self.guard()
        if self.closed or not self.jump.isEnabled():
            return
        try:
            job = self.report
            i = job.index(self.frame.value())
            frame = job.time(i)
            point = job.vertex[i] if vertex else None
            job.source.locate(frame, point)
            self.info.setText(tr("已定位当前挂载的 A 版  F{}").format(frame_label(frame)) +
                              (tr("  ·  顶点 {}").format(point) if vertex else ""))
        except ERRORS as exc:
            self.info.setText(tr("定位失败。") + str(exc))
