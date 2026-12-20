"""Editor for one explicit follow or constraint channel at a time."""
from maya import cmds, mel
from PySide2 import QtWidgets

from . import paint, rebind, scene
from .widgets import button, combo, description, row


def fraction(initial):
    field = QtWidgets.QDoubleSpinBox()
    field.setRange(0, 1)
    field.setDecimals(3)
    field.setSingleStep(0.05)
    field.setKeyboardTracking(False)
    field.setValue(initial)
    return field


class Constraints(QtWidgets.QWidget):
    def __init__(self, refresh_manager):
        super().__init__()
        self.refresh_manager = refresh_manager
        self.cloth = self.node = self.channel_id = self.attribute = None
        self.signature = self.selection = None
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        groups = []

        def group():
            widget = QtWidgets.QWidget()
            groups.append(widget)
            outer.addWidget(widget)
            content = QtWidgets.QVBoxLayout(widget)
            content.setContentsMargins(0, 0, 0, 0)
            return content

        layout = group()
        layout.addWidget(description("新建约束 · 请先选布料顶点"))
        self.kind = combo()
        for label, key in (("Grab · 抓取", "grab"), ("Attach · 附着", "attach"), ("Pin · 固定到空间", "pin")):
            self.kind.addItem(label, key)
        self.create = button("创建", self.create_constraint)
        layout.addLayout(row(self.kind, self.create))
        layout.addSpacing(6)
        layout = outer
        layout.addWidget(description("当前编辑通道"))
        self.channels = combo()
        self.channels.activated[int].connect(self.activate)
        layout.addWidget(self.channels)
        self.binding = description()
        layout.addWidget(self.binding)
        self.map_label = description()
        layout.addWidget(self.map_label)
        layout = group()
        self.pick = button("使用当前选择", self.pick_target)
        self.locate = button("定位目标", self.locate_target)
        layout.addLayout(row(self.pick, self.locate))
        self.go_bind = button("到绑定帧", lambda: self.binding_action(rebind.locate))
        self.inspect_bind = button("检查绑定", lambda: self.binding_action(rebind.inspect))
        self.inspect_bind.setToolTip("比较当前布面与约束保存的位置。确认后才更新布点。")
        layout.addLayout(row(self.go_bind, self.inspect_bind))
        self.editor = button("编辑属性", self.open_editor)
        layout.addWidget(self.editor)
        self.strength = fraction(0)
        self.strength.setToolTip("已有动画时，修改强度会在当前帧打键。")
        self.strength.valueChanged.connect(self.write_strength)
        self.key = button("K", self.set_key)
        self.key.setToolTip("在当前帧记录强度关键帧。曲线可在 Maya 曲线编辑器中调整。")
        self.key.setMaximumWidth(48)
        layout.addLayout(row(QtWidgets.QLabel("强度"), self.strength, self.key))
        self.weight = fraction(1)
        layout.addLayout(row(QtWidgets.QLabel("填充值"), self.weight))
        self.all = button("整件填充", lambda: self.fill(False))
        self.selected = button("选区填充", lambda: self.fill(True))
        layout.addLayout(row(self.all, self.selected))
        self.reset = button("清空跟随图并绑定新拓扑", self.reset_follow)
        self.reset.hide()
        layout.addWidget(self.reset)
        layout = outer
        self.palette = paint.Palette(self.message, self.error, groups)
        layout.addWidget(self.palette)
        self.notice = description()
        self.notice.hide()
        layout.addWidget(self.notice)
        layout.addStretch(1)

    def message(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def error(self, exc):
        self.message(scene.guidance(str(exc)))
        if self.node == self.cloth and "topology" in str(exc).lower():
            self.reset.show()

    def refresh(self, cloth, force=False):
        nodes = ([cloth] + scene.constraints(cloth)) if cloth else []
        selected = tuple(cmds.ls(selection=True, type="pyrConstraint") or [])
        ids = {cmds.ls(n, uuid=True)[0]: n for n in nodes}
        chosen = ids.get(self.channel_id, cloth)
        if selected != self.selection and len(selected) == 1 and selected[0] in nodes:
            chosen = selected[0]
        self.selection = selected
        live = paint.current()
        if live:
            if live in nodes:
                chosen = live
            else:
                paint.stop()
        labels = []
        for n in nodes:
            if n == cloth:
                labels.append("跟随输入 · " + n)
            else:
                kind = cmds.getAttr(n + ".constraintType", asString=True)
                target = scene.target_for(n)
                suffix = (" → " + (target.split("|")[-1] if target else "待拾取")) if kind != "Pin" else ""
                labels.append("{} · {}{}".format(kind, n, suffix))
        signature = (cloth, tuple(ids), labels)
        self.cloth = cloth
        if self.signature != signature:
            self.signature = signature
            self.channels.clear()
            for n, label in zip(nodes, labels):
                self.channels.addItem(label, n)
            force = True
        if chosen != self.node or force:
            self.choose(chosen)
        self.palette.sync(self.node)
        self.read_strength()

    def choose(self, node):
        if not node or self.channels.findData(node) < 0:
            self.node = self.attribute = None
            self.binding.setText("请选择一件布料。")
            self.notice.hide()
            self.go_bind.hide()
            self.inspect_bind.hide()
            self.pick.hide()
            self.locate.hide()
            self.reset.hide()
            self.map_label.clear()
            self.palette.sync(None)
            return
        if node != self.node:
            self.message("")
        self.node = node
        self.channel_id = cmds.ls(node, uuid=True)[0]
        self.channels.setCurrentIndex(self.channels.findData(node))
        self.channels.setToolTip(self.channels.currentText())
        follow = node == self.cloth
        self.attribute = node + (".followStrength" if follow else ".strength")
        needs_target = not follow and cmds.getAttr(node + ".constraintType") != 0
        self.pick.setVisible(needs_target)
        self.locate.setVisible(needs_target)
        self.go_bind.setVisible(not follow)
        self.inspect_bind.setVisible(not follow)
        self.reset.hide()
        label = "上游动画 · 按子步跟随"
        if not follow:
            label = "绑定帧 {:g} · ".format(cmds.getAttr(node + ".bindFrame"))
            if needs_target:
                target = scene.target_for(node)
                self.locate.setEnabled(bool(target))
                label += target or "请选择手部控制器或 Locator，再拾取目标。"
            else:
                label += "世界位置软约束"
        self.binding.setText(label)
        self.map_label.setText("{} / {} / {}".format(self.cloth, "动画输入" if follow else node,
                                                    "跟随权重" if follow else
                                                    ("抓取权重" if cmds.getAttr(node + ".constraintType") == 2
                                                     else "约束权重")))
        self.read_strength()
        live = paint.current()
        if live and live != node:
            self.palette.node = node
            self.palette.start()
        else:
            self.palette.sync(node)

    def activate(self, index):
        self.choose(self.channels.itemData(index))

    def create_constraint(self):
        from .menu import create_constraint
        try:
            create_constraint(self.kind.currentData())
        except RuntimeError as exc:
            self.error(exc)

    def binding_action(self, action):
        try:
            self.message("")
            action(self)
        except (RuntimeError, ValueError) as exc:
            self.error(exc)

    def pick_target(self):
        try:
            selection = cmds.ls(selection=True, long=True) or []
            if len(selection) != 1 or not cmds.objectType(selection[0], isAType="transform"):
                raise RuntimeError("只选一个控制器、关节或 Locator。")
            cmds.undoInfo(openChunk=True, chunkName="Pick Pyrrha target")
            try:
                cmds.pyrPickTarget(constraint=self.node, target=selection[0])
                cmds.select(self.node, replace=True)
            finally:
                cmds.undoInfo(closeChunk=True)
            self.refresh_manager(force=True)
            self.message("已按绑定帧记录目标偏移。")
        except RuntimeError as exc:
            self.error(exc)

    def locate_target(self):
        target = scene.target_for(self.node)
        if target:
            cmds.select(target, replace=True)

    def open_editor(self):
        if self.node and cmds.objExists(self.node):
            cmds.select(self.node, replace=True)
            mel.eval("openAEWindow")

    def read_strength(self):
        if not self.attribute or not cmds.objExists(self.attribute):
            return
        t = cmds.currentTime(q=True)
        keyed = cmds.keyframe(self.attribute, q=True, time=(t,t), keyframeCount=True)
        self.key.setText("◆" if keyed else "K")
        if not self.strength.hasFocus():
            self.strength.blockSignals(True)
            self.strength.setValue(cmds.getAttr(self.attribute))
            self.strength.blockSignals(False)

    def write_strength(self, value):
        try:
            if cmds.connectionInfo(self.attribute, isDestination=True):
                if not cmds.keyframe(self.attribute, q=True, keyframeCount=True):
                    raise RuntimeError("强度由其他节点控制，请在属性编辑器检查输入连接。")
                cmds.setKeyframe(self.attribute, value=value)
            else:
                cmds.setAttr(self.attribute, value)
            self.message("已改强度，请核对旧缓存。")
        except RuntimeError as exc:
            self.error(exc)
        self.read_strength()

    def set_key(self):
        try:
            cmds.setKeyframe(self.attribute, value=cmds.getAttr(self.attribute))
            self.message("已在第 {:g} 帧记录强度。".format(cmds.currentTime(q=True)))
            self.read_strength()
        except RuntimeError as exc:
            self.error(exc)

    def fill(self, selected):
        try:
            mode = {"selectedVertices": True} if selected else {"allVertices": True}
            count = cmds.pyrSetWeights(node=self.node, value=self.weight.value(), **mode)
            self.message("已更新 {} 个顶点，请核对旧缓存。".format(count))
        except RuntimeError as exc:
            self.error(exc)

    def reset_follow(self):
        try:
            cmds.pyrSetWeights(node=self.cloth, value=0, allVertices=True, resetTopology=True)
            self.reset.hide()
            self.message("跟随权重已清零，请重新设置。")
        except RuntimeError as exc:
            self.error(exc)
