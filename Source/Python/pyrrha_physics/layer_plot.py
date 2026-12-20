"""Read-only evidence for both cloth surfaces. Only an explicit action moves Maya time."""
from bisect import bisect_left
import math

from PySide2 import QtCore, QtGui, QtWidgets

from . import layer_result, layer_scene, scene
from .diagnostics import short_number
from .layer_dialog import heading, line, sentence
from .layer_trace import Trace
from .widgets import button, description, row


class GapPlot(QtWidgets.QWidget):
    selected = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self.trace = None
        self.pick = None
        self.near = False
        self.chart = QtCore.QRectF()
        self.setMinimumHeight(8*self.fontMetrics().height())
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setToolTip("点击或拖动查看最近的采样点。时间轴不会自动跳动。")

    def display(self, trace):
        self.trace = trace
        self.steps = [p.step for p in trace.series.points]
        self.update()

    def choose(self, x):
        if not self.trace or self.chart.width() <= 0:
            return
        step = self.trace.last * (x-self.chart.left()) / self.chart.width()
        i = bisect_left(self.steps, step)
        i = min(len(self.steps)-1, i)
        if i and step-self.steps[i-1] <= self.steps[i]-step:
            i -= 1
        self.selected.emit(self.trace.series.points[i])

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.choose(event.x())

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.LeftButton:
            self.choose(event.x())

    def paintEvent(self, event):
        if not self.trace or not self.pick:
            return
        painter = QtGui.QPainter(self)
        try:
            self.draw(painter)
        finally:
            painter.end()

    def draw(self, p):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#272b2e"))
        data = self.trace
        font = self.fontMetrics()
        h = font.height()
        right = self.width()-h
        bottom = self.height()-2*h
        maximum = 1000*max([o.gap for o in data.series.points] + [data.thickness])
        low, high = 0., 1.05*maximum
        if self.near:
            required = 1000*data.thickness
            closest = 1000*data.series.minimum.gap
            span = max(.2*required, abs(closest-required), .01)
            low = max(0., min(required,closest) - .15*span)
            high = max(required,closest) + .3*span
        target = (high-low) / 5
        scale = 10**math.floor(math.log10(target))
        tick = scale * next(v for v in (1, 2, 2.5, 5, 10) if v*scale >= target*.999999)
        first = math.floor(low/tick)
        last = math.ceil(high/tick)
        low, high = first*tick, last*tick
        ticks = [i*tick for i in range(first, last+1)]
        labels = ["{:.5g}".format(value) for value in ticks]
        left = max(font.horizontalAdvance(label) for label in labels) + h
        self.chart = QtCore.QRectF(left, h, right-left, bottom-h)
        def x(step):
            return left + (right-left)*step/data.last
        def y(value):
            return bottom - (value-low)/(high-low)*(bottom-h)
        def point(item):
            return QtCore.QPointF(x(item.step), y(1000*item.gap))
        ink = QtGui.QColor("#d5dbdf")
        for i, label in enumerate(labels):
            level = y(ticks[i])
            p.setPen(QtGui.QColor("#41494e"))
            p.drawLine(QtCore.QLineF(left, level, right, level))
            p.setPen(ink)
            p.drawText(QtCore.QRectF(0, level-h/2, left-h*.4, h),
                       QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, label)
        for i in range(5):
            t = data.last*i/4
            label = short_number(data.start+t/data.substeps)
            w = font.horizontalAdvance(label)+h*.3
            if i in (0, 4) or w < self.chart.width()/5:
                pos = max(1, min(self.width()-w-2, x(t)-w*.5))
                p.drawText(QtCore.QRectF(pos, bottom+h*.35, w, h), QtCore.Qt.AlignCenter, label)
        p.setClipRect(self.chart.adjusted(-6, -3, 6, 3))
        level = y(data.thickness * 1000)
        p.setPen(QtGui.QPen(QtGui.QColor("#f1b664"), 1.6, QtCore.Qt.DashLine))
        p.drawLine(QtCore.QLineF(left, level, right, level))
        curve = QtGui.QPainterPath()
        curve.moveTo(point(data.series.points[0]))
        for sample in data.series.points[1:]:
            curve.lineTo(point(sample))
        p.setPen(QtGui.QPen(QtGui.QColor("#78d6c0"), 1.8))
        p.drawPath(curve)
        frames = data.frames.series.points
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#d4e9f7"))
        if len(frames)*4 < self.chart.width():
            for item in frames:
                p.drawEllipse(point(item), 2.2, 2.2)
        cursor = point(self.pick)
        p.setPen(QtGui.QPen(ink, 1, QtCore.Qt.DotLine))
        p.drawLine(QtCore.QLineF(cursor.x(), h, cursor.x(), bottom))
        if cursor.y() < h:
            return
        p.setPen(QtGui.QPen(QtGui.QColor("#22292e"), 1.5))
        p.setBrush(QtGui.QColor("#fff1b0"))
        p.drawEllipse(cursor, 5, 5)


