"""Same-scale rulers for target and proxy segments in the original failed sample."""
from PySide2 import QtCore, QtGui, QtWidgets

from .i18n import left_to_right, tr
from .gap import MODES
from .section_plot import CLOTH, TARGET, PROXY, OTHER, Point, Rect, Qt, increment, pen

TITLES = {"target":"动画目标", "proxy":"求解代理"}
COLORS = {"target":TARGET, "proxy":PROXY}
EXPLANATION = {
    "empty":"此线未穿过布面",
    "coincident":"两端重合或极近，无法取线",
    "endpoint":"布面贴着端点，穿布次数不确定",
    "grazing":"沿布面擦过，穿布次数不确定",
    "ambiguous":"开边、重合或折返，不确定",
    "crowded":"命中过多，未计算下界",
}
ALERT = "#ffac87"
MUTED = "#aec1d2"
TEXT = "#edf3fa"


def short(line):
    return line["state"] == "measured" and line["slackMm"] < -1.e-6


def reading(line):
    if line["state"] != "measured":
        return tr(EXPLANATION[line["state"]])
    slack = line["slackMm"]
    if abs(slack) <= 1.e-6:
        return tr("接近下界")
    if short(line):
        return tr("缺 {:.5f} mm").format(-slack)
    return tr("高于下界 {:.5f} mm").format(slack)


class GapPlot(QtWidgets.QWidget):
    picked = QtCore.Signal(str, int)

    def __init__(self):
        super().__init__()
        self.data = self.highlight = None
        self.setAccessibleName(tr("两条最短线上的穿布位置，等比例尺（mm）"))
        self.setMouseTracking(True)
        self.setMinimumHeight(self.fontMetrics().height()*10)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)

    def set_data(self, data, faces=None):
        self.data = data
        self.faces = faces
        self.highlight = None
        self.update()

    def select(self, where):
        self.highlight = where
        self.update()

    def unit(self):
        return float(self.fontMetrics().height())

    def scale(self):
        longest = max(1.e-5, *(self.data[mode]["spanMm"] for mode in MODES))
        return max(1., self.width()-3*self.unit())/longest

    def at(self, mode, mm):
        return Point(self.unit()*1.5 + self.scale()*mm, self.height()*(.25 if mode=="target" else .62))

    def nearest(self, point):
        if self.data:
            matches = [((self.at(m,h["distanceMm"])-point).manhattanLength(), m, i)
                       for m in MODES for i,h in enumerate(self.data[m]["hits"])]
            if matches:
                d, mode, i = min(matches)
                if d <= self.unit():
                    return mode, i

    def mouseMoveEvent(self, event):
        where = self.nearest(event.localPos())
        self.setCursor(Qt.PointingHandCursor if where else Qt.ArrowCursor)
        text = ""
        if where:
            mode, i = where
            hit = self.data[mode]["hits"][i]
            face = self.faces.describe(hit["face"]) if self.faces else tr("布三角 {}").format(hit["face"])
            text = tr("{} · {} · 距起点 {:.6f} mm").format(tr(TITLES[mode]), face, hit["distanceMm"])
        if not text and self.data and self.width() < self.text_width():
            text = "\n".join(" · ".join(filter(None, self.labels(mode))) for mode in MODES)
            text += "\n" + self.caption()
        self.setToolTip(text)

    def mousePressEvent(self, event):
        where = self.nearest(event.localPos())
        if event.button() == Qt.LeftButton and where:
            self.picked.emit(*where)
            event.accept()
        else:
            super().mousePressEvent(event)

    def draw_text(self, painter, text, rect, color, align=Qt.AlignLeft):
        painter.setPen(QtGui.QColor(color))
        painter.drawText(rect, int(align|Qt.AlignVCenter),
                         self.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width())))

    def labels(self, mode):
        line = self.data[mode]
        name = tr(TITLES[mode]) + "   " + left_to_right("{:.5f} mm".format(line["spanMm"]))
        lower = tr("下界 {:.5f} mm").format(line["requiredMm"]) if line["state"] == "measured" else ""
        return name, lower, reading(line)

    def caption(self):
        return tr("单位 mm    ·    同一比例尺    ·    实心计入下界，空心仅记交点")

    def text_width(self):
        """Leave room for long readings without changing the scale of either line."""
        fm = self.fontMetrics()
        longest = max(sum(fm.horizontalAdvance(text) for text in self.labels(mode)) for mode in MODES)
        return int(max(longest + 4*self.unit(), fm.horizontalAdvance(self.caption()) + self.unit()))

    def grid(self, painter):
        u = self.unit()
        bottom = self.height()*.78
        spacing = increment(6*u/self.scale())
        x, n = self.at("target",0.).x(), 0
        while x < self.width()-.55*u:
            painter.setPen(pen("#374552",1))
            painter.drawLine(Point(x,self.height()*.165), Point(x,bottom))
            self.draw_text(painter, "{:g}".format(spacing*n),Rect(x-u*1.45,bottom,u*3,u*1.3),
                           MUTED,Qt.AlignHCenter)
            n += 1
            x = self.at("target",n*spacing).x()
        self.draw_text(painter, self.caption(), Rect(u*.5,self.height()-u*1.18,self.width()-u,u*1.08), MUTED,
                       Qt.AlignHCenter)

    def segment(self, painter, mode):
        line, color = self.data[mode], COLORS[mode]
        a, b = self.at(mode,0.), self.at(mode,line["spanMm"])
        u, w = self.unit(), self.width()-2*self.unit()
        y = a.y()-self.height()*.225
        words = self.labels(mode)
        widths = [self.fontMetrics().horizontalAdvance(text)+2 for text in words]
        colors = (color, TEXT, ALERT if short(line) else TEXT)
        alignment = (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight)
        # Share spare space between labels. If the user shrinks the window,
        # shorten each label proportionally instead of letting them overlap.
        scale = min(1., max(0., w-u)/sum(widths))
        gap = (w-scale*sum(widths))/2
        x = u
        for text, width, ink, align in zip(words, widths, colors, alignment):
            self.draw_text(painter, text, Rect(x,y,width*scale,u*1.4), ink, align)
            x += width*scale + gap
        painter.setPen(pen(color, .14*u, mode=="proxy"))
        painter.drawLine(a,b)
        for p in (a,b):
            painter.drawLine(p-Point(0,.50*u),p+Point(0,.50*u))
        for i,h in enumerate(line["hits"]):
            point = self.at(mode,h["distanceMm"])
            counted = i in line["selected"]
            painter.setPen(pen(CLOTH if counted else OTHER,.12*u))
            painter.setBrush(QtGui.QColor(CLOTH if counted else "#17212c"))
            painter.drawEllipse(point,.32*u,.32*u)
        if self.highlight and self.highlight[0] == mode:
            p = self.at(mode, line["hits"][self.highlight[1]]["distanceMm"])
            painter.setBrush(Qt.NoBrush)
            painter.setPen(pen("#ffffff",.09*u))
            painter.drawEllipse(p,.54*u,.54*u)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        try:
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.fillRect(self.rect(), QtGui.QColor("#17212c"))
            if self.data:
                self.grid(painter)
                for mode in MODES:
                    self.segment(painter,mode)
        finally:
            painter.end()
