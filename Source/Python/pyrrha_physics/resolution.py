"""Local rest-surface checks. Component numbers are only obtained at selection time."""
import json
from maya import cmds
from maya.api import OpenMaya as om

from . import collider_check, scene
from .locate import handle, node_name
from .i18n import tr


def inspect(faces=False):
    cloth = scene.current()
    if not cloth:
        raise RuntimeError(tr("请先选择衣件。"))
    options = {"conflictFaces": True} if faces else {}
    result = cmds.pyrValidate(physics=True, resolution=True, cloth=cloth, **options)
    info = scene.validation_info(result[:-1])
    info.update(json.loads(result[-1]))
    collider_check.validate(info.get("colliderSelf"))
    return info


def summary(info):
    if "minimumMm" not in info:
        return ""
    text = tr("起始帧 {} · 最小三角高 {:.5g} mm · 布厚 {:.5g} mm").format(
        info["start"], info["minimumMm"], info["thicknessMm"])
    if info["count"]:
        text += tr("\n{} 个面过密，最小的是面 {}。请调整局部网格，保留布厚所需的间隙。").format(
            info["count"], info["worst"])
    if info["borderline"]:
        text += tr("\n{} 个面接近临界值，仍需检查建场结果。").format(info["borderline"])
    return text


class Location:
    def __init__(self, info):
        self.cloth = handle(info["cloth"])
        self.source = handle(info["source"])
        self.result = handle(info["result"])
        self.key = self.signature(info)

    @staticmethod
    def signature(info):
        return tuple(info.get(k) for k in ("clothId", "start", "fps", "topologyHash", "thicknessMm",
                                           "count", "minimumMm", "worst"))

    def current(self, faces=False):
        if not node_name(self.cloth) or node_name(self.cloth) != scene.current():
            raise RuntimeError(tr("场景或衣件已变更，请重新检查。"))
        info = inspect(faces)
        if (info["source"] != node_name(self.source) or info["result"] != node_name(self.result)
                or self.signature(info) != self.key or not info["count"]):
            raise RuntimeError(tr("检查结果已变化，请重新检查。"))
        return info

    def select(self):
        info = self.current()
        if cmds.currentTime(query=True) != info["start"]:
            cmds.currentTime(info["start"])
        # Time callbacks can edit the scene. Re-read and check the actual output
        # topology before building a single undoable selection.
        info = self.current(faces=True)
        if cmds.currentTime(query=True) != info["start"]:
            raise RuntimeError(tr("时间已变化，请重新检查。"))
        path = om.MSelectionList().add(info["result"]).getDagPath(0)
        components = om.MFnSingleIndexedComponent()
        data = components.create(om.MFn.kMeshPolygonComponent)
        components.addElements(info["faces"])
        om.MGlobal.selectCommand(om.MSelectionList().add((path, data)), om.MGlobal.kReplaceList)
        return info


class ProxyLocation:
    def __init__(self, info, item):
        self.cloth = handle(info["cloth"])
        self.body = handle(item["collider"])
        self.shape = handle(item["source"])
        self.start = info["start"]
        self.item = item

    def check(self):
        if (not node_name(self.cloth) or node_name(self.cloth) != scene.current()
                or node_name(self.body) != self.item["collider"] or node_name(self.shape) != self.item["source"]):
            raise RuntimeError(tr("衣件或碰撞体已变化，请重新检查。"))
        info = inspect()
        if info["start"] != self.start or self.item not in info["colliderSelf"]:
            raise RuntimeError(tr("检查结果已变化，请重新检查。"))

    def select(self):
        self.check()
        if cmds.currentTime(q=True) != self.start:
            cmds.currentTime(self.start)
        self.check()
        collider_check.select(self.item, self.start)
