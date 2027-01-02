"""Choose original material faces without editing the simulated mesh."""
from maya import cmds
from maya.api import OpenMaya as om

from . import mesh_review, scene
from ._qt import QtCore, QtGui, QtWidgets
from .i18n import StatusText, tr
from .inspection import InspectionDialog, ReportTable
from .locate import node_name
from .probe_dialog import spin
from .review_process import ERRORS
from .widgets import button, combo, description, fields, row


METHOD = {"manual": "手选", "near": "沿面扩展", "boundary": "自由边", "band": "自由边及两圈",
          "original": "过窄原面"}
PICKS = {"faces": "记录选面", "core": "共同核心", "seeds": "种子点", "boundary": "自由边"}
COLORS = ("#15222d", "#53677a", "#c3cbd4", "#68dbce", "#ffbf63", "#c7a0ff", "#ff666d")


class WireView(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.image = None
        self.setMinimumHeight(self.fontMetrics().height()*10)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)

    def display(self, view):
        self.image = None
        if view:
            width, height = view["width"], view["height"]
            pixels = view["image"].encode("ascii")
            image = QtGui.QImage(pixels, width, height, width, QtGui.QImage.Format_Indexed8).copy()
            table = [QtGui.QColor(COLORS[0]).rgb()]*256
            for i, color in enumerate(COLORS):
                table[48+i] = QtGui.QColor(color).rgb()
            image.setColorTable(table)
            self.image = image.convertToFormat(QtGui.QImage.Format_RGB32)
        self.setVisible(bool(view))
        self.update()

    def paintEvent(self, event):
        if self.image is None:
            return
        p = QtGui.QPainter(self)
        try:
            p.fillRect(self.rect(), QtGui.QColor(COLORS[0]))
            p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            size = self.image.size().scaled(self.size(), QtCore.Qt.KeepAspectRatio)
            rect = QtCore.QRect(QtCore.QPoint(),size)
            rect.moveCenter(self.rect().center())
            p.drawImage(rect, self.image)
        finally:
            p.end()


def affected(cloth, info):
    items = scene.constraints(cloth) + scene.stitches(cloth)
    items += cmds.listConnections(cloth+".message", type="pyrWrap", s=False, d=True) or []
    items += cmds.ls(cmds.listHistory(info["source"]) or [], type="skinCluster") or []
    cache = scene.cache_for(cloth)
    if cmds.getAttr(cache+".manifestPath"):
        items.append(cache)
    if info.get("uvSeams"):
        items.append(tr("UV 缝"))
    return tr("改拓扑前请核对")+"   "+", ".join(sorted(set(items))) if items else ""


def columns():
    return [(tr("预览"), lambda a: a["method"], lambda x: tr(METHOD[x])),
            (tr("新增点"), lambda a: a["added"], str),
            (tr("三角形数"), lambda a: a["triangles"], str),
            (tr("过渡面"), lambda a: a["transitions"], str),
            (tr("最小高 · mm"), lambda a: a["minimumMm"], "{:.4f}".format),
            ("UV", lambda a: a["uvCount"] or None, str)]


