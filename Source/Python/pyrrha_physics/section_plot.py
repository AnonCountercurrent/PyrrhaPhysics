"""An equal-scale local millimetre view. No Maya model editor or scene objects."""
import math

from ._qt import QtCore, QtGui, QtWidgets

from .i18n import tr
from .section import line_distance


CLOTH, TARGET, PROXY, OTHER, OTHER_PROXY = "#ffcf74", "#65dbf7", "#f994cb", "#b8c8db", "#a6a6d0"
LABELS = ("布面", "动画目标", "求解代理", "其他目标", "其他代理")
PEER = 5
COLORS = (CLOTH, TARGET, PROXY, OTHER, OTHER_PROXY, "#70e4ad")
CUTS = {"cut":"截线", "tangent":"切点", "edge":"沿边", "coplanar":"共面边"}
Point = QtCore.QPointF
Rect = QtCore.QRectF
Qt = QtCore.Qt


def increment(distance):
    factor = 10 ** math.floor(math.log10(distance))
    return next(n * factor for n in (1, 2, 5, 10, 20) if n * factor >= distance)


def pen(color, width, dashed=False):
    result = QtGui.QPen(QtGui.QColor(color))
    result.setWidthF(width)
    result.setCapStyle(Qt.RoundCap)
    if dashed:
        result.setDashPattern([3., 2.2])
    return result


