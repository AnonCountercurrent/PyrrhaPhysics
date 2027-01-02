"""Explicit local inner/outer inspection, independent of submission and solver state."""
import math

from maya import cmds
from . import layer_order_view as view
from ._qt import QtCore, QtWidgets
from .i18n import StatusText, tr, left_to_right
from .inspection import InspectionDialog, ReportTable
from .layer_order import Query
from .probe_dialog import axis, spin
from .review_process import ERRORS
from .widgets import button, combo, description, fields, row


def vector(value):
    edits = []
    for name,x in zip("XYZ",value):
        w = spin(-1.e9,1.e9,x,6)
        w.setPrefix(name+" ")
        w.setMinimumWidth(0)
        w.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Fixed)
        edits.append(w)
    return edits


def read(items):
    return [w.value() for w in items]


def assign(items, values):
    for w,v in zip(items,values):
        block = w.blockSignals(True)
        w.setValue(v)
        w.blockSignals(block)


class OrderDialog(InspectionDialog):
    def __init__(self, owner, names):
        query = Query(owner,names)
        super().__init__(owner)
        self.source = query
        self.report = self.selected = self.origin = None
        self.expired = False
        self.setWindowTitle("局部层序…")
        self.header = description()
        self.body.addWidget(self.header)
        self.inner = combo()
        self.inner.addItem("请选择衣件")
        self.pick = button("取所选面",self.take)
        self.triangles = combo(2)
        self.body.addLayout(fields(self,("内层衣件",self.inner)))
        self.body.addLayout(row(self.pick,self.triangles))
        self.sampling = description()
        self.body.addWidget(self.sampling)
        self.center = vector([0,0,0])
        self.direction = axis(4)
        self.direction.addItem("自定向量")
        self.reverse = button("反向",self.invert)
        self.normal = vector([0,0,1])
        self.reference = combo(3)
        self.reference.addItem("自动")
        for i,k in enumerate("XYZ"):
            self.reference.addItem(k,[int(j==i) for j in range(3)])
        self.length = spin(.000001,1.e9,16.,6)
        self.offset = spin(.000001,1.e9,1.25,6)
        self.coords = row(*self.center)
        self.vector = row(*self.normal)
        self.params = fields(self,("世界坐标 mm",self.coords),("朝外方向",row(self.direction,self.reverse)),
                             ("法向量",self.vector),("平面参考轴",self.reference),
                             ("线段总长 mm",self.length),("邻线偏移 mm",self.offset))
        self.body.addLayout(self.params)
        self.overview = description()
        self.body.addWidget(self.overview)
        self.plot = view.CrossSection()
        self.body.addWidget(self.plot,1)
        self.lines = ReportTable(5)
        self.body.addWidget(self.lines)
        self.info = description()
        self.body.addWidget(self.info)
        self.hits = ReportTable(2)
        self.body.addWidget(self.hits)
        self.hint = description()
        self.body.addWidget(self.hint)
        self.run = button("开始检查",self.submit)
        self.cancel = button("取消检查",self.stop)
        self.locate = button("临时定位",self.focus_faces)
        self.prepare(self.run,self.cancel,self.locate)
        for m in query.members:
            self.inner.addItem(m["cloth"],m["clothId"])
        self.inner.currentIndexChanged.connect(self.change_inner)
        self.triangles.currentIndexChanged.connect(self.choose_face)
        self.direction.currentIndexChanged.connect(self.orient)
        self.reference.currentIndexChanged.connect(self.reset)
        for w in self.center:
            w.valueChanged.connect(self.custom_center)
        for w in (*self.normal,self.length,self.offset):
            w.valueChanged.connect(self.reset)
        self.lines.picked.connect(self.choose_line)
        self.plot.picked.connect(self.goto)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(12)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.abandon)
        self.destroyed.connect(self.source.cancel)
        self.watch.timeout.connect(self.check)
        self.watch.start()
        self.orient()
        self.change_inner()
        self._arrange()

    def _arrange(self):
        super()._arrange()
        layout = QtWidgets.QFormLayout
        width = self.width()-3*self.fontMetrics().height()
        compact = width < 33*self.fontMetrics().height()
        self.params.setRowWrapPolicy(layout.WrapAllRows if compact else layout.WrapLongRows)
        self.reverse.setMinimumWidth(self.reverse.minimumSizeHint().width())
        stacked = width < 3*(self.fontMetrics().horizontalAdvance("X -1234.000000")+30)
        choices = QtWidgets.QBoxLayout.Direction
        for group in (self.coords,self.vector):
            group.setDirection(choices.TopToBottom if stacked else choices.LeftToRight)

    def members(self):
        if not self.inner.currentData():
            raise ValueError(tr("请选择衣件"))
        pair = self.source.members
        return pair if self.inner.currentData()==pair[0]["clothId"] else pair[::-1]

    def abandon(self, *_):
        self.timer.stop()
        self.source.cancel()
        self.focus.restore()

    def reset(self, *_):
        self.abandon()
        self.report = self.selected = None
        self.cancel.setEnabled(False)
        self.locate.setEnabled(False)
        self.lines.hide()
        self.hits.hide()
        self.info.clear()
        self.overview.clear()
        self.hint.clear()
        self.inform()
        self.translate_controls()

    def change_inner(self, *_):
        self.forget_face()
        usable = not self.expired and bool(self.inner.currentData())
        self.run.setEnabled(usable)
        self.pick.setEnabled(usable)
        self.reset()

    def orient(self, *_):
        values = self.direction.currentData()
        if values:
            assign(self.normal,values)
        for w in self.normal:
            w.setEnabled(not values)
        self.reset()

    def invert(self):
        if self.direction.currentData():
            self.direction.setCurrentIndex(self.direction.currentIndex()^1)
        else:
            assign(self.normal,[-x for x in read(self.normal)])
            self.reset()

    def forget_face(self):
        self.origin = None
        self.triangles.blockSignals(True)
        self.triangles.clear()
        self.triangles.blockSignals(False)
        self.triangles.hide()

    def custom_center(self, *_):
        self.forget_face()
        self.reset()

    def take(self):
        self.reset()
        try:
            polygon,items = self.source.faces(self.members()[0])
            self.forget_face()
            self.triangles.blockSignals(True)
            for m in items:
                self.triangles.addItem("#{}    ({})".format(m["face"],", ".join(map(str,m["vertices"]))),
                                       dict(m,polygon=polygon))
            self.triangles.blockSignals(False)
            self.triangles.setVisible(len(items)>1)
            self.choose_face()
        except ERRORS as exc:
            self.inform(StatusText("请在内层衣件上选一个面。"),exc)

    def choose_face(self, *_):
        self.origin = self.triangles.currentData()
        if self.origin:
            assign(self.center,self.origin["centerMm"])
        self.reset()

    def region(self):
        v = read(self.normal)
        axis = self.reference.currentData()
        if not any(v) or (axis and not any(x and not a for x,a in zip(v,axis))):
            raise ValueError(tr("请检查朝外方向和参考轴。"))
        center = self.origin["centerMm"] if self.origin else read(self.center)
        options = dict(centerMm=center,normal=v,offsetMm=self.offset.value(),halfLengthMm=.5*self.length.value())
        if axis:
            options["axis"] = axis
        return options

    def submit(self):
        self.reset()
        try:
            self.source.start(self.members()[0],self.region())
            self.cancel.setEnabled(True)
            self.inform(StatusText("正在预览…"))
            self.timer.start()
        except ERRORS as exc:
            self.failed(exc)

    def poll(self):
        if self.source.token is None:
            return
        try:
            value = self.source.poll()
            if value is None:
                return
            self.timer.stop()
            self.cancel.setEnabled(False)
            self.inform()
            self.report = value
            self.selected = (0,value["lines"][0])
            self.translate_controls()
        except ERRORS as exc:
            self.failed(exc)

    def stop(self):
        self.reset()
        self.inform(StatusText("已取消检查。"))

    def failed(self, error):
        self.reset()
        try:
            self.source.verify()
            self.inform(StatusText("请检查朝外方向和参考轴。"),error)
        except ERRORS:
            self.stale(error)

    def stale(self, detail=""):
        self.expired = True
        self.reset()
        self.watch.stop()
        self.run.setEnabled(False)
        self.pick.setEnabled(False)
        self.inform(StatusText("输入已更改，请重新检查两件。"),detail)

    def check(self):
        if not self.source.current():
            self.stale()
        elif self.report:
            self.time_hint()

    def time_hint(self):
        start = self.source.members[0]["start"]
        frame = cmds.currentTime(q=True)
        self.hint.setText("" if math.isclose(frame,start,abs_tol=1.e-7) else
                          tr("起始帧 {}，当前帧 {:g} 只标同一材料面。").format(start,frame))

    def goto(self, index):
        self.select((index,self.report["lines"][index]))

    def select(self, item):
        self.lines.update_rows(view.line_columns(),enumerate(self.report["lines"]),item)
        self.choose_line(item)

    def choose_line(self, item, restore=True):
        if restore:
            self.focus.restore()
            self.inform()
        self.selected = item
        index,r = item
        self.plot.show_data(self.length.value(),self.offset.value(),self.report,index)
        self.locate.setEnabled(r["state"] in ("ordered","reversed"))
        hits,parts = [],[]
        for key,m in zip(("inner","outer"),self.members()):
            side = r[key]
            parts.append("{}   {} ({})".format(m["cloth"],view.label(side["state"]),len(side["hits"])))
            hits.extend(dict(h,cloth=m["cloth"]) for h in side["hits"])
        if "precisionMm" in r:
            parts.append(left_to_right("±{:.6g} mm".format(r["precisionMm"])))
        self.info.setText("    ·    ".join(parts))
        self.hits.update_rows(view.hit_columns(),hits)
        self.hits.setVisible(bool(hits))
        self.time_hint()

    def focus_faces(self):
        self.focus.restore()
        try:
            self.source.locate(self.members(),self.selected[1],self.focus)
        except ERRORS as exc:
            try:
                self.source.verify()
                self.locate.setEnabled(False)
                self.inform(StatusText("显示网格的面序与采集不一致。"),exc)
            except ERRORS:
                self.stale(exc)

    def translate_controls(self):
        self.header.setText(view.global_readings(self.source.report))
        parts = []
        if self.inner.currentData():
            a,b = self.members()
            parts.append("{}  {}   →   {}  {}".format(tr("内层"),a["cloth"],tr("外层"),b["cloth"]))
        if self.origin:
            parts.append("{}  #{}   ·   △{}   {}".format(
                tr("原面"),self.origin["polygon"],self.origin["face"],self.origin["vertices"]))
        self.sampling.setText("    ·    ".join(parts))
        if self.report is None:
            self.plot.show_data(self.length.value(),self.offset.value())
            return
        r = self.report
        basis = left_to_right("n ({})     u ({})     v ({})".format(
            view.vec(r["normal"]),view.vec(r["u"]),view.vec(r["v"])))
        self.overview.setText(view.verdict(r)+"\n"+basis)
        self.lines.show()
        self.lines.update_rows(view.line_columns(),enumerate(r["lines"]),self.selected)
        self.lines.setMinimumHeight(self.lines.horizontalHeader().sizeHint().height() +
                                    self.lines.verticalHeader().length() + 2*self.lines.frameWidth() +
                                    self.lines.horizontalScrollBar().sizeHint().height())
        self.choose_line(self.selected,restore=False)
