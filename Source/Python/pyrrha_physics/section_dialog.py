"""Independent section window for a verified, unpublished contact failure."""
from PySide2 import QtCore, QtWidgets

from . import diagnostics, failure, section
from .section_plot import SectionPlot
from .i18n import tr
from .widgets import button, combo, description, row

HELP = "悬停查看来源三角面 · 滚轮缩放 · 拖动平移 · 双击复位"
CAUTION = "只显示该子步与当前剖面相交的几何。相邻面可能共用一条线，不能按线数推断布层数。"


class SectionDialog(QtWidgets.QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.owner = owner
        self.source = owner.source
        self.evidence = owner.evidence
        self.job = None
        self.index = -1
        self.setWindowTitle("Pyrrha · 首错剖面")
        fm = self.fontMetrics()
        available = QtWidgets.QApplication.desktop().availableGeometry(self)
        width = min(max(640, fm.horizontalAdvance("模")*48), int(.93*available.width()))
        self.resize(width, min(max(560, fm.height()*38), int(.88*available.height())))
        layout = QtWidgets.QVBoxLayout(self)
        self.heading = description()
        font = self.heading.font()
        font.setBold(True)
        self.heading.setFont(font)
        self.body = combo()
        report = self.evidence["failure"]
        for i, item in enumerate(report["colliders"]):
            label = self.owner.name(item) + (" · 首错" if i == report["failedIndex"] else "")
            self.body.addItem(label, item["id"])
            self.body.setItemData(self.body.count()-1, item["id"], QtCore.Qt.ToolTipRole)
        top = row(self.heading, self.body)
        top.setStretch(0, 3)
        top.setStretch(1, 2)
        layout.addLayout(top)
        self.mode = combo()
        for label, mode in zip(("动画目标最近点", "求解代理最近点", "最大跟随偏差"), section.MODES):
            self.mode.addItem(label, mode)
        self.angle = QtWidgets.QSpinBox()
        self.angle.setRange(0, 179)
        self.angle.setSuffix("°")
        self.angle.setWrapping(True)
        self.angle.setKeyboardTracking(False)
        self.angle.setToolTip("围绕两点连线旋转剖面")
        self.turn = button("转 90°", lambda:self.angle.setValue((self.angle.value()+90)%180))
        self.radius = QtWidgets.QDoubleSpinBox()
        self.radius.setRange(.01, 10000.)
        self.radius.setValue(30. if owner.faces.info else 3.)
        self.radius.setSuffix(" mm")
        self.radius.setKeyboardTracking(False)
        self.radius.setToolTip("请求的剖面半宽。两标记相距较远时自动扩大。")
        bar = row(self.mode, description("剖切角"), self.angle, self.turn, description("半宽"), self.radius)
        bar.setStretch(0, 1)
        layout.addLayout(bar)
        self.status = description()
        layout.addWidget(self.status)
        self.plot = SectionPlot()
        layout.addWidget(self.plot, 1)
        self.hover = description(HELP)
        self.hover.setFixedHeight(fm.height()*2+4)
        layout.addWidget(self.hover)
        self.context = QtWidgets.QCheckBox("其他碰撞体")
        self.context.setChecked(True)
        self.less = button("缩小", lambda:self.plot.magnify(.5))
        self.more = button("放大", lambda:self.plot.magnify(2.))
        self.reset = button("复位", self.plot.reset)
        self.stop = button("取消剖切", self.cancel)
        self.retry = button("重新剖切", self.start)
        layout.addLayout(row(self.context, self.less, self.more, self.reset, self.stop, self.retry))
        self.hint = description(CAUTION)
        layout.addWidget(self.hint)
        for control in self.findChildren(QtWidgets.QPushButton):
            control.setAutoDefault(False)
        self.plot.hovered.connect(self.tip)
        self.plot.zoomed.connect(self.zoom_controls)
        self.context.toggled.connect(self.plot.show_others)
        self.body.activated[int].connect(self.select_body)
        self.mode.currentIndexChanged.connect(self.start)
        self.angle.valueChanged.connect(self.start)
        self.radius.valueChanged.connect(self.start)
        self.owner.table.itemSelectionChanged.connect(self.follow)
        self.follow()

    def tip(self, text):
        self.hover.setText(text or HELP)
        self.hover.setToolTip(text)

    def zoom_controls(self, zoom):
        active = bool(self.plot.data)
        self.less.setEnabled(active and zoom > 1)
        self.more.setEnabled(active and zoom < 300)
        self.reset.setEnabled(active and zoom > 1)

    def current(self):
        return (self.owner.evidence is self.evidence and self.owner.source is self.source
                and self.owner.selected() and self.owner.check())

    def select_body(self, index):
        if self.current() and index != self.index:
            self.owner.table.setCurrentItem(self.owner.table.topLevelItem(index))

    def follow(self):
        if not self.current():
            return
        item = self.owner.table.currentItem()
        self.index = item.data(0, QtCore.Qt.UserRole)
        self.body.setCurrentIndex(self.index)
        if item.parent():
            mode = item.parent().indexOfChild(item)
        else:
            body = self.owner.selected()
            if body["trackingMm"] > self.owner.report["trackingLimitMm"]:
                mode = 2
            else:
                mode = int(body["proxy"]["marginMm"] < body["target"]["marginMm"])
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(mode)
        self.mode.blockSignals(False)
        self.start()

    def busy(self, running):
        self.stop.setVisible(running)
        self.stop.setEnabled(running)
        self.retry.setVisible(not running)

    def start(self, *_):
        if not self.current():
            return
        if self.job:
            self.job.cancel()
            self.job = None
        self.plot.set_section(None)
        self.status.setToolTip("")
        self.hint.setText(CAUTION)
        data = self.evidence["failure"]
        item = self.owner.selected()
        self.context.setEnabled(len(data["colliders"]) > 1)
        self.heading.setText("第 {} 帧 · 子步 {} · 失败任务 {}".format(
            diagnostics.short_number(data["frame"]), data["step"], self.source.entry.job[:8]))
        try:
            query = section.options(self.evidence, self.index, self.mode.currentData(),
                                    self.angle.value(), self.radius.value())
            self.job = section.Review(self.source, self.evidence, query)
            self.job.finished.connect(self.completed)
            self.job.progress.connect(self.progress)
            self.destroyed.connect(self.job.cancel)
            self.status.setText(self.job.verifying)
            self.busy(True)
            self.job.start()
        except failure.ERRORS as exc:
            self.error(str(exc))

    def progress(self, message):
        if self.job and self.sender() is self.job and not self.job.stopping:
            self.status.setText(message)

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.status.setText("正在取消…")
            self.stop.setEnabled(False)

    def done(self, result):
        if self.job:
            self.job.cancel()
            self.job = None
        self.plot.set_section(None)
        super().done(result)

    def error(self, reason):
        self.job = None
        self.busy(False)
        self.plot.set_section(None)
        self.status.setText("已取消剖切。" if reason.startswith("已取消") else section.INVALID)
        self.status.setToolTip(reason)
        self.hint.setText("悬停在提示上查看技术信息，可调整角度或范围后重试。")

    def completed(self, error, result):
        if not self.job or self.sender() is not self.job or not self.current():
            return
        self.job = None
        self.busy(False)
        if error or not result:
            self.error(error or section.INVALID)
            return
        data = result["section"]
        report = self.evidence["failure"]
        names = {item["id"]:self.owner.name(item) for item in report["colliders"]}
        body = report["colliders"][self.index]
        mode = data["options"]["mode"]
        focus = None if mode == "tracking" else body[mode]["clothFace"]
        self.plot.set_section(data, names, self.owner.faces, focus)
        self.show_values(data, body)

    def show_values(self, data, body):
        mode = data["options"]["mode"]
        d = data["distanceMm"]
        if mode == "tracking":
            limit = self.owner.report["trackingLimitMm"]
            result = "超限" if d > limit else "范围内"
            header = "顶点 {} · 偏差 {:.6f} mm · 上限 {:.6f} mm · {}".format(
                body["trackingVertex"], d, limit, result)
            pair = "从动画目标到求解代理" if d > 0 else "目标与代理重合，方向使用世界 Y 轴"
        else:
            measure = body[mode]
            low = measure["marginMm"] < -self.owner.report["toleranceMm"]
            header = tr("表面距离 {:.6f} mm · 要求 {:.6f} mm · 余量 {:+.6f} mm · {}").format(
                d, failure.required(body, mode), measure["marginMm"], tr("不足") if low else tr("满足要求"))
            pair = "{} 到{}三角 {}".format(
                self.owner.faces.describe(measure["clothFace"]), "目标" if mode == "target" else "代理",
                measure["colliderFace"])
        self.status.setText(header)
        self.hint.setText("{} · 实际半宽 {} mm\n{}".format(
            pair, diagnostics.short_number(data["radiusMm"]), CAUTION))
