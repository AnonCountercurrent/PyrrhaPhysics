"""Static scene controls. Refresh labels on rename, check identities before writes."""
import math

from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import scene, solver_options
from .appearance import role
from .widgets import ButtonRow, button, combo, description, fields
from .i18n import tr


def identity(node):
    if node and cmds.objExists(node):
        return cmds.ls(node, uuid=True)[0]
    return None


def field():
    value = QtWidgets.QLineEdit()
    value.setAlignment(QtCore.Qt.AlignRight)
    value.setMinimumWidth(60)
    value.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
    return value


def populate(edit, value, changed):
    if changed or not edit.hasFocus():
        edit.setText(format(value, ".12g"))
        edit.setModified(False)


def write(node, expected, attr, value):
    if not node or not expected or identity(node) != expected:
        raise RuntimeError(tr("对象已更换，请重新选择。"))
    plug = node+"."+attr
    if cmds.getAttr(plug) != value:
        if not cmds.getAttr(plug, settable=True):
            raise RuntimeError(tr("属性已锁定或被连接，请检查属性编辑器。"))
        cmds.setAttr(plug, value)


class Settings(QtWidgets.QWidget):
    def __init__(self, controller, refresh):
        super().__init__()
        self.controller = controller
        self.update_scene = refresh
        self.note = description()
        self.note.hide()
        self.ids = {}

    def edit(self, node, key, attr, widget, minimum=None):
        if self.controller.phase == "capture" or (isinstance(widget, QtWidgets.QLineEdit) and not widget.isModified()):
            return
        self.note.hide()
        try:
            if isinstance(widget, QtWidgets.QLineEdit):
                widget.setModified(False)
                value = float(widget.text().strip())
                if not math.isfinite(value) or (minimum is not None and value < minimum):
                    raise ValueError()
            elif isinstance(widget, QtWidgets.QComboBox):
                value = widget.currentData()
            else:
                value = widget.isChecked()
            write(node, self.ids.get(key), attr, value)
        except (RuntimeError, ValueError) as exc:
            message = tr("请填写有限数值。") if minimum is None else tr("请填写不小于 {:g} 的有限数值。").format(minimum)
            self.note.setText(str(exc) if isinstance(exc, RuntimeError) else message)
            self.note.show()
        finally:
            self.update_scene(force=True)