class SectionPlot(QtWidgets.QWidget):
    hovered = QtCore.Signal(str)
    zoomed = QtCore.Signal(float)

    def __init__(self):
        super().__init__()
        self.data = None
        self.layers = []
        self.zoom = 1.
        self.pan = Point()
        self.drag = None
        self.others = True
        self.setMinimumHeight(160)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setAccessibleName(tr("首错局部剖面"))

    def set_section(self, data, names=None, faces=None, focus=None):
        self.data = data
        self.labels = [tr(label) for label in LABELS]
        self.fabric_color = CLOTH
        joint = faces and faces.info
        if joint:
            self.labels[0] = faces.names[0]
            self.labels.append(faces.names[1])
            split = joint["members"][1]["faceBase"]
            if focus is not None and focus >= split:
                self.fabric_color = COLORS[PEER]
        self.layers.clear()
        if data:
            uid = data["options"]["colliderId"]
            for surface in data["surfaces"]:
                identity = surface["id"]
                if surface["type"] == "cloth":
                    if joint:
                        groups = ([], [])
                        for line in surface["lines"]:
                            i = int(line[0] >= split)
                            groups[i].append([line[0] - joint["members"][i]["faceBase"]] + line[1:])
                        for i, lines in enumerate(groups):
                            self.layers.append(((0, PEER)[i], faces.names[i], lines))
                        continue
                    style, name = 0, self.labels[0]
                else:
                    style = (1 if identity == uid else 3) + int(surface["type"] == "proxy")
                    name = names.get(identity, identity[:8]) + " · " + self.labels[1 if style in (1, 3) else 2]
                self.layers.append((style, name, surface["lines"]))
            self.layers.sort(key=lambda layer: (layer[0] in (3, 4), layer[0] in (0, PEER), layer[0]%2),
                             reverse=True)
        self.reset()

    def show_others(self, value):
        self.others = value
        self.hovered.emit("")
        self.update()

    def unit(self):
        return max(1., self.fontMetrics().height() / 15.)

    def area(self):
        margin = 7*self.unit()
        header = 34*self.unit()
        return Rect(margin, header, max(1., self.width()-2*margin), max(1., self.height()-2*header))

    def scale(self):
        box = self.area()
        return min(box.width(), box.height()) * self.zoom / (2*self.data["radiusMm"])

    def screen(self, x, y):
        point = self.area().center() + self.pan
        return point + Point(x, -y)*self.scale()

    def local(self, point):
        offset = Point(point) - self.area().center() - self.pan
        scale = self.scale()
        return offset.x()/scale, -offset.y()/scale

    def constrain(self):
        if self.data:
            half = self.data["radiusMm"] * self.scale()
            box = self.area()
            def limit(value, size):
                extent = max(0., half - .5*size)
                return max(-extent, min(extent, value))
            self.pan = Point(limit(self.pan.x(), box.width()), limit(self.pan.y(), box.height()))

    def reset(self):
        self.pan = Point()
        self.zoom = 1.
        self.drag = None
        self.unsetCursor()
        self.hovered.emit("")
        self.zoomed.emit(1.)
        self.update()

    def magnify(self, factor, point=None):
        if self.data:
            before = self.zoom
            self.zoom = max(1., min(300., before*factor))
            offset = Point(point) - self.area().center() if point is not None else Point()
            self.pan = offset - (offset-self.pan)*(self.zoom/before)
            self.constrain()
            self.hovered.emit("")
            self.zoomed.emit(self.zoom)
            self.update()

    def resizeEvent(self, event):
        self.constrain()
        super().resizeEvent(event)

    def wheelEvent(self, event):
        delta = max(-5., min(5., event.angleDelta().y()/120.))
        self.magnify(1.3**delta, event.position())
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.reset()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.data:
            self.drag = event.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.unsetCursor()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.pan += Point(event.pos()-self.drag)
            self.drag = event.pos()
            self.constrain()
            self.update()
        if self.data:
            if event.pos().y() < self.area().top():
                self.hovered.emit(" · ".join(self.labels[i] for i in self.legend_indices()))
            else:
                self.hovered.emit(self.identify(event.pos()))

    def leaveEvent(self, event):
        self.hovered.emit("")

    def identify(self, point):
        x, y = self.local(point)
        threshold = 5*self.unit()/self.scale()
        matches = []
        for style, name, lines in self.layers:
            if style in (3, 4) and not self.others:
                continue
            for line in lines:
                distance = line_distance(x, y, line)
                if distance <= threshold:
                    matches.append((distance, tr("{} · {}号三角面 · {}").format(name, line[0], tr(CUTS[line[1]]))))
        if not matches:
            return ""
        matches.sort()
        extra = tr("  等 {} 项").format(len(matches)) if len(matches)>2 else ""
        return "    /    ".join(v for d, v in matches[:2]) + extra

    def grid(self, painter, box, origin, step):
        painter.setPen(pen("#344352", self.unit()*.75))
        for along in (True, False):
            low, high, start = ((box.left(), box.right(), origin.x()) if along else
                                (box.top(), box.bottom(), origin.y()))
            for i in range(math.ceil((low-start)/step), math.floor((high-start)/step)+1):
                v = start + i*step
                if along:
                    painter.drawLine(Point(v, box.top()), Point(v, box.bottom()))
                else:
                    painter.drawLine(Point(box.left(), v), Point(box.right(), v))

    def geometry(self, painter, origin, scale):
        for style, _, lines in self.layers:
            if not lines or (style in (3, 4) and not self.others):
                continue
            width = self.unit() * (1.55 if style in (3, 4) else 2.6)
            strokes, points = [], []
            for _, kind, x1, y1, x2, y2 in lines:
                one = origin + Point(scale*x1, -scale*y1)
                two = origin + Point(scale*x2, -scale*y2)
                if kind == "tangent" or one == two:
                    points.append(one)
                else:
                    strokes.append(QtCore.QLineF(one, two))
            painter.setPen(pen(COLORS[style], width, style in (2, 4)))
            if strokes:
                painter.drawLines(strokes)
            if points:
                painter.setPen(pen(COLORS[style], width*1.5))
                painter.drawPoints(QtGui.QPolygonF(points))

    def markers(self, painter, origin, scale):
        unit = self.unit()
        mode = self.data["options"]["mode"]
        offset = Point(0., .5 * self.data["distanceMm"] * scale)
        a, b = origin+offset, origin-offset
        colors = {"target":(self.fabric_color, TARGET), "proxy":(self.fabric_color, PROXY),
                  "tracking":(TARGET, PROXY)}
        painter.setPen(pen("#0a111b", 4*unit))
        painter.drawLine(a, b)
        painter.setPen(pen("#fbfaff", 1.4*unit))
        painter.drawLine(a, b)
        for point, code in zip((a, b), colors[mode]):
            painter.setBrush(QtGui.QColor(code))
            painter.setPen(pen("#101720", 1.6*unit))
            painter.drawEllipse(point, 4.8*unit, 4.8*unit)
        painter.setBrush(Qt.NoBrush)

    def legend_indices(self):
        visible = list(range(5 if self.others else 3))
        if len(self.labels) > PEER:
            visible.insert(1, PEER)
        return visible

    def legend(self, painter):
        fm = self.fontMetrics()
        unit = self.unit()
        visible = self.legend_indices()
        labels = list(self.labels)

        # There is space for two text rows above the plot. Keep the two
        # garment names together and shorten only labels that cannot fit.
        available = self.width() - 12*unit
        padding = 37*unit
        widths = {i:fm.horizontalAdvance(labels[i]) for i in visible}
        rows = [visible]
        if sum(widths.values()) + padding*len(visible) > available:
            split = (len(visible)+1)//2
            rows = [visible[:split], visible[split:]]
        for index, row in enumerate(rows):
            space = available - padding*len(row)
            for n, i in enumerate(sorted(row, key=widths.get)):
                limit = max(0, int(space/(len(row)-n)))
                if widths[i] > limit:
                    labels[i] = fm.elidedText(labels[i], Qt.ElideRight, limit)
                    widths[i] = fm.horizontalAdvance(labels[i])
                space -= widths[i]
            total = sum(padding + widths[i] for i in row)
            x = max(6*unit, (self.width()-total)/2)
            y = (17 if len(rows)==1 else 9+16*index)*unit
            for i in row:
                painter.setPen(pen(COLORS[i], 2*unit, i in (2, 4)))
                painter.drawLine(Point(x, y), Point(x+15*unit, y))
                painter.setPen(QtGui.QColor("#ebeff4"))
                painter.drawText(Point(x+21*unit, y+fm.ascent()*.36), labels[i])
                x += padding + widths[i]

    def ruler(self, painter, length, pixels):
        u = self.unit()
        x, y = 14*u, self.height()-17*u
        painter.setPen(pen("#dfeefc", 1.6*u))
        painter.drawLine(Point(x,y), Point(x+pixels,y))
        for where in (x,x+pixels):
            painter.drawLine(Point(where,y-4*u), Point(where,y+4*u))
        painter.drawText(Point(x+pixels+9*u,y+4*u), tr("{:g} mm / 格").format(length))
        painter.drawText(Rect(x, y-11*u, self.width()-2*x, 22*u), Qt.AlignRight | Qt.AlignVCenter,
                         tr("横纵等比例    ·    视图 ×{:.2f}").format(self.zoom))

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        try:
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.fillRect(self.rect(), QtGui.QColor("#151c26"))
            if not self.data:
                return
            area = self.area()
            scale = self.scale()
            origin = self.screen(0,0)
            half = self.data["radiusMm"]*scale
            box = Rect(origin.x()-half, origin.y()-half, 2*half, 2*half).intersected(area)
            p.fillRect(box, QtGui.QColor("#1d2836"))
            p.save()
            try:
                p.setClipRect(box)
                step = increment(30*self.unit()/scale)
                self.grid(p, box, origin, step*scale)
                self.geometry(p, origin, scale)
                self.markers(p, origin, scale)
            finally:
                p.restore()
            self.legend(p)
            self.ruler(p, step, step*scale)
        finally:
            p.end()