class GapDialog(QtWidgets.QDialog):
    def __init__(self, parent, controller, record, label):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle("联合间距 · " + label)
        self.controller = controller
        self.record = record
        self.trace = Trace(record)
        self.reader = self.trace.validate()
        self.names = self.labels()
        self.selected = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        self.title = heading("  +  ".join(self.names))
        self.title.setToolTip(str(record.group))
        layout.addWidget(self.title)
        data = record.mapping
        self.overview = description("起始间距 {:.4f} mm     布厚 {:g} mm     每帧 {} 子步".format(
            1000*data["initialGap"], 1000*data["thickness"], self.trace.substeps))
        layout.addWidget(self.overview)
        self.plot = GapPlot()
        self.plot.selected.connect(self.choose)
        layout.addWidget(self.plot, 1)
        self.scrub = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.scrub.setEnabled(False)
        self.scrub.setToolTip("左右方向键逐点查看，时间轴保持不变。")
        self.scrub.valueChanged.connect(self.scrubbed)
        layout.addWidget(self.scrub)
        self.legend = description()
        layout.addWidget(self.legend)
        layout.addWidget(line())
        self.detail = heading("")
        self.faces = description()
        self.notice = description("正在核对间距记录…")
        layout.addWidget(self.detail)
        layout.addWidget(self.faces)
        layout.addWidget(self.notice)
        self.zoom = button("放大近距", self.toggle_zoom)
        self.zoom.setCheckable(True)
        self.zoom.setEnabled(False)
        self.low = button("最小间距", self.minimum)
        self.place = button("定位两面", self.locate)
        self.cancel = button("关闭", self.close)
        self.low.setEnabled(False)
        self.place.setEnabled(False)
        layout.addLayout(row(self.zoom, self.low, self.place, self.cancel))
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.timer.start(1)
        self.controller.changed.connect(self.controls)
        h = self.fontMetrics().height()
        self.resize(max(470, h*26), max(430, h*23))

    def labels(self):
        try:
            return [layer_scene.short(layer_scene.label(g), 24) for g in self.record.garments()]
        except layer_result.ERRORS:
            return [d["clothId"][:12] for d in (self.record.doc, self.record.peer)]

    def closeEvent(self, event):
        self.timer.stop()
        self.reader.close()
        super().closeEvent(event)

    def fresh(self):
        loaded = layer_result.record(self.record.path, self.record.doc["clothId"])
        if (loaded != self.record or scene.project() / "cache" / "pyrrha" != loaded.group.parent):
            raise ValueError("工程或缓存已变化，请重新打开记录。")
        return loaded

    def advance(self):
        try:
            count = next(self.reader, None)
            if count is not None:
                self.notice.setText("已核对 {:,} 个采样时刻…".format(count))
                return
            self.timer.stop()
            self.fresh()
            self.plot.display(self.trace)
            data = self.trace
            series = "子步" if data.samples else "整帧"
            legend = "绿线为{}间距，虚线为布厚。纵轴为毫米，横轴为帧。".format(series)
            if data.series.stride > 1:
                legend += " 长段显示分组极值。"
            self.original = legend
            self.legend.setText(legend)
            self.low.setEnabled(True)
            self.zoom.setEnabled(True)
            self.scrub.setRange(0, len(self.plot.steps)-1)
            self.scrub.setEnabled(True)
            self.minimum()
        except layer_result.ERRORS as exc:
            self.timer.stop()
            self.reader.close()
            for widget in (self.plot, self.scrub, self.legend, self.detail, self.faces,
                           self.zoom, self.low, self.place):
                widget.hide()
            sentence(self.notice, "无法复核间距记录。布面可以独立回放。\n" + str(exc), False)
            self.layout().activate()
            self.resize(self.width(), max(160, self.layout().totalHeightForWidth(self.width())))

    def controls(self):
        self.place.setEnabled(self.selected is not None and not self.controller.active)

    def toggle_zoom(self):
        self.plot.near = self.zoom.isChecked()
        self.zoom.setText("全部间距" if self.plot.near else "放大近距")
        self.legend.setText("近距视图只显示布厚和最小值附近的间距。超出纵轴的曲线已隐藏。"
                            if self.plot.near else self.original)
        self.plot.update()

    def scrubbed(self, index):
        self.choose(self.trace.series.points[index])

    def minimum(self):
        self.choose(self.trace.series.minimum)

    def choose(self, point):
        self.selected = self.plot.pick = point
        blocked = self.scrub.blockSignals(True)
        self.scrub.setValue(bisect_left(self.plot.steps, point.step))
        self.scrub.blockSignals(blocked)
        self.plot.update()
        frame = self.trace.frame(point)
        at = "第 {} 帧".format(short_number(frame))
        if self.trace.samples:
            at += "   ·   第 {} 步".format(point.step)
        self.detail.setText("{}   ·   {:.5f} mm".format(at, 1000*point.gap))
        self.faces.setText("      ".join("{} 面 {}".format(name, n) for name, n in zip(self.names, point.faces)))
        hint = ("定位时视口显示前一整帧，读数来自所选子步。" if point.step % self.trace.substeps else
                "点击曲线查看采样点。定位会切换时间并选中两面。")
        sentence(self.notice, hint)
        self.controls()

    def locate(self):
        if self.controller.active or not self.selected:
            return
        try:
            record = self.fresh()
            names = record.garments()
            self.names = self.labels()
            self.title.setText("  +  ".join(self.names))
            self.choose(self.selected)
            layer_scene.select_faces(names, (record.doc["topologyHash"], record.peer["topologyHash"]),
                                     self.selected.faces, self.trace.frame(self.selected), record.group.name)
        except layer_result.ERRORS as exc:
            sentence(self.notice, str(exc), False)
