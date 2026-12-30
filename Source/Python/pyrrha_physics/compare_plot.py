"""Interactive frame cursor over two displacement traces, in millimetres."""
from PySide2 import QtCore, QtGui, QtWidgets

from .i18n import tr


Qt = QtCore.Qt
Point, Rect = QtCore.QPointF, QtCore.QRectF
PEAK, P95, LIMIT = "#66d7cf", "#b5aeff", "#ffc481"


class Plot(QtWidgets.QWidget):
    picked = QtCore.Signal(float)

    def __init__(self):
        super().__init__()
        self.setAccessibleName(tr("逐帧位移，点击或拖动预览帧"))
        self.setMinimumHeight(self.fontMetrics().height()*10)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.bind(None)

    def bind(self, data):
        self.data = data
        self.frame = data.worst["frame"] if data else None
        self.setCursor(Qt.CrossCursor if data else Qt.ArrowCursor)
        self.setToolTip(tr("拖动预览。长序列按每列的最大值绘制，读数始终对应单帧。") if data else "")
        self.lines = None
        self.update()

    def select(self, frame):
        self.frame = frame
        self.update()

    def area(self):
        u = self.fontMetrics().height()
        return Rect(4.7*u, 2.15*u, max(1., self.width()-6.7*u), max(1., self.height()-4*u))

    def at(self, x):
        box = self.area()
        t = max(0., min(1., (x-box.left())/box.width()))
        return self.data.time(round(t*(len(self.data.peak)-1)))

    def mouseMoveEvent(self, event):
        if self.data and event.buttons() & Qt.LeftButton:
            self.picked.emit(self.at(event.localPos().x()))

    def mousePressEvent(self, event):
        if self.data and event.button() == Qt.LeftButton:
            self.picked.emit(self.at(event.localPos().x()))

    def resizeEvent(self, event):
        self.lines = None

    def curve(self, values, box, top):
        count = len(values)
        steps = min(count, max(2, int(box.width())))
        points = QtGui.QPolygonF()
        for i in range(steps):
            begin, end = i*count//steps, (i+1)*count//steps
            value = max(values[begin:end])
            x = (begin+end-1)*.5/(count-1) if count > 1 else .5
            points.append(Point(box.left()+x*box.width(), box.bottom()-box.height()*value/top))
        return points

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor("#1c252e"))
        p.setPen(QtGui.QColor("#b3c2ce"))
        data = self.data
        if not data:
            p.drawText(self.rect(), int(Qt.AlignCenter), tr("比较后在这里预览逐帧位移"))
            return
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        box, u = self.area(), self.fontMetrics().height()
        top = 1.08*data.worst["mm"] or 1.
        for i, (label, color) in enumerate(((tr("最大位移"), PEAK), ("P95", P95),
                                            (tr("阈值 {:g} mm").format(data.threshold), LIMIT))):
            x = box.left()+i*box.width()/3
            p.setPen(QtGui.QPen(QtGui.QColor(color), 2, Qt.DashLine if i == 2 else Qt.SolidLine))
            p.drawLine(Point(x, u), Point(x+1.4*u, u))
            p.drawText(Rect(x+1.8*u, 0, box.width()/3, 2*u), int(Qt.AlignVCenter), label)
        for i in range(5):
            y = box.bottom()-box.height()*i/4
            p.setPen(QtGui.QColor("#354655"))
            p.drawLine(Point(box.left(), y), Point(box.right(), y))
            p.setPen(QtGui.QColor("#b3c2ce"))
            p.drawText(Rect(0, y-u*.6, 4.2*u, u*1.2), int(Qt.AlignRight|Qt.AlignVCenter),
                       "{:.3g}".format(top*i/4))
        start, end = data.source.start, data.source.end
        ticks = min(4, end-start, int(box.width()/(6*u)))
        for i in range(ticks+1):
            index = round(i*(end-start)/ticks) if ticks else 0
            x = box.left()+box.width()*index/(end-start) if end > start else box.center().x()
            label = "F{}".format(start+index)
            w = self.fontMetrics().horizontalAdvance(label)+4
            p.drawText(Rect(max(0, min(x-w/2, self.width()-w)), box.bottom()+u*.25, w, u*1.4),
                       int(Qt.AlignCenter), label)
        if data.threshold <= top:
            y = box.bottom()-box.height()*data.threshold/top
            p.setPen(QtGui.QPen(QtGui.QColor(LIMIT), 1, Qt.DashLine))
            p.drawLine(Point(box.left(), y), Point(box.right(), y))
        if self.lines is None:
            self.lines = [self.curve(v, box, top) for v in (data.peak, data.p95)]
        for line, color in zip(self.lines, (PEAK, P95)):
            p.setPen(QtGui.QPen(QtGui.QColor(color), 2))
            if len(line) > 1:
                p.drawPolyline(line)
        x = box.left()+box.width()*(self.frame-start)/(end-start) if end > start else box.center().x()
        p.setPen(QtGui.QColor("#e2effb"))
        p.drawLine(Point(x, box.top()), Point(x, box.bottom()))
        for values, color in ((data.peak, PEAK), (data.p95, P95)):
            y = box.bottom()-box.height()*values[data.index(self.frame)]/top
            p.setBrush(QtGui.QColor(color))
            p.drawEllipse(Point(x, y), u*.24, u*.24)