class MeshDialog(InspectionDialog):
    def __init__(self, parent, cloth, locked=(), guard=None):
        source = mesh_review.Source(cloth, guard)
        super().__init__(parent)
        self.source = source
        self.locked = list(locked)
        self.setWindowTitle("局部加密预览…")
        self.report = self.candidate = self.task = None
        self.header = description()
        self.body.addWidget(self.header)
        self.captures = {key: [] for key in PICKS}
        self.buttons = {}
        grid = QtWidgets.QGridLayout()
        for i, (key, label) in enumerate(PICKS.items()):
            self.buttons[key] = button(label, lambda _=False, k=key: self.take(k))
            grid.addWidget(self.buttons[key], i//2, i%2)
        self.body.addLayout(grid)
        self.grab_box = combo()
        self.use_grab = button("提取抓取点", self.take_grab)
        self.all = QtWidgets.QCheckBox("整件")
        self.clear = button("清除", self.clear_picks)
        self.body.addLayout(fields(self, ("抓取", row(self.grab_box, self.use_grab))))
        self.picks = description()
        self.body.addWidget(self.picks)
        self.margin = spin(0., 1000., 0., 3)
        self.budget = spin(0, 3000000, 0)
        self.budget.setToolTip("零表示沿用选面预算。")
        self.axis = combo(3)
        self.axis.addItems(["自动","YZ","XZ","XY"])
        self.fit = QtWidgets.QCheckBox("缩放到选区")
        self.fit.setChecked(True)
        self.body.addLayout(fields(self, ("余量 mm", row(self.margin, self.all, self.clear)),
                                   ("新增点上限", row(self.budget, self.axis, self.fit))))
        self.table = ReportTable(4)
        self.body.addWidget(self.table)
        self.notes = description()
        self.body.addWidget(self.notes)
        self.view = WireView()
        self.body.addWidget(self.view, 1)
        self.legend = QtWidgets.QLabel()
        self.legend.setWordWrap(True)
        self.body.addWidget(self.legend)
        self.which = combo()
        self.which.addItem("受影响原面","changed")
        self.which.addItem("原面","selected")
        self.which.addItem("过窄原面","narrow")
        self.which.addItem("冲突面","conflicts")
        self.which.addItem("最小高 · mm","worst")
        self.body.addWidget(self.which)
        self.run = button("预览", self.submit)
        self.cancel = button("取消检查", self.stop)
        self.locate = button("临时定位", self.show_faces)
        self.pick = button("选出原面", self.select_faces)
        self.prepare(self.run, self.cancel, self.locate, self.pick)
        for node in scene.constraints(cloth):
            if cmds.getAttr(node+".constraintType",asString=True) == "Grab":
                self.grab_box.addItem(node, node)
        self.use_grab.setEnabled(self.grab_box.count()>0)
        self.table.picked.connect(self.show_candidate)
        self.which.currentIndexChanged.connect(self._action_state)
        self.all.toggled.connect(self.reset)
        self.fit.toggled.connect(self.reset)
        self.axis.currentIndexChanged.connect(self.reset)
        for field in (self.budget,self.margin):
            field.valueChanged.connect(self.reset)
        self.finished.connect(self._abandon)
        self.watch.timeout.connect(self._check)
        self.watch.start()
        self.reset()
        self.translate_controls()

    def _abandon(self, *_):
        if self.task is not None:
            job, self.task = self.task, None
            job.cancel()
        self.focus.restore()

    def reset(self, *_):
        self._abandon()
        self.report = self.candidate = None
        self.table.update_rows(columns(), [])
        self.view.display(None)
        self.notes.clear()
        self.legend.clear()
        self.cancel.setEnabled(False)
        self.inform()
        self._action_state()
        self._counts()

    def _check(self):
        if not self.source.current():
            self.reset()
            self.run.setEnabled(False)
            self.watch.stop()
            self.inform(StatusText("预览或场景已改变，请重新检查。"))

    def stop(self):
        self.reset()
        self.inform(StatusText("已取消检查。"))

    def _counts(self):
        items = ["{}  {}".format(tr(PICKS[key]), len(values)) for key, values in self.captures.items()]
        if self.locked:
            items.append("{}  {}".format(tr("锁定缝边"), len(self.locked)))
        self.picks.setText("    ·    ".join(items))

    def take(self, key):
        self.reset()
        kind = {"seeds": om.MFn.kMeshVertComponent, "boundary": om.MFn.kMeshEdgeComponent}
        try:
            self.captures[key] = self.source.read(kind.get(key,om.MFn.kMeshPolygonComponent))
            if key == "seeds":
                self.source.grab = None
            self.all.setChecked(False)
            self._counts()
        except ERRORS as exc:
            self.inform(StatusText("请只选本件的原面、顶点或自由边。"), exc)

    def take_grab(self):
        self.reset()
        try:
            self.captures["seeds"] = self.source.grab_seeds(self.grab_box.currentData())
            self.all.setChecked(False)
            self._counts()
        except ERRORS as exc:
            self.inform(StatusText("请选择有权重的抓取点。"), exc)

    def clear_picks(self):
        self.source.grab = None
        self.captures = {key: [] for key in PICKS}
        self.all.setChecked(False)
        self.reset()

    def submit(self):
        self.reset()
        try:
            if not self.all.isChecked() and not any(self.captures[k] for k in ("faces","core","seeds")):
                self.inform(StatusText("请只选本件的原面、顶点或自由边。"))
                return
            options = dict(self.captures, all=self.all.isChecked(), marginMm=self.margin.value(),
                           budget=self.budget.value(), fit=self.fit.isChecked(),
                           axis=self.axis.currentIndex(), locked=self.locked)
            self.task = mesh_review.Review(self.source, options)
            self.task.finished.connect(self.completed)
            self.destroyed.connect(self.task.cancel)
            self.cancel.setEnabled(True)
            self.inform(StatusText("正在预览…"))
            self.task.start()
        except ERRORS as exc:
            self.reset()
            self.inform(StatusText("预览或场景已改变，请重新检查。"), exc)

    def completed(self, error, report):
        if self.sender() is not self.task:
            return
        self.task = None
        self.cancel.setEnabled(False)
        if error:
            self.reset()
            self.inform(StatusText("请检查选区、布厚和新增点预算。"), error)
            return
        self.inform()
        self.report = report
        self.show_candidate(report["candidates"][0])
        self.translate_controls()

    def show_candidate(self, candidate):
        self.focus.restore()
        self.candidate = candidate
        self.view.display(candidate["view"])
        self.which.setCurrentIndex(2 if candidate["narrow"] else 0)
        self._action_state()
        self._describe()

    def _describe(self):
        r = self.candidate
        v = r["view"]
        mismatch = (not r["coreKept"] or any(a["added"]!=a["budget"] or not a["coreKept"]
                                            for a in self.report["candidates"]))
        lines = []
        if r["narrow"]:
            lines.append("{}   {}     ·     {}   {:.5g}    ·    {}   #{:d}".format(
                tr("过窄原面"),len(r["narrow"]),tr("最小高 · mm"),r["minimumMm"],
                tr("原面"),self.source.faces([r["worst"]])[0]))
        else:
            lines.append("{}   {} / {}   {}     ·     {}   {}     ·     {}   {}     ·     {}   {}".format(
                tr("新增点"),r["added"],r["budget"],tr("预算不同") if mismatch else "",
                tr("初筛排除"),r["excluded"],tr("撤回拆边"),r["withdrawn"],tr("锁定缝边"),r["locked"]))
        if self.report["selfContact"]:
            lines.append("{}   {}     ·     {}   {}     ·     {}   {}".format(
                tr("冲突面"),r["conflictCount"],tr("临界"),r["borderline"],tr("无邻面"),r["uncovered"]))
        else:
            lines.append(tr("未检查自交"))
        if not r["uvCount"]:
            lines.append("UV   ·   "+tr("未检查"))
        self.notes.setText("\n".join(lines))
        legend = [(3,"新增点"),(4,"过渡面"),(5,"锁定缝边"),(6,"冲突面")]
        self.legend.setText("   {}   &nbsp; ".format(v["axes"])+" &nbsp; ".join(
            '<span style="color:{}">■</span> {}'.format(COLORS[i],tr(label)) for i,label in legend))

    def translate_controls(self):
        self.budget.setSpecialValueText(tr("自动"))
        info = self.source.info
        cloth = node_name(self.source.cloth)
        lines = ["{}    F{}   ·   {}  {}    ·    {}  {:g}".format(
            cloth,info["start"],tr("顶点数"),info["vertices"],tr("布厚 · mm"),info["thicknessMm"])]
        if cloth:
            detail = affected(cloth, info)
            if detail:
                lines.append(detail)
        self.header.setText("\n".join(lines))
        self._counts()
        self.table.update_rows(columns(), self.report["candidates"] if self.report else (), self.candidate)
        if self.candidate:
            self.view.display(self.candidate["view"])
            self._describe()

    def _target(self):
        r = self.candidate
        if not r:
            return []
        key = self.which.currentData()
        return [r["worst"]] if key == "worst" else r[key]

    def _action_state(self, *_):
        self.focus.restore()
        enable = bool(self._target())
        self.locate.setEnabled(enable)
        self.pick.setEnabled(enable)

    def _faces(self, temporary):
        try:
            self.focus.restore()
            self.source.locate(self._target(), self.focus if temporary else None)
        except ERRORS as exc:
            self.reset()
            self.inform(StatusText("预览或场景已改变，请重新检查。"), exc)

    def show_faces(self):
        self._faces(True)

    def select_faces(self):
        self._faces(False)
