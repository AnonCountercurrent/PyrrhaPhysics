"""Exact accepted cache samples. Gaps in the stream remain empty."""
from math import ceil

from ._qt import QtCore, QtGui, QtWidgets
from .i18n import tr


def frame(report, step):
    return report["start"] + step / report["substeps"]


class _Trace:
    """Keep the exact sample coordinates. A missing value breaks the polyline."""

    def __init__(self, values, x, origin, height, minimum):
        valid = [value for value in values if value is not None]
        self.top = max(valid + [minimum])
        self.bottom = min(valid + [0.])
        self.origin = origin
        self.scale = height / (self.top - self.bottom)
        self.path = QtGui.QPainterPath()
        self.points = []
        dots, starts = [], []
        previous = None
        for i, value in enumerate(values):
            point = None
            if value is not None:
                point = QtCore.QPointF(x(i), self.y(value))
                if previous is None:
                    self.path.moveTo(point)
                else:
                    self.path.lineTo(point)
                (starts if previous is None or len(values) < 100 else dots).append(point)
            self.points.append(point)
            previous = point
        self.markers = [(QtGui.QPolygonF(group), width)
                        for group, width in ((starts, 4.8), (dots, 2.8)) if group]

    def y(self, value):
        return self.origin + self.scale*(self.top-value)

    def paint(self, painter, color):
        pen = QtGui.QPen(color, 1.6)
        painter.strokePath(self.path, pen)
        pen.setCapStyle(QtCore.Qt.RoundCap)
        for group, size in self.markers:
            pen.setWidthF(size)
            painter.setPen(pen)
            painter.drawPoints(group)

    def highlight(self, painter, color, index):
        selected = self.points[index]
        if selected is not None:
            painter.setPen(QtGui.QPen(color, 1.6))
            painter.setBrush(color)
            painter.drawEllipse(selected, 3., 3.)


class GripPlot(QtWidgets.QWidget):
    picked = QtCore.Signal(int)

    def __init__(self):
        super().__init__()
        self.samples = []
        self.traces = self.layer = None
        self.extent = None
        self.index = 0
        self.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.setMinimumHeight(10*self.fontMetrics().height())
        self.setCursor(QtCore.Qt.CrossCursor)

    def display(self, report, index):
        self.index = index
        samples = report["timeline"] if report else []
        if samples is not self.samples:
            self.traces = self.layer = None
            self.samples = samples
        self.report = report
        self.update()

    def _axis(self):
        margin = min(self.width()*.24, self.fontMetrics().height()*5)
        return margin, max(self.width()-margin*2, 1.)

    def mousePressEvent(self, event):
        if self.samples and event.button() == QtCore.Qt.LeftButton:
            x, width = self._axis()
            ratio = min(1., max(0., (event.pos().x()-x)/width))
            self.picked.emit(round((len(self.samples)-1)*ratio))

    def mouseMoveEvent(self, event):
        if self.samples and event.buttons() & QtCore.Qt.LeftButton:
            x, width = self._axis()
            ratio = min(1., max(0., (event.pos().x()-x)/width))
            self.picked.emit(round((len(self.samples)-1)*ratio))

    def _draw_series(self, painter, colors):
        for trace, color in zip(self.traces, colors):
            trace.paint(painter, QtGui.QColor(color))

    def _curves(self, painter, colors):
        # A long trace can contain thousands of overlapping antialiased dots.
        # Reuse only the curves, keeping the overlay and labels independent.
        ratio = self.devicePixelRatioF()
        w, h = ceil(self.width()*ratio), ceil(self.height()*ratio)
        if len(self.samples) < 512 or w*h > 4*1024*1024:
            self.layer = None
            self._draw_series(painter, colors)
            return
        key = ratio, colors
        if self.layer is None or self.layer[0] != key:
            pixmap = QtGui.QPixmap(w, h)
            if pixmap.isNull():
                self._draw_series(painter, colors)
                return
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(QtCore.Qt.transparent)
            canvas = QtGui.QPainter(pixmap)
            try:
                canvas.setRenderHint(QtGui.QPainter.Antialiasing)
                self._draw_series(canvas, colors)
            finally:
                canvas.end()
            self.layer = key, pixmap
        painter.drawPixmap(0, 0, self.layer[1])

    def paintEvent(self, event):
        if not self.samples:
            return
        p = QtGui.QPainter(self)
        try:
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.fillRect(self.rect(), self.palette().base())
            ink = self.palette().text().color()
            dark = self.palette().base().color().lightness() < 130
            colors = ("#80ceff", "#ffba68", "#5cdbc6") if dark else ("#265da0", "#9c4400", "#006958")
            left, width = self._axis()
            line = self.fontMetrics().height()
            height = (self.height()-line*1.25)/3
            count = len(self.samples)
            def x(i):
                return left + width*(i/(count-1) if count>1 else .5)
            extent = self.width(), self.height(), line
            if self.traces is None or self.extent != extent:
                series = ([r["strength"] for r in self.samples],
                          [r.get("errorMm") for r in self.samples],
                          [r.get("contact", {}).get("gapMm") for r in self.samples])
                self.traces = [_Trace(values, x, height*j+line+3, height-line-7, 1. if not j else .001)
                               for j, values in enumerate(series)]
                self.extent = extent
                self.layer = None
            p.setPen(self.palette().mid().color())
            p.drawLine(QtCore.QLineF(x(self.index), 0, x(self.index), height*3))
            titles = (tr("强度"), tr("目标偏差")+" · mm", tr("实算净距")+" · mm")
            for j, trace in enumerate(self.traces):
                base = height*j
                p.setPen(ink)
                p.drawText(QtCore.QRectF(left, base, width, line), QtCore.Qt.AlignLeft, titles[j])
                if not trace.markers:
                    p.drawText(QtCore.QRectF(left, base+line, width, height-line),
                               QtCore.Qt.AlignCenter, tr("未记录") if j==2 else tr("此段不施力。"))
                    continue
                for value in (trace.top, trace.bottom):
                    box = QtCore.QRectF(0, trace.y(value)-line/2, left-5, line)
                    p.drawText(box, QtCore.Qt.AlignRight, "{:.3g}".format(value))
                p.setPen(self.palette().mid().color())
                p.drawLine(QtCore.QLineF(left, trace.y(0), left+width, trace.y(0)))
            self._curves(p, colors)
            for trace, color in zip(self.traces, colors):
                trace.highlight(p, QtGui.QColor(color), self.index)
            p.setPen(ink)
            for i in sorted({0, count-1}):
                p.drawText(QtCore.QRectF(x(i)-left, 3*height, 2*left, line), QtCore.Qt.AlignCenter,
                           "F{:.12g}".format(frame(self.report, self.samples[i]["step"])))
        finally:
            p.end()