class Forces(Settings):
    def __init__(self, controller, refresh):
        super().__init__(controller, refresh)
        self.solver = self.cloth = None
        self.method = combo(minimum=5)
        self.method.addItem("对角 · 默认", 0)
        self.method.addItem("MAS · 多层", 1)
        self.method.setToolTip("共享的有限元预条件器。MAS 有时能加快求解，切换可能改变褶皱。")
        self.method.activated[int].connect(
            lambda: self.edit(self.solver, "solver", "femPreconditioner", self.method))
        self.prediction = combo(minimum=5)
        self.prediction.addItem("自动 · 大网格", 2)
        self.prediction.addItem("始终开启", 1)
        self.prediction.addItem("始终关闭", 0)
        self.prediction.setToolTip("自动模式按本次解算的布料顶点数决定是否开启。合计至少 32,768 点时开启，不计碰撞体。求解组共享设置，预测可能改变局部褶皱。")
        self.prediction.activated[int].connect(
            lambda: self.edit(self.solver, "solver", "velocityPrediction", self.prediction))
        self.startup = combo(minimum=5)
        self.startup.addItem("常规", 0)
        self.startup.addItem("仅接触", 1)
        self.startup.addItem("无下坠", 2)
        self.startup.setToolTip("无下坠会在每次解算前反求初始应力。仅接触可用相同碰撞体做普通起步对照。")
        self.startup.activated[int].connect(
            lambda: self.edit(self.cloth, "cloth", "initialization", self.startup))
        self.start_note = role(description(), "note")
        self.gravity = field()
        self.gravity.setToolTip("求解组共享的 Y 方向重力加速度。输入 0 可关闭重力。")
        self.strict_note = role(description(), "note")
        self.strict = QtWidgets.QCheckBox("严格收敛")
        self.strict.setToolTip("把牛顿迭代的速度阈值从 0.005 降到 0.00025 m/s，上限为 320 次。可能增加耗时或改变姿态。")
        self.strict.clicked.connect(lambda: self.edit(self.solver, "solver", "strictConvergence", self.strict))
        self.extended = QtWidgets.QCheckBox("最多 320 次迭代")
        self.extended.setToolTip("常规起步时，将整个求解组每个子步的牛顿迭代上限从 100 提至 320，保留原收敛阈值。严格收敛或其他起步方式已允许 320 次。困难步骤可能更慢。")
        self.extended.clicked.connect(lambda: self.edit(self.solver, "solver", "extendNewtonLimit", self.extended))
        self.preset = button("长带预设", self.use_preset)
        self.preset.setToolTip("为整个求解组开启严格收敛、MAS 和速度预测。可一次撤销。请重新解算并比较自由端。")
        self.contact = QtWidgets.QCheckBox("本件自碰撞")
        self.contact.setToolTip("关闭后允许同一件布料互穿，外部碰撞体仍有效。")
        self.help = description("自碰撞已关闭，同一衣件的布面可以互穿。")
        self.help.hide()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.form = fields(self, ("重力 Y · m/s²", self.gravity), ("预条件器", self.method),
                           ("速度预测", self.prediction), ("起步方式", self.startup))
        layout.addLayout(self.form)
        layout.addLayout(ButtonRow(self.strict, self.preset))
        layout.addWidget(self.extended)
        layout.addWidget(self.strict_note)
        layout.addWidget(self.start_note)
        layout.addWidget(self.contact)
        layout.addWidget(self.help)
        layout.addWidget(self.note)
        self.gravity.editingFinished.connect(lambda: self.edit(self.solver,"solver","gravityY",self.gravity))
        self.contact.clicked.connect(lambda: self.edit(self.cloth,"cloth","selfContact",self.contact))

    def use_preset(self):
        if self.controller.active:
            return
        try:
            if not self.solver or identity(self.solver) != self.ids.get("solver"):
                raise RuntimeError(tr("对象已更换，请重新选择。"))
            solver_options.ribbon_preset(self.solver)
            self.note.hide()
        except RuntimeError as exc:
            self.note.setText(str(exc))
            self.note.show()
        finally:
            self.update_scene(force=True)

    def refresh(self, nodes, force=False):
        self.solver, self.cloth = nodes.get("Solver"), nodes.get("Cloth")
        ids = {"solver": identity(self.solver), "cloth": identity(self.cloth)}
        changed = ids != self.ids
        if changed:
            self.note.hide()
        self.ids = ids
        self.preset.setEnabled(bool(all(ids.values()) and not self.controller.active))
        can_edit = bool(all(ids.values()) and self.controller.phase != "capture")
        self.strict.setEnabled(can_edit)
        self.strict.setChecked(bool(self.solver and cmds.getAttr(self.solver+".strictConvergence")))
        self.extended.setChecked(bool(self.solver and cmds.getAttr(self.solver+".extendNewtonLimit")))
        self.extended.setEnabled(can_edit and not self.strict.isChecked()
                                 and cmds.getAttr(self.cloth+".initialization") == 0)
        self.strict_note.setVisible(self.strict.isChecked())
        if self.strict.isChecked():
            self.strict_note.setText(tr("影响整个求解组。复跑差异可能减小，松手后的轮廓也可能变化。请保留旧版并比较自由端。"))
        if not all(ids.values()):
            self.method.setCurrentIndex(-1)
            self.prediction.setCurrentIndex(-1)
            self.startup.setCurrentIndex(-1)
            self.start_note.hide()
            self.gravity.clear()
            self.contact.setChecked(False)
            self.help.hide()
            return
        self.method.setCurrentIndex(self.method.findData(cmds.getAttr(self.solver+".femPreconditioner")))
        self.prediction.setCurrentIndex(self.prediction.findData(cmds.getAttr(self.solver+".velocityPrediction")))
        mode = cmds.getAttr(self.cloth+".initialization")
        self.startup.setCurrentIndex(self.startup.findData(mode))
        self.start_note.setVisible(bool(mode))
        if mode:
            self.start_note.setText(tr("请先摆好衣形。解算时会检查初始承托，保留重力和动态响应。")
                                    if mode == 2 else tr("请停用固定点、软目标和缝线。碰撞体离开后布料可自由下落。"))
        populate(self.gravity, cmds.getAttr(self.solver+".gravityY"), changed or force)
        self.contact.setChecked(cmds.getAttr(self.cloth+".selfContact"))
        self.help.setVisible(not self.contact.isChecked())


