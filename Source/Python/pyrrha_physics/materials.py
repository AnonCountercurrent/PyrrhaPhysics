"""Physical material assignments. Scene nodes own all live values."""
from maya import cmds, mel
from PySide2 import QtWidgets

from . import scene
from .appearance import role, section
from .widgets import button, combo, description, row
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
        layout.addLayout(row(self.apply, self.edit))
        self.save = button("另存为…", self.save_as)
        self.save.setToolTip("将当前衣件的材质另存为场景节点，保持已有引用。")
        self.separate = button("仅此件独立", self.duplicate)
        self.separate.setToolTip("复制当前衣件使用的物理材质，只替换这一件的引用。")
        layout.addLayout(row(self.save, self.separate))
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
        if valid:
            self.info.setText(summary(properties(node)))
            names = users(node)
            self.usage.setText(tr("影响 {} 件布料\n{}").format(len(names), "、".join(names)).rstrip())
        else:
            self.info.clear()
            self.usage.clear()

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
