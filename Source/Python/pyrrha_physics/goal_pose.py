"""Turn a verified simulation pose into an independent, editable Goal target."""
import json
import math

from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import grip, rebind, shape_hold, wrap_scene
from .appearance import role
from .i18n import tr
from .locate import handle, node_name
from .widgets import button, description, fields, row


def source(node, reference=None):
    """Obtain a fresh stamp. The native check verifies the mounted bytes and the DG output."""
    if not node or not cmds.objExists(node) or cmds.nodeType(node) != "pyrConstraint":
        raise ValueError(tr("请选择没有目标的 Goal 通道。"))
    if (cmds.getAttr(node+".constraintType", asString=True) != "Goal"
            or cmds.getAttr(node+".boundTargetId") or any(
                cmds.connectionInfo(node+"."+key, isDestination=True) for key in ("targetMesh", "targetMatrix"))):
        raise ValueError(tr("请选择没有目标的 Goal 通道。"))
    if (cmds.referenceQuery(node, isNodeReferenced=True) or cmds.lockNode(node, q=True, lock=True)[0]
            or any(cmds.getAttr(node+"."+a, lock=True) for a in ("targetMesh", "targetMatrix", "boundTargetId"))):
        raise ValueError(tr("请选择可编辑的本地 Goal，解锁目标属性。"))
    args = [node]
    if reference is not None:
        names = cmds.ls(reference, long=True, allPaths=True) if reference else []
        if len(names or []) != 1 or "." in names[0] or not cmds.objectType(names[0], isAType="transform"):
            raise ValueError(tr("请选择一个参考变换。"))
        args.append(names[0])
    try:
        return json.loads(cmds.pyrGoalPoseSource(*args))
    except RuntimeError as exc:
        if any(token in str(exc) for token in ("rigid", "reference", "independent", "non-instanced")):
            raise ValueError(tr("参考体须独立，取形时不能有缩放、镜像、错切或实例。")) from exc
        raise ValueError(tr("请给 Goal 设置权重，并在有效的模拟缓存整数帧取形。请核对点序、连接和帧率。")) from exc


def _ramp(attr, frame, full, strength):
    for time, value in ((frame, 0.), (full, strength)):
        cmds.setKeyframe(attr, time=time, value=value)
    cmds.keyTangent(attr, edit=True, lock=False)
    cmds.keyTangent(attr, edit=True, inTangentType="linear", outTangentType="linear")
    grip.editable_strength(attr.rsplit(".", 1)[0])
    if (cmds.keyframe(attr, q=True, timeChange=True) != [frame, full]
            or any(abs(cmds.getAttr(attr, time=time)-value) > 1.e-6 for time, value in (
                (frame, 0.), ((frame+full)*.5, strength*.5), (full, strength)))):
        raise RuntimeError(tr("强度关键帧写入失败。"))


def create(node, reference=None, full=None, strength=1., expected=None):
    """Bind a hidden copy. With full=None leave the existing strength channel untouched."""
    sample = source(node, reference)
    if expected is not None and sample != expected:
        raise ValueError(tr("取形帧、缓存或权重已变化。请重新打开取形窗口。"))
    if full is not None:
        if (type(full) is not int or not sample["frame"] < full <= sample["end"]
                or type(strength) not in (int, float) or not 0 < strength <= 1):
            raise ValueError(tr("完全生效帧须晚于取形帧且在缓存内，强度须大于 0 且不超过 1。"))
        attr = grip.editable_strength(node)
        if cmds.connectionInfo(attr, isDestination=True):
            raise ValueError(tr("已有强度输入。取消渐入以保留现有曲线。"))
    mesh = shape_hold.resolve(sample["source"])
    cache = shape_hold.resolve(sample["cache"])
    with shape_hold.transaction():
        copy = shape_hold.detach(mesh, reference, cache)
        transform = wrap_scene.parent(copy)
        cmds.setAttr(transform+".visibility", False)
        cmds.pyrPickTarget(constraint=node, target=transform)
        if full is not None:
            _ramp(attr, sample["frame"], full, strength)
        cmds.select(node, replace=True)
    return transform


class GoalPoseDialog(QtWidgets.QDialog):
    def __init__(self, panel):
        from .probe_dialog import spin
        node = rebind.channel(panel)
        stamp = source(node)
        super().__init__(panel)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("由模拟姿态建立 Goal"))
        self.resize(460, 320)
        self.stamp = stamp
        self.reference = None
        form = QtWidgets.QVBoxLayout(self)
        frame = stamp["frame"]
        title = tr("{} · F{} · 缓存 {} · {} 个有权重点").format(
            node, frame, stamp["job"][:12], stamp["count"])
        form.addWidget(role(description(title), "heading"))
        form.addWidget(description(tr("复制当前模拟低模。衣件随角色移动时，请先选刚性参考体。雕刻后需解算新版本，原缓存与显示修型不变。")))
        self.space = description()
        self.world()
        self.pick_ref = button(tr("取选中参考体"), self.pick)
        form.addWidget(self.space)
        form.addLayout(row(self.pick_ref, button(tr("固定在世界空间"), self.world)))
        self.fade = QtWidgets.QCheckBox(tr("从取形帧的零强度线性渐入"))
        form.addWidget(self.fade)
        end = max(frame+1, stamp["end"])
        self.full = spin(frame+1, end, min(frame+4, end))
        current = cmds.getAttr(node+".strength")
        self.strength = spin(.001, 1., current if math.isfinite(current) and current>0 else 1., 3)
        form.addLayout(fields(self, (tr("完全生效帧"), self.full), (tr("强度"), self.strength)))
        self.fade.toggled.connect(self.full.setEnabled)
        self.fade.toggled.connect(self.strength.setEnabled)
        can_fade = frame < stamp["end"] and cmds.getAttr(node+".strength", settable=True) and not (
            cmds.connectionInfo(node+".strength", isDestination=True))
        self.fade.setEnabled(can_fade)
        self.fade.setChecked(can_fade)
        self.full.setEnabled(can_fade)
        self.strength.setEnabled(can_fade)
        form.addWidget(description(tr("不勾选渐入会保留原强度和关键帧。新目标默认隐藏，用「定位目标」选中后可显示并单独雕刻。")))
        self.status = description()
        form.addWidget(self.status)
        self.apply = role(button(tr("复制并连接 Goal"), self.capture), "primary")
        form.addLayout(row(button(tr("关闭"), self.close), self.apply))

    def world(self):
        self.reference = None
        self.space.setText(tr("参考 · 世界空间"))

    def pick(self):
        selected = cmds.ls(selection=True, long=True) or []
        if len(selected) != 1 or "." in selected[0] or not cmds.objectType(selected[0], isAType="transform"):
            self.status.setText(tr("请选择一个参考变换。"))
            return
        self.reference = handle(selected[0])
        self.space.setText(tr("参考体 · {}").format(selected[0]))
        self.status.clear()

    def capture(self):
        try:
            panel = self.parent()
            node = rebind.channel(panel)
            reference = node_name(self.reference)
            if self.reference is not None and not reference:
                raise ValueError(tr("请选择一个参考变换。"))
            full = self.full.value() if self.fade.isChecked() else None
            target = create(node, reference, full, self.strength.value(), self.stamp)
        except (RuntimeError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.accept()
        panel.refresh_manager(force=True)
        panel.message(tr("已连接隐藏副本 {}。显示并雕刻后，请解算新版本。").format(target))
