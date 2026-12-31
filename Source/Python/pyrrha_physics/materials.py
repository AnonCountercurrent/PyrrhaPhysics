"""Physical material assignments. Scene nodes own all live values."""
from maya import cmds, mel
from PySide2 import QtWidgets

from . import environment, scene
from .appearance import role, section
from .widgets import ButtonRow, button, combo, description, fields
from .i18n import tr


# Numeric starting points only. These have not been calibrated to fabric samples.
PRESETS = (
    ("标准", (200, 100000, 100, 1e-5)),
    ("轻薄", (95, 65000, 60, 3e-6)),
    ("硬挺", (320, 180000, 180, 1e-4)),
)


def properties(node):
    return tuple(cmds.getAttr(node + "." + attr) for attr in
                 ("arealDensity", "stretch", "shear", "bending"))


def users(material):
    plugs = cmds.listConnections(material + ".message", type="pyrCloth",
                                 source=False, destination=True, plugs=True) or []
    return sorted(plug.split(".")[0] for plug in plugs if plug.endswith(".material"))


def summary(values):
    return (tr("面密度 {:g} g/m² · 拉伸 {:g} Pa\n剪切 {:g} · 弯曲 {:g} N·m")).format(*values)


class Materials(QtWidgets.QWidget):
    def __init__(self, refresh):
        super().__init__()
        self.refresh_manager = refresh
        self.cloth = self.current = None
        self.snapshot = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = role(description(), "heading")
        layout.addWidget(self.heading)
        layout.addWidget(section("预设 · 仅作起始参数"))
        self.preset = combo()
        self.preset.addItems([name for name, _ in PRESETS])
        layout.addWidget(self.preset)
        self.example = description()
        layout.addWidget(self.example)
        self.preset.currentIndexChanged.connect(self.preview)
        self.preview(0)
        self.create = role(button("从预设新建并应用", self.from_preset), "primary")
        layout.addWidget(self.create)
        layout.addWidget(section("场景中的物理材质"))
        self.list = combo()
        self.list.currentIndexChanged.connect(self.details)
        layout.addWidget(self.list)
        self.info = description()
        layout.addWidget(self.info)
        self.usage = description()
        layout.addWidget(self.usage)
        self.apply = button("应用", self.assign)
        self.edit = button("编辑材质", self.open_editor)
        layout.addLayout(ButtonRow(self.apply, self.edit))
        self.save = button("另存为…", self.save_as)
        self.save.setToolTip("将当前衣件的材质另存为场景节点，保持已有引用。")
        self.separate = button("仅此件独立", self.duplicate)
        self.separate.setToolTip("复制当前衣件使用的物理材质，只替换这一件的引用。")
        layout.addLayout(ButtonRow(self.save, self.separate))
        layout.addWidget(section("弯曲塑性 · 当前列表材质"))
        self.material_id = None
        self.flow = {}
        rows = []
        for attr, label, tip, lo, hi in (
                ("bendPlasticity", "塑性速率 · 1/s", "0 关闭。速率越大，布料越快记住超过屈服曲率的弯折。", 0, 1000),
                ("bendYieldCurvature", "屈服曲率 · 1/m", "越低越容易留下折痕。单位为 rad/m。", 0, 1e6),
                ("bendMaxAngle", "折角变化上限 · °", "限制自然折角相对初始值的正反向变化。", 0.01, 180),
                ("bendFlowSeconds", "塑性时长 · s", "从起始帧算起，超过设定时长（s）后保留自然折角。0 表示全程。", 0, 1e6)):
            edit = environment.field()
            edit.setToolTip(tip)
            edit.editingFinished.connect(lambda a=attr, low=lo, high=hi: self.edit_flow(a, low, high))
            self.flow[attr] = edit
            rows.append((label, edit))
        layout.addLayout(fields(self, *rows))
        self.notice = description()
        self.notice.hide()
        layout.addWidget(self.notice)
        layout.addStretch(1)

    def preview(self, index):
        self.example.setText(summary(PRESETS[index][1]))

    def refresh(self, cloth, current, force=False):
        choices = sorted(cmds.ls(type="pyrMaterial") or [])
        selected = self.list.currentText()
        if cloth != self.cloth or current != self.current or selected not in choices:
            selected = current
        self.cloth, self.current = cloth, current
        valid = bool(current) or bool(cloth and not cmds.getAttr(cloth + ".requiresMaterial")
                                      and not cmds.connectionInfo(cloth + ".material", isDestination=True))
        label = current or (tr("旧版内置参数") if valid else tr("请指定物理材质"))
        signature = (cloth, current, label, choices)
        if signature != self.snapshot or force:
            self.snapshot = signature
            self.notice.hide()
            self.heading.setText("{}  ·  {}".format(cloth, label) if cloth else tr("请创建或选择布料。"))
            self.create.setEnabled(bool(cloth))
            self.save.setEnabled(valid)
            self.separate.setEnabled(valid)
            self.list.blockSignals(True)
            self.list.clear()
            self.list.addItems(choices)
            self.list.setCurrentIndex(max(0, self.list.findText(selected or "")))
            self.list.blockSignals(False)
        self.details()

    def details(self, *_):
        node = self.list.currentText()
        valid = bool(node and cmds.objExists(node))
        self.apply.setEnabled(bool(self.cloth and valid and node != self.current))
        self.edit.setEnabled(valid)
        current = environment.identity(node)
        for attr, edit in self.flow.items():
            edit.setEnabled(valid and cmds.getAttr(node + "." + attr, settable=True))
            if valid:
                environment.populate(edit, cmds.getAttr(node + "." + attr), current != self.material_id)
            else:
                edit.clear()
        self.material_id = current
        if valid:
            self.info.setText(summary(properties(node)))
            names = users(node)
            self.usage.setText(tr("影响 {} 件布料\n{}").format(len(names), "、".join(names)).rstrip())
        else:
            self.info.clear()
            self.usage.clear()

    def edit_flow(self, attr, low, high):
        edit = self.flow[attr]
        if not edit.isModified() or not edit.isEnabled():
            return
        edit.setModified(False)
        self.notice.hide()
        try:
            value = float(edit.text())
            if not low <= value <= high:
                raise ValueError()
            environment.write(self.list.currentText(), self.material_id, attr, value)
        except (ValueError, RuntimeError) as exc:
            message = tr("请填写 {:g} 到 {:g} 之间的数值。").format(low, high)
            self.notice.setText(str(exc) if isinstance(exc, RuntimeError) else message)
            self.notice.show()
            if environment.identity(self.list.currentText()) == self.material_id and self.material_id:
                edit.setText(format(cmds.getAttr(self.list.currentText() + "." + attr), ".12g"))
            return
        self.refresh_manager(force=True)

    def change(self, **flags):
        try:
            if self.cloth != scene.current():
                raise RuntimeError(tr("衣件已变更，请重新选择。"))
            node = cmds.pyrSetMaterial(cloth=self.cloth, **flags)
            self.refresh_manager(force=True)
            self.list.setCurrentText(node)
            self.notice.setText((tr("已另存 · ") if "saveAs" in flags else tr("已应用 · ")) + node)
        except RuntimeError as exc:
            self.notice.setText(str(exc))
        self.notice.show()

    def from_preset(self):
        self.change(values=PRESETS[self.preset.currentIndex()][1])

    def duplicate(self):
        self.change(duplicateMaterial=True)

    def assign(self):
        self.change(useMaterial=self.list.currentText())

    def save_as(self):
        name, ok = QtWidgets.QInputDialog.getText(self, tr("另存物理材质"), tr("场景节点名称"))
        if ok and name.strip():
            self.change(saveAs=name.strip())

    def open_editor(self):
        node = self.list.currentText()
        if node and cmds.objExists(node):
            cmds.select(node, replace=True)
            mel.eval("openAEWindow")
