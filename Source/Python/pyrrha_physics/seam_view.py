"""Material coordinates above, a single continuous zipper schedule below."""
import re
from ._qt import QtCore, QtGui, QtWidgets
from .i18n import StatusText, tr

MAX_VISIBLE = 350


def issue(error):
    # Keep the original worker message available for troubleshooting.
    match = re.search(r"Quantization on ([AB]) edge (\d+) to (\d+)", str(error))
    if match:
        return StatusText("进度精度不足 · {} #{} → #{}", *match.groups())
    match = re.search(r"Side ([AB]) (missing chain edge at|zero segment ending at|"
                      r"collapsed start edge ending at|zero or invalid edge ending at) (\d+)", str(error))
    if match:
        side, reason, vertex = match.groups()
        label = "边链断开 · {} #{}" if reason.startswith("missing") else "边长为零 · {} #{}"
        return StatusText(label, side, vertex)
    return None


def visible(rows, chosen):
    if len(rows) <= MAX_VISIBLE:
        return rows
    # Keep both end pairs. Replace one interior sample with the user's pick.
    indices = [round(i*(len(rows)-1)/(MAX_VISIBLE-1)) for i in range(MAX_VISIBLE)]
    if chosen[0] not in indices:
        at = min(range(1, MAX_VISIBLE-1), key=lambda i: abs(indices[i]-chosen[0]))
        indices[at] = chosen[0]
    return [rows[i] for i in indices]


def _key(t, side):
    if t[5] == (side == "b"):
        return t[1], t[1], 0.
    return t[2], t[3], t[4]


def _text(key):
    a, b, mix = key
    return str(a) if a == b else "{} → {}  ({:.5g})".format(a, b, mix)


def endpoint(t, side):
    return _text(_key(t, side))


def columns(gaps):
    items = [("#", lambda t: t[0]+1, str),
             ("A", lambda t: _key(t,"a"), _text),
             ("B", lambda t: _key(t,"b"), _text)]
    if gaps:
        items += [(tr("最大 (mm)"), lambda t: gaps["maxMm"][t[0]], "{:.4f}".format),
                  (tr("帧"), lambda t: gaps["frame"][t[0]], str)]
    items += [("u", lambda t: t[6], "{:.9g}".format),
              (tr("初长 mm"), lambda t: t[7], "{:.4f}".format),
              (tr("启动偏移 · 帧"), lambda t: t[8], "{:.12g}".format),
              (tr("首个生效步"), lambda t: t[9], str),
              (tr("收紧完成步"), lambda t: t[10], str)]
    return items


def intervals(result):
    output = []
    for span in result["segments"]:
        a,b = span["aMm"], span["bMm"]
        ids = ["{}  {}→{}".format(k, span["from"][i], span["to"][i]) for i,k in enumerate("AB")]
        output.append("u  {:g}–{:g}    {}    {}    ·    {:.3f} / {:.3f} mm    Δ {:+.3f} mm    A/B  {}".format(
            span["first"]*1.e-9,span["last"]*1.e-9,ids[0],ids[1],a,b,a-b,
            "{:.4f}".format(a/b) if b else "—"))
    return "\n".join(output)


def header(b, r, start):
    rows = ["A   {}  ({})     ↔     B   {}  ({})".format(
        b["a"]["cloth"],len(b["a"]["ids"]),b["b"]["cloth"],len(b["b"]["ids"]))]
    mode = ("已存弧长" if b["saved"] else "创建弧长") if b["a"]["arc"] else "逐点配对"
    rows.append("{}    ·    {}    ·    {} F{:.12g}    ·    {}  {}".format(
        tr("启用缝线" if b["enabled"] else "已停用缝线"),tr(mode),tr("测量帧"),
        b["frame"],tr("每帧子步"),b["substeps"]))
    if r:
        rows.append("{}  F{}     A / B   {:.4f} / {:.4f} mm     ·    B   {}".format(
            tr("起始帧"),start,r["lengthA"],r["lengthB"],tr("反向" if r["reverse"] else "正向")))
        if r["ambiguous"]:
            rows.append(tr("正反代价相同，请核对方向。"))
        if r["chainIssue"]:
            rows.append(issue(r["chainIssue"]) or tr("请核对两侧边链、方向和标志点。"))
        if r["needsContact"]:
            rows.append(tr("联合解算需要两件都开启自碰撞。"))
    return "\n".join(rows)


