"""Shared scale along all five segments. Rows refer to a local (u, v) cross."""
from ._qt import QtCore, QtGui, QtWidgets
from .i18n import tr


NAMES = ("0", "+u", "−u", "+v", "−v")
REASONS = {"ordered":"与预期一致","reversed":"与预期相反","uncertain":"无法判断",
           "precision":"精度不足","hit":"单次命中","short":"线段过短","missing":"此线未穿过布面",
           "endpoint":"命中端点","coplanar":"与面共面","tangent":"近切",
           "ambiguous":"边界歧义","crowded":"命中过多","multiple":"多次命中"}
COLORS = ("#60d6d6","#ffb458")
MM = "{:.6f}".format


def label(state):
    return tr(REASONS[state])


def hit_label(side):
    if side["state"]=="hit":
        return "#{}".format(side["hits"][0]["face"])
    return label(side["state"])


def line_columns():
    return [("#",lambda r:r[0],lambda i:NAMES[i]),
            (tr("局部层序"),lambda r:r[1]["state"],label),
            (tr("沿线差 mm"),lambda r:r[1]["deltaMm"],MM),
            (tr("内层"),lambda r:hit_label(r[1]["inner"]),str),
            (tr("外层"),lambda r:hit_label(r[1]["outer"]),str)]


def vec(values):
    return "  ".join("{:.8g}".format(x) for x in values)


def hit_columns():
    return [(tr("衣件"),lambda h:h["cloth"],str),
            (tr("原面"),lambda h:h["face"],str),
            (tr("深度 mm"),lambda h:h["depthMm"],MM),
            ("± mm",lambda h:h["precisionMm"],"{:.4g}".format),
            ("|n·d|",lambda h:h["incidence"],"{:.5g}".format),
            (tr("世界坐标 mm"),lambda h:h["worldMm"],vec),
            (tr("原顶点"),lambda h:h["vertices"],lambda t:" · ".join(map(str,t))),
            (tr("重心坐标"),lambda h:h["barycentric"],vec)]


def global_readings(r):
    start = r["members"][0]["start"]
    return "{}  F{}   ·   {}    |    {}  {:.5f}   ·   {}  {:.5f}\n{}  {:.6f}   ·   {}  {:+.6f}".format(
        tr("起始检查"),start,tr("通过" if r["clear"] else "阻断"),
        tr("整件中面距 mm"),r["gapMm"],tr("名义净距 mm"),r["gapMm"]-r["requiredMm"],
        tr("需大于 mm"),r["layerLimitMm"],tr("余量 mm"),r["layerMarginMm"])


def verdict(r):
    c = r["lines"][0]
    if c["deltaMm"] is not None:
        center = "{:+.6f} mm".format(c["deltaMm"])
    elif c["state"]=="precision":
        center = label("precision")
    else:
        center = "  ·  ".join(tr(name)+" "+label(c[k]["state"]) for name,k in (
            ("内层","inner"),("外层","outer")) if c[k]["state"]!="hit")
    title = "{}   ·   {}   ·   {}  {}".format(
        label(r["state"]),tr("有效线 {} / 5").format(r["valid"]),tr("中心"),center)
    if r["mixed"]:
        title += "    ·    "+tr("局部方向冲突")
    return title


class CrossSection(QtWidgets.QWidget):
    picked = QtCore.Signal(int)

    def __init__(self):
        super().__init__()
        self.result = self.selected = None
        self.length = 0.
        self.offset = 0.
        self.rows = []
        self.setMinimumHeight(self.fontMetrics().height()*10)
        self.setMaximumHeight(self.fontMetrics().height()*15)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding,QtWidgets.QSizePolicy.Expanding)

    def show_data(self, length, offset, result=None, selected=None):
        self.length,self.offset = length,offset
        self.result,self.selected = result,selected
        self.update()

    def mousePressEvent(self, event):
        if not self.result or not self.rows:
            return
        p = event.position() if hasattr(event,"position") else event.localPos()
        self.picked.emit(min(range(5),key=lambda i:abs(self.rows[i]-p.y())))

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        try:
            self.draw(p)
        finally:
            p.end()

    def draw(self,p):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setLayoutDirection(QtCore.Qt.LeftToRight)
        p.fillRect(self.rect(),QtGui.QColor("#15222d"))
        h = self.fontMetrics().height()
        top = 2.*h
        pitch = (self.height()-3.25*h)/5.
        self.rows = [top+(i+.5)*pitch for i in range(5)]
        radius = max(3.,.24*h)
        cx,cy = min(self.width()*.18,4.4*h),self.height()*.50
        arm = min(.64*cx,1.95*pitch)
        start,end = 2*cx+2*h,self.width()-h
        width = max(1.,end-start)
        light = "#e0eaf2"

        def pen(color, size=1):
            p.setPen(QtGui.QPen(QtGui.QColor(color),size))

        def text(x,y,value,color=light):
            pen(color)
            p.drawText(QtCore.QPointF(x,y),value)

        def line(x1,y1,x2,y2):
            p.drawLine(QtCore.QLineF(x1,y1,x2,y2))

        def mark(x,y,color,circle=True):
            pen(color,1.5)
            p.setBrush(QtGui.QColor(color))
            if circle:
                p.drawEllipse(QtCore.QPointF(x,y),radius,radius)
            else:
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawRect(QtCore.QRectF(x-radius*1.35,y-radius*1.35,radius*2.7,radius*2.7))

        # Plane at the left. The arrow above the tracks points outward.
        pen("#64798c")
        line(cx-arm,cy,cx+arm,cy)
        line(cx,cy-arm,cx,cy+arm)
        for i,(u,v) in enumerate(((0,0),(1,0),(-1,0),(0,1),(0,-1))):
            x,y = cx+u*arm,cy-v*arm
            color = "#ffe084" if self.selected==i else "#9db3c3"
            mark(x,y,color)
            text(x-.5*h,y-.6*h,NAMES[i],color)
        text(h*.5,self.height()-.45*h,"±{:g} mm".format(self.offset))
        pen("#b4c8d9",1.3)
        y = 1.75*h
        line(start,y,end,y)
        line(end-7,y-4,end,y)
        line(end-7,y+4,end,y)
        text(start,1.25*h,"0")
        length = "{:g} mm".format(self.length)
        text(end-self.fontMetrics().horizontalAdvance(length),1.25*h,length)
        for i,y in enumerate(self.rows):
            if i==self.selected:
                p.fillRect(QtCore.QRectF(start-1.8*h,y-.46*pitch,width+2.2*h,.92*pitch),QtGui.QColor("#324858"))
            text(start-1.55*h,y+.3*h,NAMES[i])
            pen("#678497")
            line(start,y,end,y)
            if not self.result:
                continue
            row = self.result["lines"][i]
            for side,key in enumerate(("inner","outer")):
                for hit in row[key]["hits"]:
                    x = start+width*(hit["depthMm"]/self.length)
                    mark(x,y,COLORS[side],not side)
        for x,color,word,circle in ((start,COLORS[0],"内层",True),(start+.52*width,COLORS[1],"外层",False)):
            mark(x,self.height()-.73*h,color,circle)
            title = self.fontMetrics().elidedText(tr(word),QtCore.Qt.ElideRight,int(.50*width-2*radius))
            text(x+2*radius,self.height()-.4*h,title,color)