class Colliders(Settings):
    def __init__(self, controller, refresh):
        super().__init__(controller, refresh)
        self.choose_id = None
        self.node = None
        self.count = role(description(), "section")
        self.items = combo()
        self.items.setToolTip("同一求解组的外部碰撞体。停用会保留模型和连接。")
        self.items.activated[int].connect(self.choose)
        self.active = QtWidgets.QCheckBox("启用")
        self.contact = QtWidgets.QCheckBox("自身碰撞")
        self.contact.setToolTip("仅影响此碰撞体内部的接触。关闭前，请检查动画中的模型是否自相交。")
        self.contact.clicked.connect(lambda: self.edit(self.node,"collider","selfContact",self.contact))
        self.locate = button("选择模型", self.select_input)
        self.pair = QtWidgets.QCheckBox("本件单独设置摩擦")
        self.pair_value = field()
        self.pair_value.setToolTip("只影响当前衣件与所选碰撞体。0 表示无摩擦，仍保留法向碰撞。取消勾选可恢复共用值。")
        self.pair.clicked.connect(lambda: self.edit_pair(True))
        self.pair_value.editingFinished.connect(lambda: self.edit_pair(False))
        self.radius = field()
        self.radius.setToolTip("从碰撞表面向外的接触半径，单位为毫米。")
        self.friction = field()
        self.friction.setToolTip("此碰撞体与布料间的摩擦系数，无单位。0 表示无摩擦。")
        self.friction.editingFinished.connect(
            lambda: self.edit(self.node,"collider","friction",self.friction,0))
        self.radius.editingFinished.connect(
            lambda: self.edit(self.node,"collider","radiusMm",self.radius,1e-6))
        self.active.clicked.connect(lambda: self.edit(self.node,"collider","enabled",self.active))
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,3,0,4)
        layout.addWidget(self.count)
        layout.addWidget(self.items)
        layout.addLayout(ButtonRow(self.active, self.contact, self.locate))
        layout.addLayout(fields(self, ("接触半径 · mm", self.radius), (tr("共用摩擦系数"), self.friction)))
        layout.addWidget(self.pair)
        layout.addLayout(fields(self, (tr("本件摩擦系数"), self.pair_value)))
        layout.addWidget(self.note)
        self.signature = None
        self.hide()

    def edit_pair(self, toggle):
        if self.controller.phase == "capture" or (not toggle and not self.pair_value.isModified()):
            return
        self.note.hide()
        try:
            cloth = scene.current()
            if (not cloth or identity(cloth) != self.ids.get("cloth") or not self.node
                    or identity(self.node) != self.ids.get("collider")):
                raise RuntimeError(tr("对象已更换，请重新选择。"))
            if toggle:
                value = cmds.getAttr(self.node+".friction") if self.pair.isChecked() else None
            else:
                if not self.pair.isChecked() or not solver_options.find(cloth, self.node):
                    raise RuntimeError(tr("对象已更换，请重新选择。"))
                value = float(self.pair_value.text().strip())
            solver_options.set_friction(cloth, self.node, value)
        except (ValueError, RuntimeError) as exc:
            self.note.setText(tr("摩擦系数必须是非负有限值。") if isinstance(exc, ValueError) else str(exc))
            self.note.show()
        finally:
            self.update_scene(force=True)

    def choose(self, index):
        self.choose_id = self.items.itemData(index)
        self.refresh(force=True)

    def select_input(self):
        node = self.node
        if node and identity(node)==self.choose_id:
            shapes = cmds.listConnections(node+".inMesh", source=True, destination=False, shapes=True) or []
            if len(shapes)==1:
                cmds.select(shapes[0],replace=True)
                return
        self.note.setText(tr("请检查外物的输入网格连接。"))
        self.note.show()

    def refresh(self, force=False):
        choices = [(identity(node),node,bool(cmds.getAttr(node+".enabled"))) for node in scene.colliders()]
        self.setVisible(bool(choices))
        if choices != self.signature:
            self.signature = choices
            if self.choose_id is None and choices:
                self.choose_id = choices[0][0]
            self.items.clear()
            for uid, name, enabled in choices:
                self.items.addItem(name if enabled else tr("已停用 · ") + name, uid)
        index = self.items.findData(self.choose_id) if self.choose_id else -1
        self.items.setCurrentIndex(index)
        self.node = choices[index][1] if index>=0 else None
        selected = self.choose_id if self.node else None
        cloth = scene.current()
        uid = identity(cloth)
        changed = self.ids.get("collider") != selected or self.ids.get("cloth") != uid
        self.ids["cloth"] = uid
        self.ids["collider"] = selected
        if changed:
            self.note.hide()
            for item in (self.radius, self.friction):
                item.setModified(False)
        self.count.setText(tr("已启用 {} / {} 个碰撞体").format(sum(e for _,_,e in choices),len(choices)))
        self.active.setEnabled(self.node is not None)
        self.locate.setEnabled(self.node is not None)
        enabled = bool(self.node and choices[index][2])
        self.active.setChecked(enabled)
        self.radius.setEnabled(enabled)
        self.friction.setEnabled(enabled)
        self.contact.setEnabled(enabled)
        self.contact.setChecked(bool(self.node and cmds.getAttr(self.node+".selfContact")))
        editable = bool(enabled and uid and self.controller.phase != "capture")
        try:
            pair = solver_options.find(cloth, self.node) if uid and self.node else None
        except RuntimeError as exc:
            pair, editable = None, False
            self.note.setText(str(exc))
            self.note.show()
        self.pair.setEnabled(editable)
        self.pair.setChecked(bool(pair))
        self.pair_value.setEnabled(bool(editable and pair))
        if uid and self.node:
            source = pair+".pairFriction" if pair else self.node+".friction"
            populate(self.pair_value, cmds.getAttr(source), changed or force or not pair)
        else:
            self.pair_value.clear()
        if not self.node:
            self.radius.clear()
            self.friction.clear()
            if choices:
                self.note.setText(tr("请在列表中选择碰撞体。"))
                self.note.show()
            return
        for widget, attr in ((self.radius, "radiusMm"),(self.friction,"friction")):
            populate(widget,cmds.getAttr(self.node+"."+attr),changed or force)
