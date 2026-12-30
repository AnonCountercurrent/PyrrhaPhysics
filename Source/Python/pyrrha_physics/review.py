"""A transient VP2 view of the mounted recording. No scene nodes or material edits."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import paint, scene
from .widgets import button, combo, description, row
from .i18n import tr

CONTEXT = "pyrContactReview"


def active():
    return not cmds.about(batch=True) and cmds.currentCtx() == CONTEXT


def stop(*_):
    if active():
        cmds.setToolTo("selectSuperContext")


def status():
    if not active():
        return "off"
    return cmds.pyrContactContext(CONTEXT, query=True, status=True)


def collider_for(identity):
    matches = cmds.ls(identity, type="pyrCollider", long=True) or []
    if len(matches) == 1 and cmds.ls(matches[0], uuid=True)[0] == identity:
        return matches[0]
    return None


def recorded_label(identity):
    return tr("已录制 · ") + identity[:8]


def name_for(identity):
    return collider_for(identity) or recorded_label(identity)


class ContactReview(QtWidgets.QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.key = None
        self.bodies = []
        self.available = False
        self.details = QtWidgets.QWidget()
        content = QtWidgets.QVBoxLayout(self.details)
        content.setContentsMargins(0, 0, 0, 0)
        self.body = combo()
        self.mode = combo()
        self.mode.addItems(["目标与代理", "仅动画目标", "仅解算代理"])
        self.mode.setToolTip("双显时每条边分两段，粉色为录制的动画目标，青色为解算代理。")
        self.peak = QtWidgets.QCheckBox("仅最大值")
        self.peak.setToolTip("只绘制偏差最大顶点的黄线和标记。")
        self.scale = combo()
        self.scale.setMinimumContentsLength(5)
        self.scale.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.scale.setMinimumWidth(74)
        for factor in (0, 1, 10, 100, 500, 1000):
            self.scale.addItem("", factor)
        self.scale.setToolTip("从目标向代理方向放大偏差线。两个线框始终使用真实位置。")
        self.legend = QtWidgets.QLabel()
        self.legend.setWordWrap(True)
        self.detail = description()
        content.addWidget(self.legend)
        content.addWidget(self.body)
        content.addWidget(self.mode)
        content.addLayout(row(self.scale, self.peak))
        content.addWidget(self.detail)
        self.switch = button("在视口查看碰撞体", self.toggle)
        self.note = description()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.addWidget(self.switch)
        layout.addWidget(self.details)
        layout.addWidget(self.note)
        for widget in (self.body, self.mode, self.scale):
            widget.currentIndexChanged.connect(self.edit)
        self.peak.toggled.connect(self.edit)
        self.peak.setEnabled(False)
        self.hide()

    def translate_controls(self):
        for i in range(self.scale.count()):
            factor = self.scale.itemData(i)
            self.scale.setItemText(i, tr("黄线 × {}").format(factor) if factor else tr("隐藏偏差线"))
        self.legend.setText(
            '<span style="color:#ff89ce">━ {}</span>　<span style="color:#51effa">━ {}</span>'.format(
                tr("录制目标"), tr("解算代理")))

    def bind(self, cloth, doc, label):
        """Only accept metadata already matched against the mounted job and cloth."""
        doc = doc or {}
        fields = doc.get("physics")
        bodies = fields.get("colliders") if isinstance(fields, dict) else None
        if not isinstance(bodies, list):
            bodies = []
        valid = all(isinstance(b, dict) and isinstance(b.get("id"), str)
                    and isinstance(b.get("radius"), (float, int))
                    and isinstance(b.get("friction", 0.35), (float, int))
                    and isinstance(b.get("selfContact", True), bool)
                    and isinstance(b.get("vertexCount"), int) for b in bodies)
        attachment = doc.get("contactSurfaces")
        available = bool(bodies and valid and isinstance(attachment, dict)
                         and attachment.get("schemaVersion") == 1
                         and attachment.get("path") == "output/contact.bin")
        key = (cloth, doc.get("clothId"), doc.get("jobId"), scene.project(), available)
        if key != self.key:
            stop()
            self.key = key
            self.problem = ""
        self.available = available
        self.bodies = bodies if valid else []
        self.setVisible(bool(bodies))
        self.title = label
        self.rename()
        self.sync()

    def rename(self):
        names = [name_for(b["id"]) for b in self.bodies]
        if [self.body.itemText(i) for i in range(self.body.count())] == names:
            return
        index = self.body.currentIndex()
        block = QtCore.QSignalBlocker(self.body)
        self.body.clear()
        for i, name in enumerate(names):
            self.body.addItem(name)
            self.body.setItemData(i, self.bodies[i]["id"], QtCore.Qt.ToolTipRole)
        if names:
            self.body.setCurrentIndex(min(len(names)-1, max(0, index)))
        del block

    def toggle(self):
        if active():
            stop()
            self.sync()
        else:
            self.start()

    def edit(self, *_):
        self.peak.setEnabled(bool(self.scale.currentData()))
        if active():
            self.start()

    def start(self):
        try:
            if not self.available or self.controller.active or self.key[0] != scene.current():
                raise RuntimeError("Refresh the active cloth and mounted version.")
            paint.stop()
            if not cmds.contextInfo(CONTEXT, exists=True):
                cmds.pyrContactContext(CONTEXT)
            i = self.body.currentIndex()
            cmds.pyrContactContext(CONTEXT, edit=True, cloth=self.key[0], jobId=self.key[2],
                                   colliderId=self.bodies[i]["id"], bodyIndex=i,
                                   mode=self.mode.currentIndex(), errorScale=float(self.scale.currentData()),
                                   peakOnly=self.peak.isChecked())
            if not active():
                cmds.setToolTo(CONTEXT)
            self.problem = ""
            self.sync()
        except (RuntimeError, TypeError) as exc:
            stop()
            self.problem = str(exc)
            self.sync()

    def sync(self):
        if not self.key:
            return
        cache = scene.cache_for(self.key[0]) if self.available and self.key[0] and cmds.objExists(self.key[0]) else None
        enabled = bool(cache and cmds.getAttr(cache + ".enabled"))
        if active() and (not enabled or self.controller.active):
            stop()
        state = status().split("|")
        if state[0] == "changed":
            stop()
        live = active()
        self.switch.setEnabled(enabled and not self.controller.active)
        self.switch.setText((tr("结束查看 · Q") if live else tr("查看碰撞体")) + "  ·  " + self.title)
        self.details.setVisible(live)
        self.note.setToolTip("")
        if not self.available:
            message = tr("此版没有可用的碰撞表面记录。重新解算可生成新记录。")
        elif not enabled:
            message = tr("切到缓存后可查看已录制的碰撞体。")
        elif live:
            self.rename()
            body = self.bodies[self.body.currentIndex()]
            details = tr("{} 点 · 接触半径 {:g} mm · 摩擦 {:g}").format(
                body["vertexCount"], 1000*body["radius"], body.get("friction", 0.35))
            if not body.get("selfContact", True):
                details += "\n" + tr("此版关闭了该碰撞体的自身碰撞。")
            self.detail.setText(details)
            if state[0] == "ok":
                message = tr("帧 {} · 最大偏差 {:.6g} mm\n顶点 {} · 目标取自解算时的动画").format(
                    state[1], float(state[2]), state[3])
            else:
                message = {
                    "fraction": tr("请移到整数帧查看碰撞记录。"),
                    "range": tr("请移到当前缓存范围内。"),
                    "input": tr("布料已回退到输入，请先检查当前缓存。"),
                }.get(state[0], tr("此帧记录缺失或损坏，请换帧检查或重新解算。"))
        elif getattr(self, "problem", ""):
            message = tr("无法打开碰撞记录，请刷新版本或检查附件。")
            self.note.setToolTip(self.problem)
        else:
            message = ""
        self.note.setVisible(bool(message))
        self.note.setText(message)
