"""Fixed vertices and editable follow or constraint channels for the active cloth."""
from maya import cmds, mel
from maya.api import OpenMaya as om
from PySide2 import QtCore, QtWidgets

from . import environment, paint, rebind, scene
from .appearance import role, section
from .widgets import ButtonRow, button, combo, description, fields, row
from .stitches import Stitches
from .i18n import tr


def fraction(initial):
    field = QtWidgets.QDoubleSpinBox()
    field.setRange(0, 1)
    field.setDecimals(3)
    field.setSingleStep(0.05)
    field.setKeyboardTracking(False)
    field.setValue(initial)
    return field


class FixedVertices(QtWidgets.QWidget):
    edited = QtCore.Signal(str)

    def __init__(self, refresh_manager):
        super().__init__()
        self.refresh_manager = refresh_manager
        self.cloth = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = section("固定顶点")
        layout.addWidget(self.heading)
        self.apply = button("固定所选顶点", lambda: self.edit(clear=False))
        self.apply.setToolTip("用当前选区替换全部固定顶点。解算时这些顶点保持在静止帧的世界位置。")
        layout.addWidget(self.apply)
        self.select = button("选中固定顶点", self.select_vertices)
        self.select.setToolTip("在当前布料上选中所有已固定的顶点。")
        self.clear = button("清除固定", lambda: self.edit(clear=True))
        self.clear.setToolTip("解除这件布料的全部顶点固定，保留静止帧、跟随权重和其他约束。")
        layout.addLayout(ButtonRow(self.select, self.clear))
        self.notice = role(description(), "note")
        layout.addWidget(self.notice)

    def vertices(self):
        if not self.cloth or cmds.getAttr(self.cloth + ".noFixed"):
            return []
        return cmds.getAttr(self.cloth + ".fixedVertices") or []

    def message(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def refresh(self, cloth):
        self.cloth = cloth
        bound = bool(cloth and cmds.getAttr(cloth + ".restTopology"))
        count = len(self.vertices()) if bound else 0
        self.heading.setText(tr("固定顶点 · {} 个").format(count) if bound else tr("固定顶点"))
        self.apply.setText(tr("用所选顶点替换") if count else tr("固定所选顶点"))
        self.apply.setEnabled(bound)
        self.select.setEnabled(bool(count))
        self.clear.setEnabled(bound and not cmds.getAttr(cloth + ".noFixed"))
        self.message(tr("请先在 Setup（配置）页绑定静止帧。") if cloth and not bound else "")

    def edit(self, clear):
        try:
            options = {"clear": True} if clear else {}
            count = cmds.pyrSetFixedVertices(cloth=self.cloth, **options)
            self.refresh_manager(force=True)
            self.edited.emit(tr("已清除固定顶点。") if clear else tr("已固定 {} 个顶点。").format(count))
        except RuntimeError as exc:
            self.message(scene.guidance(str(exc)))

    def select_vertices(self):
        try:
            info = scene.validation_info(cmds.pyrValidate(cloth=self.cloth))
            if info["topologyHash"] != cmds.getAttr(self.cloth + ".restTopology"):
                raise RuntimeError(tr("网格拓扑已改变。请清除原有固定顶点，再重新绑定静止帧。"))
            ids = self.vertices()
            if not ids or min(ids) < 0 or max(ids) >= info["vertices"]:
                raise RuntimeError(tr("请重新设置固定顶点。"))
            path = om.MSelectionList().add(info["result"]).getDagPath(0)
            component = om.MFnSingleIndexedComponent()
            data = component.create(om.MFn.kMeshVertComponent)
            component.addElements(ids)
            om.MGlobal.selectCommand(om.MSelectionList().add((path, data)), om.MGlobal.kReplaceList)
            self.message("")
        except RuntimeError as exc:
            self.message(scene.guidance(str(exc)))


class Constraints(QtWidgets.QWidget):
    def __init__(self, refresh_manager):
        super().__init__()
        self.refresh_manager = refresh_manager
        self.cloth = self.node = self.channel_id = self.attribute = None
        self.signature = self.selection = None
        top = QtWidgets.QVBoxLayout(self)
        top.setContentsMargins(0, 0, 0, 0)
        self.mode = QtWidgets.QButtonGroup(self)
        self.vertex_mode = QtWidgets.QPushButton("顶点约束")
        self.stitch_mode = QtWidgets.QPushButton("Stitch · 缝合")
        for option in (self.vertex_mode, self.stitch_mode):
            option.setCheckable(True)
            self.mode.addButton(option)
        self.vertex_mode.setChecked(True)
        top.addLayout(ButtonRow(self.vertex_mode, self.stitch_mode))
        self.stitch_selection = ()
        self.stitches = Stitches(refresh_manager)
        self.stitches.hide()
        self.vertices = QtWidgets.QWidget()
        top.addWidget(self.stitches)
        top.addWidget(self.vertices)
        self.stitch_mode.toggled.connect(self.switch_mode)
        outer = QtWidgets.QVBoxLayout(self.vertices)
        outer.setContentsMargins(0, 0, 0, 0)
        groups = []

        def group():
            widget = QtWidgets.QWidget()
            groups.append(widget)
            outer.addWidget(widget)
            content = QtWidgets.QVBoxLayout(widget)
            content.setContentsMargins(0, 0, 0, 0)
            return content

        self.fixed = FixedVertices(refresh_manager)
        groups.append(self.fixed)
        outer.addWidget(self.fixed)
        layout = group()
        layout.addWidget(section("新建约束 · 先选顶点"))
        self.kind = combo(minimum=6)
        self.kind.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        for label, key in (("Grab · 抓取", "grab"), ("Attach · 附着", "attach"), ("Pin · 弹性固定", "pin"),
                           ("Goal · 目标形状", "goal"), ("Surface · 表面附着", "surface"),
                           ("Hold · 单向托举", "hold")):
            self.kind.addItem(label, key)
        self.create = role(button("创建", self.create_constraint), "primary")
        layout.addLayout(ButtonRow(self.kind, self.create))
        self.band_dialog = None
        self.band = button("长带分段释放…", self.open_band)
        layout.addWidget(self.band)
        layout = outer
        layout.addWidget(section("当前编辑通道"))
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
        layout.addLayout(ButtonRow(self.pick, self.locate))
        self.goal_dialog = None
        self.goal_pose = button("从模拟姿态取形…", self.open_goal_pose)
        layout.addWidget(self.goal_pose)
        self.surface = QtWidgets.QWidget()
        self.radius = environment.field()
        self.radius.setToolTip("0 固定到锚点。正值允许在绑定三角面的切平面内滑动，越界时柔性拉回。")
        self.offset = environment.field()
        self.offset.setToolTip("保留绑定间距，再沿目标面的法线增加偏移。负值沿反方向。")
        form = fields(self.surface, ("限滑半径 · mm", self.radius), ("法线偏移 · mm", self.offset))
        form.setContentsMargins(0, 0, 0, 0)
        self.surface.setLayout(form)
        self.surface.hide()
        layout.addWidget(self.surface)
        self.grab_settings = QtWidgets.QWidget()
        self.stiffness = environment.field()
        self.stiffness.setToolTip("只改变本次抓取的刚度，范围 1 到 4。过高会增加伸长和松手回弹。")
        form = fields(self.grab_settings, ("抓取刚度倍率", self.stiffness))
        form.setContentsMargins(0, 0, 0, 0)
        self.grab_settings.setLayout(form)
        self.grab_settings.hide()
        layout.addWidget(self.grab_settings)
        self.radius.editingFinished.connect(lambda: self.edit_setting(self.radius, "slideRadiusMm", 0))
        self.offset.editingFinished.connect(lambda: self.edit_setting(self.offset, "surfaceOffsetMm", -1e6))
        self.stiffness.editingFinished.connect(lambda: self.edit_setting(self.stiffness, "grabStiffness", 1, 4))
        self.go_bind = button("到绑定帧", lambda: self.binding_action(rebind.locate))
        self.inspect_bind = button("检查绑定", lambda: self.binding_action(rebind.inspect))
        self.inspect_bind.setToolTip("比较当前布面与约束保存的位置。确认后才更新布点。")
        layout.addLayout(ButtonRow(self.go_bind, self.inspect_bind))
        self.pull_dialog = None
        self.pull = button("牵引与松手…", self.open_pull)
        layout.addWidget(self.pull)
        self.editor = button("编辑属性", self.open_editor)
        layout.addWidget(self.editor)
        self.mute = QtWidgets.QCheckBox("暂停施力")
        self.mute.setToolTip("按零强度采集这个约束，保留强度曲线、权重和目标运动。取消勾选可恢复。")
        self.mute.setVisible(False)
        self.mute.clicked.connect(self.toggle_mute)
        layout.addWidget(self.mute)
        self.strength = fraction(0)
        self.strength.setToolTip("已有动画时，修改强度会在当前帧打键。")
        self.strength.valueChanged.connect(self.write_strength)
        self.key = button("K", self.set_key)
        self.key.setToolTip("在当前帧记录强度关键帧。曲线可在 Maya 曲线编辑器中调整。")
        self.key.setMaximumWidth(48)
        self.weight = fraction(1)
        layout.addLayout(fields(self, ("强度", row(self.strength, self.key)), ("填充值", self.weight)))
        self.all = button("整件填充", lambda: self.fill(False))
        self.selected = button("选区填充", lambda: self.fill(True))
        layout.addLayout(ButtonRow(self.all, self.selected))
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

    def switch_mode(self, sewing):
        if sewing:
            paint.stop()
            self.stitches.refresh(self.cloth)
        self.vertices.setVisible(not sewing)
        self.stitches.setVisible(sewing)

    def refresh(self, cloth, force=False):
        if force or cloth != self.cloth:
            self.fixed.refresh(cloth)
        nodes = ([cloth] + scene.constraints(cloth)) if cloth else []
        selected = tuple(cmds.ls(selection=True, type="pyrConstraint") or [])
        seams = tuple(cmds.ls(selection=True, type="pyrStitch") or [])
        preferred = None
        if seams != self.stitch_selection and len(seams) == 1 and seams[0] in scene.stitches(cloth):
            preferred = seams[0]
            self.stitch_mode.setChecked(True)
        elif selected != self.selection and selected:
            self.vertex_mode.setChecked(True)
        self.stitch_selection = seams
        if self.stitch_mode.isChecked() and (force or preferred or self.cloth != cloth):
            self.stitches.refresh(cloth, preferred)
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
                labels.append(tr("跟随输入 · ") + n)
            else:
                kind = cmds.getAttr(n + ".constraintType", asString=True)
                target = scene.target_for(n)
                suffix = (" → " + (target.split("|")[-1] if target else tr("待拾取"))) if kind != "Pin" else ""
                state = tr("已暂停 · ") if cmds.getAttr(n + ".muteStrength") else ""
                labels.append("{}{} · {}{}".format(state, kind, n, suffix))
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
            self.binding.setText(tr("请选择一件布料。"))
            self.notice.hide()
            self.go_bind.hide()
            self.inspect_bind.hide()
            self.pull.hide()
            self.goal_pose.hide()
            self.pick.hide()
            self.surface.hide()
            self.grab_settings.hide()
            self.locate.hide()
            self.mute.hide()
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
        kind = "" if follow else cmds.getAttr(node + ".constraintType", asString=True)
        needs_target = not follow and kind != "Pin"
        goal = kind == "Goal"
        self.pick.setVisible(needs_target)
        self.goal_pose.setVisible(goal)
        self.goal_pose.setEnabled(goal and not cmds.getAttr(node+".boundTargetId"))
        self.locate.setVisible(needs_target)
        self.mute.setVisible(not follow)
        self.go_bind.setVisible(not follow and not goal)
        self.inspect_bind.setVisible(not follow and kind not in ("Goal", "Surface"))
        self.pull.setVisible(kind in ("Grab", "Attach", "Goal", "Hold"))
        self.surface.setVisible(kind == "Surface")
        self.grab_settings.setVisible(kind == "Grab")
        if kind in ("Surface", "Grab"):
            self.read_settings(True)
        self.reset.hide()
        label = tr("上游动画 · 按子步跟随")
        if not follow:
            label = tr("绑定帧 {:g} · ").format(cmds.getAttr(node + ".bindFrame"))
            if needs_target:
                target = scene.target_for(node)
                self.locate.setEnabled(bool(target))
                if kind == "Surface":
                    label += target or tr("请选择独立三角网格，允许不同拓扑。")
                elif kind == "Hold":
                    label += (target or tr("拾取独立的刚性控制器")) + "\n"
                    label += tr("沿局部 +Y 托举，允许侧滑和向上离开。初始强度为 0。")
                elif goal:
                    label = tr("按相同顶点编号跟随 · ") + (target or tr("请选择独立的同拓扑网格。"))
                else:
                    label += target or tr("请选择手部控制器或 Locator，再拾取目标。")
            else:
                label += tr("世界位置软约束")
        self.binding.setText(label)
        self.binding.setToolTip(tr("仅托住高度。若衣摆侧滑过远，可给同一区域另加低强度 Attach，按轮廓调整。")
                                if kind == "Hold" else "")
        self.map_label.setText("{} / {} / {}".format(self.cloth, tr("动画输入") if follow else node,
                                                    tr("跟随权重") if follow else
                                                    (tr("抓取权重") if cmds.getAttr(node + ".constraintType") == 2
                                                     else tr("约束权重"))))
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

    def open_band(self):
        import shiboken2
        from .ribbon_dialog import RibbonDialog
        try:
            if self.band_dialog and shiboken2.isValid(self.band_dialog):
                self.band_dialog.close()
            self.band_dialog = RibbonDialog(self)
            self.band_dialog.show()
        except (RuntimeError, ValueError) as exc:
            self.error(exc)

    def open_goal_pose(self):
        import shiboken2
        from .goal_pose import GoalPoseDialog
        try:
            if self.goal_dialog and shiboken2.isValid(self.goal_dialog):
                self.goal_dialog.close()
            self.goal_dialog = GoalPoseDialog(self)
            self.goal_dialog.show()
        except (RuntimeError, ValueError) as exc:
            self.error(exc)

    def open_pull(self):
        import shiboken2
        from .grip import GripDialog
        try:
            if self.pull_dialog and shiboken2.isValid(self.pull_dialog):
                self.pull_dialog.close()
            self.pull_dialog = GripDialog(self)
            self.pull_dialog.show()
        except (RuntimeError, ValueError) as exc:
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
            kind = cmds.getAttr(self.node + ".constraintType", asString=True)
            if kind in ("Goal", "Surface") and (len(selection) != 1 or "." in selection[0]):
                raise RuntimeError(tr("请选择独立的同拓扑网格。") if kind == "Goal"
                                   else tr("请选择独立三角网格，允许不同拓扑。"))
            if kind not in ("Goal", "Surface") and (len(selection) != 1 or
                                                    not cmds.objectType(selection[0], isAType="transform")):
                raise RuntimeError(tr("只选一个控制器、关节或 Locator。"))
            cmds.undoInfo(openChunk=True, chunkName="Pick Pyrrha target")
            try:
                cmds.pyrPickTarget(constraint=self.node, target=selection[0])
                cmds.select(self.node, replace=True)
            finally:
                cmds.undoInfo(closeChunk=True)
            self.refresh_manager(force=True)
            if kind == "Surface":
                self.message(tr("表面已绑定。半径为 0 时保持原来的附着位置。"))
            elif kind == "Hold":
                self.message(tr("已按绑定帧记录各点高度。请核对局部 +Y 方向并设置强度曲线。"))
            else:
                self.message(tr("已连接目标形状。请检查权重和强度。") if kind == "Goal" else tr("已按绑定帧记录目标偏移。"))
        except RuntimeError as exc:
            if self.node and cmds.objExists(self.node) and "Pick one independent target mesh" in str(exc) and (
                    cmds.getAttr(self.node + ".constraintType", asString=True) == "Surface"):
                self.message(tr("请选择独立三角网格，允许不同拓扑。"))
            else:
                self.error(exc)

    def locate_target(self):
        target = scene.target_for(self.node)
        if target:
            cmds.select(target, replace=True)

    def open_editor(self):
        if self.node and cmds.objExists(self.node):
            cmds.select(self.node, replace=True)
            mel.eval("openAEWindow")

    def toggle_mute(self, checked):
        if not self.node or self.node == self.cloth:
            return
        try:
            cmds.setAttr(self.node + ".muteStrength", checked)
            self.message(tr("已更改施力设置，请核对旧缓存。"))
        except RuntimeError as exc:
            self.error(exc)
        self.read_strength()

    def read_settings(self, force=False):
        if not self.grab_settings.isHidden():
            items = (("grabStiffness", self.stiffness),)
        elif not self.surface.isHidden():
            items = (("slideRadiusMm", self.radius), ("surfaceOffsetMm", self.offset))
        else:
            return
        for attr, edit in items:
            plug = self.node + "." + attr
            edit.setEnabled(cmds.getAttr(plug, settable=True))
            environment.populate(edit, cmds.getAttr(plug), force)

    def edit_setting(self, edit, attr, minimum, maximum=1e6):
        group = self.grab_settings if edit == self.stiffness else self.surface
        if not edit.isModified() or not edit.isEnabled() or group.isHidden():
            return
        edit.setModified(False)
        try:
            value = float(edit.text())
            if not minimum <= value <= maximum:
                raise ValueError()
            if edit == self.stiffness and not cmds.undoInfo(q=True, state=True):
                raise RuntimeError(tr("Maya 撤销已关闭。请开启撤销再更新。"))
            environment.write(self.node, self.channel_id, attr, value)
            self.message(tr("已更改施力设置，请核对旧缓存。"))
        except ValueError:
            self.message(tr("请填写 {:g} 到 {:g} 之间的数值。").format(minimum, maximum))
        except RuntimeError as exc:
            self.error(exc)
        if self.node and environment.identity(self.node) == self.channel_id:
            self.read_settings(True)

    def read_strength(self):
        if not self.attribute or not cmds.objExists(self.attribute):
            return
        self.read_settings()
        muted = self.node != self.cloth and cmds.getAttr(self.node + ".muteStrength")
        self.mute.setChecked(muted)
        self.strength.setEnabled(not muted)
        self.key.setEnabled(not muted)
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
                    raise RuntimeError(tr("强度由其他节点控制，请在属性编辑器检查输入连接。"))
                cmds.setKeyframe(self.attribute, value=value)
            else:
                cmds.setAttr(self.attribute, value)
            self.message(tr("已改强度，请核对旧缓存。"))
        except RuntimeError as exc:
            self.error(exc)
        self.read_strength()

    def set_key(self):
        try:
            cmds.setKeyframe(self.attribute, value=cmds.getAttr(self.attribute))
            self.message(tr("已在第 {:g} 帧记录强度。").format(cmds.currentTime(q=True)))
            self.read_strength()
        except RuntimeError as exc:
            self.error(exc)

    def fill(self, selected):
        try:
            mode = {"selectedVertices": True} if selected else {"allVertices": True}
            count = cmds.pyrSetWeights(node=self.node, value=self.weight.value(), **mode)
            self.message(tr("已更新 {} 个顶点，请核对旧缓存。").format(count))
        except RuntimeError as exc:
            self.error(exc)

    def reset_follow(self):
        try:
            cmds.pyrSetWeights(node=self.cloth, value=0, allVertices=True, resetTopology=True)
            self.reset.hide()
            self.message(tr("跟随权重已清零，请重新设置。"))
        except RuntimeError as exc:
            self.error(exc)
