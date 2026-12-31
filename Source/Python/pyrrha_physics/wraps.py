"""Bind independent target meshes and inspect their current contact state."""
from maya import cmds, mel
from PySide2 import QtCore, QtWidgets

from . import paint, scene, wrap_remove, wrap_scene as graph
from .appearance import role
from .environment import identity, write
from .locate import handle, node_name
from .widgets import ButtonRow, button, combo, description, fields, row
from .i18n import tr

STATES = {
    "clear": "间隔通过",
    "adjusted": "已修正并复核",
    "unchecked": "未检查接触",
    "intersection": "相交或接触",
    "tooClose": "间隔不足",
    "limit": "超出位移上限",
    "locked": "受零权重限制",
    "deformation": "面形变过大",
    "stalled": "未找到可行修正",
    "invalid": "检查输入失效",
}
DIRECTIONS = (("两面","either"),("同向","aligned"),("反向","opposed"))


def number(initial, minimum=0, maximum=1e6):
    widget = QtWidgets.QDoubleSpinBox()
    widget.setDecimals(3)
    widget.setRange(minimum,maximum)
    widget.setValue(initial)
    widget.setSingleStep(0.1)
    widget.setKeyboardTracking(False)
    widget.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Fixed)
    widget.setMinimumWidth(70)
    return widget


def compact(text,slot):
    control = button(text,slot)
    control.setSizePolicy(QtWidgets.QSizePolicy.Minimum,QtWidgets.QSizePolicy.Fixed)
    return control


def label(node):
    return node.rsplit("|",1)[-1] if node else tr("缺失")


def emphasis(widget):
    font = widget.font()
    font.setBold(True)
    widget.setFont(font)


def section():
    panel = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(panel)
    layout.setContentsMargins(0,0,0,0)
    return panel,layout


