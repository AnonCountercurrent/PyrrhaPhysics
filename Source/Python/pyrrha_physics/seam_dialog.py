"""Preview saved or pending seams without exposing a path to create trial knots."""
import math
from maya import cmds

from . import seam_review, seam_view, scene
from ._qt import QtCore, QtWidgets, shiboken
from .i18n import StatusText, tr
from .inspection import InspectionDialog, ReportTable
from .mesh_dialog import MeshDialog, WireView
from .probe_dialog import spin
from .review_process import ERRORS
from .widgets import ButtonRow, button, combo, description, fields, fit_caption, row

PAGE = 256
METHOD = {"long":"长侧", "short":"短侧", "split":"平分", "scatter":"分散"}


def _choices(equal):
    names = dict(METHOD, long="A", short="B") if equal else METHOD
    return [(tr("预览"), lambda c: c["method"], lambda name: tr(names[name])),
            ("A +", lambda c: c["addedA"], str), ("B +", lambda c: c["addedB"], str),
            (tr("新增点上限"), lambda c: c["budget"], str),
            (tr("同约束"), lambda c: c["same"], lambda ok: tr("是" if ok else "否"))]


def _section(layout):
    page = QtWidgets.QWidget()
    layout.addWidget(page)
    box = QtWidgets.QVBoxLayout(page)
    box.setContentsMargins(0,0,0,0)
    return page,box