def summary(b, r):
    hold = ("{}  {}".format(tr("最后保持步"),r["lastStep"])
            if r["lastStep"] else tr("持续保持"))
    notes = ["{}  {:g}    ·    {}  {:g} → {:g}    ·    {}".format(
        tr("每对刚度 N/m"),b["stiffness"],tr("松弛长度 mm"),1000*b["gap"],r["slackMm"],hold)]
    notes.append("    ·    ".join("{}  {}".format(tr(label),b[k]) for label,k in (
        ("延迟帧数","delay"),("收紧帧数","close"),("拉链帧数","zip"),("保持帧数","hold"))))
    if "gaps" in r:
        g = r["gaps"]
        notes.append("{}   F{}–{}   ·   {}   {:.4f} mm   ·   {}".format(
            tr("整帧"),g["first"],g["last"],tr("实算开缝"),max(g["maxMm"]),g["job"]))
    elif r["trial"]:
        notes.append(tr("此方案未求解。"))
    else:
        notes.append(tr("生效后，超过当步松弛长度才有拉力。"))
    if len(r["lines"]) > MAX_VISIBLE:
        notes.append(tr("图中显示 {} / {} 条配对线").format(MAX_VISIBLE, len(r["lines"])))
    return "\n".join(notes)


class SeamView(QtWidgets.QWidget):
    picked = QtCore.Signal(int)

    def __init__(self, binding):
        super().__init__()
        self.setMinimumHeight(12*self.fontMetrics().height())
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding,QtWidgets.QSizePolicy.Expanding)
        self.binding = binding
        self.reset(None,None)

    def reset(self, report, chosen):
        self.report = report
        self.chosen = chosen
        self.hits = []
        self.setVisible(bool(report))
        self.update()

    def mousePressEvent(self, event):
        if not self.hits or event.button() != QtCore.Qt.LeftButton:
            return
        p = event.position() if hasattr(event,"position") else event.localPos()
        candidates = [(abs(p.x()-(a+(b-a)*(p.y()-top)/(bottom-top))),i)
                      for a,b,top,bottom,i in self.hits if top <= p.y() <= bottom]
        if candidates:
            distance, index = min(candidates)
            if distance <= max(5, self.fontMetrics().height()*.45):
                self.picked.emit(index)

    def paintEvent(self, event):
        if not self.report:
            return
        p = QtGui.QPainter(self)
        try:
            self.paint(p)
        finally:
            p.end()

    def paint(self, p):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(),QtGui.QColor("#15222d"))
        p.setLayoutDirection(QtCore.Qt.LeftToRight)
        h = self.fontMetrics().height()
        pad = 2*h
        width = max(1,self.width()-2*pad)
        y0, y1 = 1.65*h, .43*self.height()
        rows = self.report["lines"]
        b = self.binding
        delay, duration = b["delay"], b["close"]
        sweep = abs(b["zip"]) if len(rows)>1 else 0
        span = max(1, delay+sweep+duration+b["hold"])
        lines = visible(rows, self.chosen)
        self.hits = []

        def pen(color, w=1):
            p.setPen(QtGui.QPen(QtGui.QColor(color),w))

        def line(x,y,u,v):
            p.drawLine(QtCore.QLineF(x,y,u,v))

        def label(x,y,s,right=False):
            pen("#e6eef5")
            p.drawText(QtCore.QPointF(x-(self.fontMetrics().horizontalAdvance(s) if right else 0),y),s)

        for y,side in ((y0,"a"),(y1,"b")):
            ids = b[side]["ids"]
            flip = side=="b" and self.report["reverse"]
            pen("#7590a6",2)
            line(pad,y,pad+width,y)
            label(.45*h,y+.35*h,side.upper())
            text_y = y-.6*h if side=="a" else y+1.32*h
            label(pad,text_y,str(ids[-1 if flip else 0]))
            if len(ids)>1:
                label(pad+width,text_y,str(ids[0 if flip else -1]),True)

        # Each horizontal stroke runs from the exact delay boundary to
        # closure. The row coordinate is the common material progression.
        origin = y1+1.95*h
        height = max(h,self.height()-origin-1.6*h)
        pen("#556d81")
        for t in sorted({0,delay,delay+sweep+duration,span}):
            x = pad+width*t/span
            line(x,origin,x,origin+height)
        label(pad,self.height()-.35*h,"F+0")
        label(pad+width,self.height()-.35*h,"F+{}".format(span),True)
        label(.5*h,origin+.65*height,"u")
        for t in [t for t in lines if t is not self.chosen]+[self.chosen]:
            focus = t is self.chosen
            x0,x1 = [pad+width*(v if len(rows)>1 else .5) for v in t[11:13]]
            pen("#ffcc75" if focus else "#78bfc5",2.8 if focus else 1.)
            line(x0,y0,x1,y1)
            self.hits.append((x0,x1,y0,y1,t[0]))
            y = origin+height*t[6]
            x = pad+width*t[8]/span
            end = pad+width*(t[8]+duration)/span
            line(x,y,max(x+1.,end),y)
            if focus:
                pen("#ffcc75",.9)
                line(end,y,pad+width,y)
                pen("#ffcc75",5)
                line(x,y,x+.2,y)
                line(x0,y0,x0+.2,y0)
                line(x1,y1,x1+.2,y1)