class Wraps(QtWidgets.QWidget):
    def __init__(self,controller,update):
        super().__init__()
        self.controller = controller
        self.update_scene = update
        self.owner = self.ref = self.problem = None
        self.node = self.cloth = None
        self.request = self.selection = self.linked = None
        self.form_mode = None
        self.edit_key = None
        self.issues = []
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        self.header = role(description(), "section")
        box.addWidget(self.header)
        self.scan_dialog = None
        self.scan = button("逐帧检查显示面…", self.open_scan)
        box.addWidget(self.scan)
        self.hold_dialog = None
        self.hold = button("停姿修型…", self.open_hold)
        box.addWidget(self.hold)
        self.audit_dialog = None
        self.audit = button("显示资产核对…", self.open_audit)
        box.addWidget(self.audit)
        self.items = combo()
        self.items.activated[int].connect(self.changed)
        self.add = compact("新建",lambda: self.begin("new"))
        self.items.setSizePolicy(QtWidgets.QSizePolicy.Expanding,QtWidgets.QSizePolicy.Fixed)
        box.addLayout(row(self.items,self.add))
        self.message = description()
        self.message.hide()
        box.addWidget(self.message)
        self.form,form = section()
        self.binding_form(form)
        self.panel,panel = section()
        controls,settings = section()
        panel.addWidget(controls)
        self.playback(settings)
        self.value = number(1,0,1)
        self.selected = compact("设选点",lambda:self.fill(False))
        self.all_points = compact("填全部",lambda:self.fill(True))
        settings.addLayout(row(QtWidgets.QLabel("权重"), self.value))
        settings.addLayout(ButtonRow(self.selected, self.all_points))
        settings.addWidget(description("0 保留目标动画，1 跟随驱动。混合总量作用于整张图。"))
        actions,buttons = section()
        self.palette = paint.Palette(self.notify,lambda e:self.notify(str(e)),[controls,actions],
                                     display=True,validate=self.available)
        panel.addWidget(self.palette)
        self.inspection(panel,actions,buttons)
        self.removal = wrap_remove.ConfirmRemoval(self.unbind,self.cancel)
        box.addWidget(self.removal)
        box.addWidget(self.form)
        box.addWidget(self.panel)
        box.addStretch(1)
        self.form.hide()
        self.panel.hide()

    def open_audit(self):
        from .fidelity_dialog import FidelityDialog
        if self.audit_dialog:
            self.audit_dialog.raise_()
            self.audit_dialog.activateWindow()
            return
        self.audit_dialog = FidelityDialog(self, self.node)
        self.audit_dialog.destroyed.connect(self.audit_closed)
        self.audit_dialog.show()

    def audit_closed(self):
        self.audit_dialog = None

    def open_hold(self):
        from .hold_dialog import HoldDialog
        if self.hold_dialog:
            self.hold_dialog.raise_()
            self.hold_dialog.activateWindow()
            return
        source = graph.display(self.node) if self.node else graph.selected_mesh()
        if not source and self.cloth:
            source = graph.display(scene.cache_for(self.cloth))
        self.hold_dialog = HoldDialog(self, source)
        self.hold_dialog.destroyed.connect(self.hold_closed)
        self.hold_dialog.show()

    def hold_closed(self):
        self.hold_dialog = None

    def open_scan(self):
        from .display_dialog import DisplayDialog
        if self.scan_dialog:
            self.scan_dialog.raise_()
            self.scan_dialog.activateWindow()
            return
        final = graph.display(self.node) if self.node else graph.selected_mesh()
        self.scan_dialog = DisplayDialog(self, self.node, final)
        self.scan_dialog.destroyed.connect(self.scan_closed)
        self.scan_dialog.show()

    def scan_closed(self):
        self.scan_dialog = None

    def binding_form(self,box):
        self.candidate = description()
        box.addWidget(self.candidate)
        self.distance = number(30,0.001)
        self.ambiguity = number(0.5)
        self.direction = combo()
        for name,value in DIRECTIONS:
            self.direction.addItem(name,value)
        box.addLayout(fields(self, ("最大距离 · mm", self.distance),
                             ("歧义间隔 · mm", self.ambiguity), ("表面朝向", self.direction)))
        self.ambiguity.setToolTip("两个不共点的候选面距离相近时，停止自动匹配。")
        self.probe = button("检查对应",lambda:self.bind(True))
        self.commit = role(button("创建回绑",lambda:self.bind(False)), "primary")
        self.pick = button("选问题顶点",self.pick_issues)
        self.back = button("返回结果",self.cancel)
        box.addLayout(ButtonRow(self.probe,self.commit))
        box.addWidget(self.pick)
        box.addWidget(self.back)
        self.pick.hide()
        box.addWidget(description("起始帧的两件衣服应对齐。结果沿用目标的点序、UV 和动画。"))
        for control in (self.distance,self.ambiguity):
            control.valueChanged.connect(self.clear_issues)
        self.direction.activated[int].connect(self.clear_issues)

    def playback(self,box):
        self.enabled = QtWidgets.QCheckBox("启用回绑")
        self.enabled.clicked.connect(lambda:self.edit("enabled",self.enabled.isChecked()))
        self.amount = number(1,0,1)
        self.amount_dirty = False
        self.amount.valueChanged.connect(lambda _:setattr(self,"amount_dirty",True))
        self.amount.editingFinished.connect(lambda:self.edit("envelope",self.amount.value()))
        box.addWidget(self.enabled)
        box.addLayout(row(QtWidgets.QLabel("混合"), self.amount))
        self.original = compact("原目标",lambda:self.locate("inMesh"))
        self.result = compact("选结果",lambda:self.locate("resultShape"))
        self.ae = compact("属性",lambda:self.locate("node"))
        box.addLayout(ButtonRow(self.original,self.result,self.ae))
        self.details = description()
        box.addWidget(self.details)
        self.export_result = QtWidgets.QPushButton("输出此回绑…")
        box.addWidget(self.export_result)
        self.rebind = button("重新绑定…",lambda:self.begin("rebind"))
        self.detach = button("解除回绑…",self.preview_removal)
        box.addLayout(ButtonRow(self.rebind,self.detach))
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        box.addWidget(line)

    def fill(self,all_points):
        try:
            self.available()
            which = {"allVertices": True} if all_points else {"selectedVertices": True}
            count = cmds.pyrSetWeights(node=self.node,value=self.value.value(),**which)
            self.notify(tr("已设置 {} 个回绑顶点。").format(count))
            self.update_report()
        except RuntimeError as exc:
            self.notify(tr("请核对回绑目标和所选顶点。")+str(exc))

    def inspection(self,box,actions,buttons):
        self.state = description()
        emphasis(self.state)
        self.notes = description()
        self.obstacles = combo()
        self.obstacles.activated[int].connect(self.update_report)
        self.gap_label = description()
        self.target_face = button("衣服面",lambda:self.locate_face(False))
        self.body_face = button("碰撞面",lambda:self.locate_face(True))
        box.addWidget(self.state)
        box.addWidget(self.notes)
        box.addWidget(actions)
        box = buttons
        box.addWidget(self.obstacles)
        box.addWidget(self.gap_label)
        box.addLayout(ButtonRow(self.target_face,self.body_face))
        self.mode = combo()
        self.mode.addItem("已登记的网格","known")
        self.mode.addItem("已启用碰撞体","active")
        self.mode.addItem("当前所选网格","selection")
        self.mode.setToolTip("检查与修正会按此来源重新登记网格。改变全局碰撞开关不会替换已登记的网格。")
        self.gap = number(1,0.001)
        self.limit = number(5,0.001)
        box.addLayout(fields(self, ("验收面", self.mode), ("要求间隔 · mm", self.gap),
                             ("修正上限 · mm", self.limit)))
        self.inspect = button("仅检查",lambda:self.configure("inspect"))
        self.correct = button("限幅修正",lambda:self.configure("correct"))
        self.off = button("关闭检查与修正",lambda:self.configure("off"))
        self.correct.setToolTip("仅调整回绑结果。确认身体表面法线朝外、衣片位于外侧。")
        box.addLayout(ButtonRow(self.inspect,self.correct))
        box.addWidget(self.off)
        box.addWidget(description("修正要求碰撞面朝外。只检查当前时刻和登记表面，未检查自穿插。"))

    def notify(self,text=""):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def available(self,need_node=True):
        if self.controller.phase=="capture":
            raise RuntimeError(tr("请在采集结束后操作。"))
        if not self.cloth or node_name(self.owner)!=self.cloth or scene.current()!=self.cloth:
            raise RuntimeError(tr("衣件已变更，请重新选择。"))
        if need_node and (not self.node or node_name(self.ref)!=self.node or
                          self.node not in graph.bindings(self.cloth)):
            raise RuntimeError(tr("回绑对象已变更，请重新选择。"))

    def choose(self,node):
        self.request = identity(node)
        self.form_mode = None
        self.notify()
        self.refresh(scene.current())

    def changed(self,index):
        self.request = self.items.itemData(index)
        self.form_mode = None
        self.notify()
        self.refresh(scene.current())

    def clear_issues(self,*_):
        self.issues = []
        self.problem = None
        self.pick.hide()
        self.notify()

    def preview_removal(self):
        try:
            self.available()
            paint.stop()
            self.removal.review(self.node)
            self.form_mode = "remove"
            self.clear_issues()
            self.refresh(self.cloth)
        except RuntimeError as exc:
            self.notify(wrap_remove.guidance(exc))

    def unbind(self):
        try:
            self.available()
            if self.form_mode!="remove" or paint.current():
                raise RuntimeError(tr("请先结束绘制并重新核对。"))
            original = self.removal.apply(self.node)
            self.form_mode = None
            self.update_scene(force=True)
            self.notify(tr("已恢复 {}。可用 Maya 撤销。").format(label(original)))
        except RuntimeError as exc:
            self.form_mode = None
            self.update_scene(force=True)
            self.notify(wrap_remove.guidance(exc))

    def begin(self,mode):
        try:
            self.available(mode=="rebind")
            paint.stop()
            self.form_mode = mode
            self.clear_issues()
            if mode=="rebind":
                self.distance.setValue(cmds.getAttr(self.node+".maxDistanceMm"))
                self.ambiguity.setValue(cmds.getAttr(self.node+".ambiguityMm"))
                self.direction.setCurrentIndex(self.direction.findData(cmds.getAttr(self.node+".bindDirection")))
            else:
                self.distance.setValue(30)
                self.ambiguity.setValue(0.5)
                self.direction.setCurrentIndex(0)
            self.refresh(self.cloth)
        except RuntimeError as exc:
            self.notify(str(exc))

    def cancel(self):
        self.form_mode = None
        self.clear_issues()
        self.refresh(self.cloth)

    def bind(self,check_only=False):
        try:
            repeat = self.form_mode=="rebind"
            self.available(repeat)
            mesh = graph.source(self.node,"inMesh") if repeat else graph.selected_mesh()
            if not mesh:
                raise RuntimeError(tr("请选择一个独立的目标网格，不要选组件。"))
            self.clear_issues()
            args = dict(cloth=self.cloth,maxDistanceMm=self.distance.value(),
                        ambiguityMm=self.ambiguity.value(),side=self.direction.currentData())
            if repeat:
                args["rebind"] = self.node
            if check_only:
                issues = cmds.pyrBindWrap(checkOnly=True,**args) or []
                if issues:
                    self.problem = handle(mesh)
                    self.issues = [int(x.split()[0]) for x in issues]
                    self.pick.show()
                    self.notify(graph.issue_summary(issues))
                else:
                    self.notify(tr("对应检查通过，可以绑定。"))
                return
            node = cmds.pyrBindWrap(**args)
            self.choose(node)
            self.update_scene(force=True)
        except RuntimeError as exc:
            self.notify(tr("无法绑定 · ")+str(exc))

    def pick_issues(self):
        try:
            self.available(self.form_mode=="rebind")
            mesh = node_name(self.problem)
            if self.form_mode!="rebind" and graph.selected_mesh()!=mesh:
                raise RuntimeError(tr("选择已改变，请重新检查。"))
            if self.form_mode=="rebind":
                mesh = graph.display(self.node)
                if not mesh or node_name(self.problem)!=graph.source(self.node,"inMesh"):
                    raise RuntimeError(tr("原始目标连接已变更，请重新检查。"))
            graph.problem_mesh(handle(mesh) if mesh else None,self.issues)
        except RuntimeError as exc:
            self.notify(str(exc))

    def edit(self,attr,value):
        try:
            self.available()
            if attr=="envelope" and not self.amount_dirty:
                return
            self.amount_dirty = False
            write(self.node,identity(node_name(self.ref)),attr,value)
            self.notify()
        except RuntimeError as exc:
            self.notify(str(exc))
        self.refresh(scene.current())

    def locate(self,role):
        try:
            self.available()
            node = self.node if role=="node" else graph.source(self.node,role)
            if not node:
                raise RuntimeError(tr("对应连接已断开。"))
            cmds.select(node,replace=True)
            if role=="node":
                mel.eval("openAEWindow")
        except RuntimeError as exc:
            self.notify(str(exc))

    def configure(self,mode):
        try:
            self.available()
            args = {}
            if mode!="off":
                args["gapMm"] = self.gap.value()
                if mode=="correct":
                    args["limitMm"] = self.limit.value()
                source = self.mode.currentData()
                if source=="known":
                    meshes = [node for uid,node in graph.surfaces(self.node)]
                    if not meshes or not all(meshes):
                        raise RuntimeError(tr("缺少登记网格，请改用已启用碰撞体或当前选择。"))
                    args["surface"] = meshes
                elif source=="selection":
                    meshes = cmds.ls(sl=True,long=True) or []
                    if not meshes or any("." in mesh for mesh in meshes):
                        raise RuntimeError(tr("请选择一个或多个独立碰撞网格。"))
                    args["surface"] = meshes
            cmds.pyrSetWrapContacts(node=self.node,mode=mode,**args)
            self.notify()
            self.linked = None
            self.refresh(self.cloth)
        except RuntimeError as exc:
            self.notify(tr("设置失败 · ")+str(exc))

    def witness(self):
        report = graph.report(self.node)
        uid = self.obstacles.currentData()
        record = next((x for x in report.get("bodies",[]) if x["id"]==uid),None)
        body = dict(graph.surfaces(self.node)).get(uid)
        return record,body

    def locate_face(self,obstacle):
        try:
            self.available()
            record,body = self.witness()
            if not record or not body:
                raise RuntimeError(tr("验收面已变化，请重新检查。"))
            mesh = body if obstacle else graph.display(self.node)
            if not mesh:
                raise RuntimeError(tr("无法定位回绑结果。"))
            face = record["display"]["bodyFace" if obstacle else "polygon"]
            cmds.select("{}.f[{}]".format(mesh,face),replace=True)
        except RuntimeError as exc:
            self.notify(str(exc))

    def update_report(self,*_):
        node = self.node
        if not node or node!=node_name(self.ref):
            return
        transport = cmds.getAttr(node+".outStatus")
        data = graph.report(node)
        status = data["state"]
        mode = cmds.getAttr(node+".contactMode")
        title = tr(STATES.get(status, "检查未通过"))
        text = ""
        if transport.startswith("input"):
            title = tr("显示原动画")
            if cmds.getAttr(node+".enabled"):
                text = tr("请检查驱动缓存和回绑连接。")
        elif status=="adjusted":
            text = tr("顶点 {} 最多移动 {:.3f} mm").format(data["vertex"],data["maxMm"])
        elif status not in ("clear","unchecked"):
            text = tr("显示原始回绑，未通过验收。")
            if status=="invalid":
                text += tr(" 请核对验收面连接。")
        self.state.setText(tr("第 {:g} 帧  ·  {}").format(cmds.currentTime(q=True),title))
        self.state.setStyleSheet("color: #9dddba" if status in ("clear","adjusted") else
                                 ("color: #ffbd82" if status!="unchecked" else ""))
        self.state.setToolTip(data.get("reason",transport))
        self.notes.setText(text)
        self.notes.setVisible(bool(text))
        surfaces = graph.surfaces(node)
        key = (node,mode,tuple(surfaces),cmds.getAttr(node+".contactGapMm"),
               cmds.getAttr(node+".correctionLimitMm"))
        if self.linked!=key:
            self.linked = key
            previous = self.obstacles.currentData()
            self.obstacles.clear()
            for uid,mesh in surfaces:
                self.obstacles.addItem(label(graph.parent(mesh)) if mesh else tr("连接缺失"),uid)
            self.obstacles.setCurrentIndex(max(0,self.obstacles.findData(previous)))
            self.mode.setCurrentIndex(0 if surfaces else 1)
            self.gap.setValue(key[-2])
            self.limit.setValue(key[-1] or 5)
        self.off.setEnabled(bool(mode))
        self.obstacles.setVisible(bool(surfaces))
        record,body = self.witness()
        for control in (self.gap_label,self.target_face,self.body_face):
            control.setVisible(bool(body and record))
        if body and record:
            before,now = record["before"],record["display"]
            self.gap_label.setText(tr("距离 {:.4f} → {:.4f} mm\n下界 {:.4f} mm · 要求 {:g} mm").format(
                before["mm"],now["mm"],now["lowerMm"],data["gapMm"]))
            self.target_face.setText(tr("衣服面 {}").format(now["polygon"]))
            self.body_face.setText(tr("碰撞面 {}").format(now["bodyFace"]))
            self.obstacles.setToolTip(body)

    def refresh(self,cloth):
        owner_changed = node_name(self.owner)!=cloth
        if owner_changed:
            self.owner = handle(cloth) if cloth else None
            self.ref = None
            self.form_mode = self.linked = None
            self.selection = None
            self.clear_issues()
        self.cloth = cloth
        if not cloth:
            self.header.setText(tr("请先创建或选择一件源布料。"))
            self.panel.hide()
            self.removal.hide()
            self.removal.snapshot = None
            self.form.hide()
            self.items.clear()
            self.node = None
            self.palette.sync(None)
            return
        nodes = graph.bindings(cloth)
        chosen = node_name(self.ref)
        current = tuple(cmds.ls(sl=True,long=True,objectsOnly=True) or [])
        live = paint.current()
        if live and live not in nodes:
            paint.stop()
            live = None
        if self.request:
            chosen = next((w for w in nodes if identity(w)==self.request),None)
            self.request = None
            if live and live!=chosen:
                paint.stop()
                current = tuple(cmds.ls(sl=True,long=True,objectsOnly=True) or [])
        elif live:
            chosen = live
            self.form_mode = None
        elif current!=self.selection:
            linked = graph.selected(current)
            if linked in nodes and self.form_mode!="new":
                chosen = linked
        self.selection = current
        if chosen not in nodes:
            chosen = nodes[0] if nodes else None
        if self.node!=chosen or chosen!=node_name(self.ref) or owner_changed:
            self.node = chosen
            self.ref = handle(chosen) if chosen else None
            self.form_mode = None if chosen else "new"
            self.linked = None
            self.amount_dirty = False
            self.clear_issues()
        self.header.setText(tr("驱动  ·  ")+cloth)
        choices = [(label(graph.parent(graph.display(w)))+"  ·  "+w,identity(w)) for w in nodes]
        if choices!=[(self.items.itemText(i),self.items.itemData(i)) for i in range(self.items.count())]:
            self.items.clear()
            for text,uid in choices:
                self.items.addItem(text,uid)
        self.items.setCurrentIndex(nodes.index(chosen) if chosen else -1)
        if chosen:
            self.items.setToolTip((graph.display(chosen) or tr("缺失"))+"  ·  "+chosen)
        self.items.setVisible(bool(nodes))
        self.add.setVisible(bool(nodes) and self.form_mode!="new")
        show_form = self.form_mode is not None or not chosen
        self.palette.sync(None if show_form else chosen)
        removing = self.form_mode=="remove"
        self.removal.setVisible(removing)
        self.form.setVisible(show_form and not removing)
        self.panel.setVisible(not show_form)
        if removing:
            return
        self.removal.snapshot = None
        if show_form:
            repeat = self.form_mode=="rebind"
            mesh = graph.source(chosen,"inMesh") if repeat else graph.selected_mesh()
            solver = graph.source(cloth,"solver")
            frame = cmds.getAttr(solver+".startFrame") if solver else "?"
            self.candidate.setText(tr("参考帧 {}  ·  {}").format(
                frame,tr("目标 ")+label(mesh) if mesh else tr("请选择一个目标网格")))
            self.candidate.setToolTip(mesh or "")
            self.commit.setText(tr("确认重绑") if repeat else tr("创建回绑"))
            self.back.setVisible(bool(nodes))
            return

        self.enabled.setChecked(cmds.getAttr(chosen+".enabled"))
        self.enabled.setEnabled(cmds.getAttr(chosen+".enabled",settable=True))
        self.amount.setEnabled(cmds.getAttr(chosen+".envelope",settable=True))
        if not self.amount.hasFocus() or not self.amount_dirty:
            blocked = QtCore.QSignalBlocker(self.amount)
            self.amount.setValue(cmds.getAttr(chosen+".envelope"))
            del blocked
        method = cmds.getAttr(chosen+".bindMethod")
        side = cmds.getAttr(chosen+".bindDirection")
        direction = next((tr(text) for text,value in DIRECTIONS if side==value),side)
        self.details.setText(tr("绑定帧 {}  ·  {}  ·  {}").format(
            cmds.getAttr(chosen+".bindFrame"),direction,
            tr("最近面") if method=="closest" else tr("指定对应或区域")))
        self.rebind.setEnabled(method=="closest")
        self.rebind.setToolTip(tr("按当前起始帧重新建立对应，保留权重。") if method=="closest" else
                               tr("此绑定需要原材料对应或区域数组，请在脚本中重绑。"))
        self.update_report()