class SeamDialog(InspectionDialog):
    changed = QtCore.Signal()

    def __init__(self, parent, flags):
        source = seam_review.Source(flags)
        super().__init__(parent)
        self.source = source
        b = source.binding
        self.report = self.original = self.task = None
        self.current_line = self.choice = None
        self.setWindowTitle("查看对应…" if b["saved"] else "预览配对…")
        self.header = description()
        self.body.addWidget(self.header)
        self.mode = combo()
        self.mode.addItem("逐线配对","pair")
        if len(b["a"]["ids"])>1:
            self.mode.addItem("锁边比较","locked")
        if b["saved"] and b["enabled"]:
            self.mode.addItem("实算开缝","gaps")
        self.body.addWidget(self.mode)
        self.trial,box = _section(self.body)
        self.flip = QtWidgets.QCheckBox("反转 B 侧")
        self.landmark = QtWidgets.QCheckBox("对齐标志点")
        box.addLayout(row(self.flip,self.landmark))
        self.mark_page,mark_box = _section(box)
        self.points = {}
        self.mark_rows = []
        for key,mesh in (("a",source.a),("b",source.b)):
            ids = b[key]["ids"]
            edit = self.points[key] = spin(0,mesh.info["vertices"]-1,ids[len(ids)//2])
            use = button("用所选顶点替换",lambda _=False,k=key:self.select_mark(k))
            controls = ButtonRow(edit, use)
            self.mark_rows.append((controls, use))
            mark_box.addLayout(fields(self, (key.upper(), controls)))
        self.frame_page,box = _section(self.body)
        start = source.a.info["start"]
        end = cmds.getAttr(scene.first("pyrSolver")+".endFrame")
        self.first = spin(-2147483648,2147483647,start)
        self.last = spin(-2147483648,2147483647,min(end,start+4095))
        box.addLayout(fields(self,("检查帧段",row(self.first,self.last))))
        self.lock_page,box = _section(self.body)
        # Two points per chain edge plus one at each end.
        self.budget = spin(1,1000000,2*(len(b["a"]["ids"])+len(b["b"]["ids"])-1))
        self.margin = spin(0.,1000.,0.,3)
        self.axis = combo(3)
        self.axis.addItems(["自动","YZ","XZ","XY"])
        box.addLayout(fields(self,("新增点上限",row(self.budget,self.axis)),("余量 mm",self.margin)))
        self.lock_table = ReportTable(4)
        box.addWidget(self.lock_table)
        self.lock_label = description()
        box.addWidget(self.lock_label)
        self.wire = WireView()
        box.addWidget(self.wire,1)
        self.patch = None
        self.inspect_mesh = button("局部加密预览…",self.open_mesh)
        box.addWidget(self.inspect_mesh)
        self.pair_page,box = _section(self.body)
        self.distances = description()
        box.addWidget(self.distances)
        self.diagram = seam_view.SeamView(b)
        box.addWidget(self.diagram,1)
        self.summary = description()
        box.addWidget(self.summary)
        self.table = ReportTable(6)
        box.addWidget(self.table,1)
        self.page = spin(1,1,1)
        self.pages = description()
        self.pager,series = _section(box)
        series.addLayout(row(self.page,self.pages))
        self.side = combo(3)
        self.side.addItems(["A","B"])
        self.detail = description()
        self.body.addWidget(self.detail)
        self.body.addLayout(fields(self,("临时定位",self.side)))
        self.run = button("预览",self.submit)
        self.stop_button = button("取消检查",self.stop)
        self.restore = button("原配对",self.reset_trial)
        self.locate = button("临时定位",self.locate_picked)
        self.prepare(self.run,self.stop_button,self.restore,self.locate)
        self.flip.setEnabled(len(b["a"]["ids"])>1)
        self.landmark.setEnabled(bool(b["a"]["arc"]) and min(len(b[k]["ids"]) for k in "ab")>=3)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.page.valueChanged.connect(self.show_page)
        self.table.picked.connect(self.select_line)
        self.diagram.picked.connect(self.goto_line)
        self.lock_table.picked.connect(self.select_choice)
        self.side.currentIndexChanged.connect(self.show_side)
        for w in (self.flip,self.landmark):
            w.toggled.connect(self.edited)
        for w in (self.first,self.last,self.margin,self.budget,*self.points.values()):
            w.valueChanged.connect(self.edited)
        self.axis.currentIndexChanged.connect(self.edited)
        self.finished.connect(self.abandon)
        self.watch.timeout.connect(self.check)
        self.watch.start()
        self.change_mode()

    def _arrange(self):
        super()._arrange()
        # Leave room for the side label and the scroll bar even on a hidden trial page.
        width = self.width() - 5*self.fontMetrics().height()
        for controls, use in self.mark_rows:
            fit_caption(use, width)
            controls.fit(width)

    def kind(self):
        return self.mode.currentData()

    def trial_open(self):
        return self.kind()=="pair" and (self.flipped() or self.landmark.isChecked())

    def flipped(self):
        return self.flip.isChecked() != self.source.binding["reverse"]

    def change_mode(self, *_):
        self._clear_flags()
        self.trial.setVisible(self.kind()=="pair")
        self.frame_page.setVisible(self.kind()=="gaps")
        self.lock_page.setVisible(self.kind()=="locked")
        self.pair_page.setVisible(self.kind()!="locked")
        self.restore.setVisible(self.kind()=="pair")
        self.edited()
        if self.kind()=="pair":
            self.submit()

    def _clear_flags(self):
        for w in (self.flip,self.landmark):
            was = w.blockSignals(True)
            w.setChecked(w is self.flip and self.source.binding["reverse"])
            w.blockSignals(was)

    def abandon(self, *_):
        if self.task is not None:
            job,self.task = self.task,None
            job.cancel()
        self.close_mesh()
        self.focus.restore()

    def edited(self, *_):
        self.abandon()
        self.source.version = None
        self.report = self.choice = self.current_line = None
        self.mark_page.setVisible(self.landmark.isChecked())
        self.stop_button.setEnabled(False)
        self.restore.setEnabled(self.trial_open())
        self.locate.setEnabled(False)
        self.inspect_mesh.setEnabled(False)
        self.wire.display(None)
        self.diagram.reset(None,None)
        self.pager.hide()
        for w in (self.distances,self.summary,self.detail,self.lock_label):
            w.clear()
        self.inform()
        self.translate_controls()
        self.changed.emit()

    def reset_trial(self):
        self._clear_flags()
        self.edited()
        if self.original:
            try:
                self.source.verify()
                self.present(self.original)
            except ERRORS as exc:
                self.stale(exc)
        else:
            self.submit()

    def check(self):
        if not self.source.current():
            self.stale()

    def stale(self, detail=""):
        self.original = None
        self.edited()
        self.watch.stop()
        self.run.setEnabled(False)
        self.restore.setEnabled(False)
        self.inform(StatusText("预览或场景已改变，请重新检查。"), detail)

    def stop(self):
        self.edited()
        self.inform(StatusText("已取消检查。"))

    def select_mark(self, key):
        try:
            self.points[key].setValue(self.source.point(key,None))
            self.inform()
        except ERRORS as exc:
            self.inform(StatusText("请在每侧各选一个内部原顶点。"),exc)

    def submit(self):
        self.edited()
        try:
            opts = dict(flip=self.flipped(),marks=[])
            frames = None
            if self.landmark.isChecked():
                for k in "ab":
                    try:
                        self.source.point(k,self.points[k].value())
                    except ERRORS as exc:
                        self.reset_trial()
                        self.inform(StatusText("标志点 {} #{} 无效。",k.upper(),self.points[k].value()),exc)
                        return
                opts["marks"] = [[self.points[k].value() for k in "ab"]]
            if self.kind()=="locked":
                opts["locked"] = dict(budget=self.budget.value(),axis=self.axis.currentIndex(),
                                      marginMm=self.margin.value())
            if self.kind()=="gaps":
                frames = self.first.value(),self.last.value()
            self.task = seam_review.Review(self.source,opts,frames)
            self.task.finished.connect(self.completed)
            self.destroyed.connect(self.task.cancel)
            self.stop_button.setEnabled(True)
            self.inform(StatusText("正在校验全部缓存帧…" if frames else "正在预览…"))
            self.task.start()
        except ERRORS as exc:
            self.failed(exc)

    def failed(self, error):
        if self.trial_open() and self.original:
            self.reset_trial()
        else:
            self.edited()
        if self.kind()=="gaps":
            key = "请核对缝线和已挂载版本。"
        elif self.kind()=="locked":
            key = "请检查选区、布厚和新增点预算。"
        else:
            key = "请核对两侧边链、方向和标志点。"
        self.inform(seam_view.issue(error) or StatusText(key),error)

    def completed(self, error, report):
        if self.sender() is not self.task:
            return
        self.task = None
        self.stop_button.setEnabled(False)
        if error:
            self.failed(error)
            return
        self.inform()
        if self.kind()=="pair" and not report["trial"]:
            self.original = report
        self.present(report)

    def present(self, report):
        self.report = report
        if self.kind()=="locked":
            self.choice = report["choices"][0]
        else:
            gaps = report.get("gaps")
            i = max(range(len(report["lines"])),key=gaps["maxMm"].__getitem__) if gaps else 0
            self.current_line = report["lines"][i]
            count = math.ceil(len(report["lines"])/PAGE)
            self.page.blockSignals(True)
            self.page.setMaximum(count)
            self.page.setValue(i//PAGE+1)
            self.page.blockSignals(False)
            self.pager.setVisible(count>1)
            self.pages.setText("/ {}    ·    Σ {}".format(count,len(report["lines"])))
        self.translate_controls()

    def show_page(self, *_):
        first = (self.page.value()-1)*PAGE
        self.goto_line(first)

    def goto_line(self, index):
        self.page.blockSignals(True)
        self.page.setValue(index//PAGE+1)
        self.page.blockSignals(False)
        self.current_line = self.report["lines"][index]
        self.draw_rows()
        self.focus.restore()

    def draw_rows(self):
        first = (self.page.value()-1)*PAGE
        self.table.update_rows(seam_view.columns(self.report.get("gaps")),
                               self.report["lines"][first:first+PAGE], self.current_line)
        self.select_line(self.current_line, restore=False)

    def select_line(self, line, restore=True):
        if restore:
            self.focus.restore()
        self.current_line = line
        self.locate.setEnabled(True)
        self.diagram.reset(self.report,line)
        text = "#{}    A  {}    ↔    B  {}    ·    u  {:.9g}".format(
            line[0]+1,seam_view.endpoint(line,"a"),seam_view.endpoint(line,"b"),line[6])
        b = self.source.binding
        if b["a"]["arc"]:
            text += "\n{}   A / B   {:.9g} / {:.9g}".format(
                tr("已存弧长" if b["saved"] else "创建弧长"), line[13], line[14])
        if self.report.get("gaps"):
            g = self.report["gaps"]
            text += "    ·    {:.4f} mm    F{}".format(g["maxMm"][line[0]],g["frame"][line[0]])
        self.detail.setText(text)

    def select_choice(self, choice):
        self.choice = choice
        self.show_side()

    def target(self):
        key = "a" if self.side.currentIndex()==0 else "b"
        return key,self.source.a if key=="a" else self.source.b

    def show_side(self, *_):
        self.close_mesh()
        self.focus.restore()
        if self.choice is not None:
            self.draw_choice()

    def draw_choice(self):
        c = self.choice
        key,mesh = self.target()
        item = c.get(key,c["a"])
        self.wire.display(item["view"])
        self.locate.setEnabled(bool(item["changed"]))
        self.inspect_mesh.setEnabled(True)
        self.lock_label.setText("{}  {}    ·    {}  {:.4f}    ·    {}  {}    ·    {}  {}".format(
            mesh.info["result"],item["view"]["axes"],tr("最小高 · mm"),item["minimumMm"],
            tr("过渡面"),item["transitions"],tr("冲突面"),item["conflictCount"]))
        msg = "{}   {}   ·   {}   {}    ·    {}  {} / {}".format(
            tr("锁定缝边"),item["locked"],tr("受影响原面"),len(mesh.faces(item["changed"])),
            tr("新增点"),c["addedA"]+c["addedB"],c["budget"])
        if c["addedA"]+c["addedB"] != c["budget"]:
            msg += "    ·    "+tr("预算不同")
        self.detail.setText(msg)

    def close_mesh(self):
        if self.patch and shiboken.isValid(self.patch):
            self.patch.close()
        self.patch = None

    def open_mesh(self):
        self.close_mesh()
        self.focus.restore()
        try:
            self.source.verify()
            key,mesh = self.target()
            sides = "ab" if self.source.a is self.source.b else key
            locked = []
            for k in sides:
                ids = self.source.binding[k]["ids"]
                locked.extend(zip(ids,ids[1:]))
            self.patch = MeshDialog(self,self.source.binding[key]["cloth"],locked,self.source)
            self.patch.margin.setValue(self.margin.value())
            self.patch.show()
        except ERRORS as exc:
            self.stale(exc)

    def locate_picked(self):
        try:
            key,mesh = self.target()
            self.focus.restore()
            if self.choice:
                self.source.verify()
                mesh.locate(self.choice.get(key,self.choice["a"])["changed"],self.focus)
            else:
                self.source.locate(self.current_line,key,self.focus)
        except ERRORS as exc:
            self.stale(exc)

    def translate_controls(self):
        b = self.source.binding
        r = self.report
        self.header.setText(seam_view.header(b,r,self.source.a.info["start"]))
        self.header.setToolTip(r["chainIssue"] if r else "")
        if not r:
            self.table.update_rows(seam_view.columns(None),[])
            self.lock_table.update_rows(_choices(False),[])
            return
        if self.choice is not None:
            equal = math.isclose(r["lengthA"],r["lengthB"],abs_tol=1.e-7)
            self.lock_table.update_rows(_choices(equal),r["choices"],self.choice)
            self.draw_choice()
            return
        self.summary.setText(seam_view.summary(b,r))
        intervals = seam_view.intervals(r)
        if intervals:
            intervals = "{}  F{:.12g}\n{}".format(tr("测量帧"), b["frame"], intervals)
        self.distances.setText(intervals)
        self.draw_rows()
