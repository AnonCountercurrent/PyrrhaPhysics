"""Read-only support at the solver start. Only explicit selection changes Maya time."""
import json

from maya import cmds
from maya.api import OpenMaya as om

from . import scene
from .i18n import tr
from .locate import node_name, handle


def inspect(cloth, components=False):
    if not cloth:
        raise RuntimeError(tr("请先选择衣件。"))
    options = {"vertexIds": True} if components else {}
    return json.loads(cmds.pyrInspectSupport(cloth=cloth, **options))


def summary(info):
    self_check = info.get("self",{})
    if self_check.get("conflicts"):
        return tr("衣服自身有 {} 对面间距不足，最近余量 {:.5g} mm。请先分开褶层。").format(
            self_check["conflicts"],self_check["marginMm"])
    if not info["clear"]:
        body = min(info["bodies"], key=lambda b:b["marginMm"])
        return tr("{} 起始余量 {:.5g} mm，必须大于 0。请先分开两个表面。").format(
            body["collider"], body["marginMm"])
    if info["unsupported"]:
        return tr("{} / {} 片受力或力矩无法配平。请检查顶点 {} 所在衣片的承托。").format(
            info["unsupported"], info["parts"], info["firstUnsupported"]["vertex"])
    return tr("{} 片可配平 · {} 个候选法向。仍需反求和正向验证。").format(
        info["parts"], sum(b["candidates"] for b in info["bodies"]))


def passed(info):
    return info["clear"] and not info["unsupported"]


def add_components(selection, shape, indices, kind):
    if not indices:
        raise RuntimeError(tr("检查结果已变化，请重新检查。"))
    path = om.MSelectionList().add(shape).getDagPath(0)
    mesh = om.MFnMesh(path)
    count = mesh.numVertices if kind==om.MFn.kMeshVertComponent else mesh.numPolygons
    if min(indices)<0 or max(indices)>=count:
        raise RuntimeError(tr("网格拓扑已改变，请重新检查。"))
    component = om.MFnSingleIndexedComponent()
    token = component.create(kind)
    component.addElements(indices)
    selection.add((path,token))


class Location:
    def __init__(self, info):
        self.info = info
        self.owner = handle(info["cloth"])
        self.output = handle(info["result"])
        self.sources = [handle(b["source"]) for b in info["bodies"]]

    def current(self):
        cloth = node_name(self.owner)
        return bool(cloth and scene.current()==cloth and node_name(self.output)==self.info["result"]
                    and all(node_name(h)==r["source"] for h,r in zip(self.sources,self.info["bodies"])))

    def select(self, kind, index=None):
        if not self.current():
            raise RuntimeError(tr("衣件或碰撞体已变化，请重新检查。"))
        start = self.info["start"]
        if cmds.currentTime(query=True)!=start:
            cmds.currentTime(start)
        if not self.current() or cmds.currentTime(query=True)!=start:
            raise RuntimeError(tr("场景或衣件已变更，请重新检查。"))
        # Do not trust stored indices after time callbacks or shape edits.
        # Recompute on the visible frame and only use the fresh components.
        data = inspect(node_name(self.owner),True)
        candidates = [r.pop("candidateVertices",[]) for r in data["bodies"]]
        unsupported = data.pop("unsupportedVertices",[])
        if data!=self.info:
            raise RuntimeError(tr("检查结果已变化，请重新检查。"))
        selected = om.MSelectionList()
        if kind=="self":
            pair = data["self"]
            add_components(selected,data["result"],[pair["firstFace"],pair["secondFace"]],
                           om.MFn.kMeshPolygonComponent)
        elif kind=="faces":
            body = data["bodies"][index]
            add_components(selected,data["result"],[body["clothFace"]],om.MFn.kMeshPolygonComponent)
            add_components(selected,body["source"],[body["colliderFace"]],om.MFn.kMeshPolygonComponent)
        else:
            ids = unsupported if kind=="unsupported" else candidates[index]
            add_components(selected,data["result"],ids,om.MFn.kMeshVertComponent)
        om.MGlobal.selectCommand(selected,om.MGlobal.kReplaceList)
