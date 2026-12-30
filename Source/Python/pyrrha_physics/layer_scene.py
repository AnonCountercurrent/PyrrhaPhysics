"""Lifetime checks for two garments and selection by verified local face number."""
from maya import cmds
from maya.api import OpenMaya as om

from . import scene
from .locate import handle, node_name
from .watch import InputWatch
from .i18n import tr


def uid(node):
    values = cmds.ls(node, uuid=True) or []
    if len(values) != 1:
        raise ValueError(tr("找不到唯一的衣件。"))
    return values[0]


def label(garment):
    input_shape = cmds.listConnections(garment + ".inMesh", s=True, d=False, shapes=True) or []
    if len(input_shape) == 1:
        parent = cmds.listRelatives(input_shape[0], parent=True) or []
        if len(parent) == 1:
            return "{} · {}".format(parent[0], garment)
    return garment


def short(label, length=26):
    if len(label) <= length:
        return label
    return label[:length-9] + "…" + label[-8:]


class Observation:
    """Invalidate a checked pair on either input edit, independently of the active tab."""
    def __init__(self):
        self.watch = InputWatch()
        self.refs = []
        self.fingerprints = None

    def close(self, *_):
        self.watch.close()
        self.refs = []
        self.fingerprints = None

    def reset(self, garments, fingerprints=None):
        from .manager import scene_nodes
        self.close()
        nodes = scene_nodes(garments[0])
        nodes.update({"peer " + key: value for key, value in scene_nodes(garments[1]).items()
                      if key not in ("Cache", "Output")})
        self.project = scene.project()
        self.colliders = scene.colliders()
        self.refs = [(handle(name), uid(name)) for name in garments]
        self.watch.reset(nodes)
        self.fingerprints = fingerprints

    def current(self):
        try:
            return bool(self.refs and not self.watch.changed and self.project == scene.project()
                        and self.colliders == scene.colliders()
                        and all(node_name(ref) and uid(node_name(ref)) == identity for ref, identity in self.refs))
        except (ValueError, RuntimeError):
            return False


def add_triangle(selection, shape, index, corners):
    path = om.MSelectionList().add(shape).getDagPath(0)
    mesh = om.MFnMesh(path)
    if (not 0 <= index < mesh.numPolygons or len(corners) != 3
            or list(mesh.getPolygonVertices(index)) != list(corners)):
        raise ValueError(tr("显示网格的面序与采集不一致。"))
    fn = om.MFnSingleIndexedComponent()
    component = fn.create(om.MFn.kMeshPolygonComponent)
    fn.addElement(index)
    selection.add((path, component))


def select_start(garments, report, item):
    members = report["members"]
    frame = members[0]["start"]
    if item["member"] is None:
        select_faces(garments, [m["topologyHash"] for m in members],
                     (report["firstFace"], report["secondFace"]), frame)
        return
    cmds.currentTime(frame)
    i = item["member"]
    if i == "self":
        from . import collider_check, layer_capture
        if (layer_capture.inspect(*garments) != report or
                not any(dict(r, member="self", clear=r["state"] != "blocked") == item
                        for r in collider_check.findings(report["colliderSelf"]))):
            raise ValueError(tr("衣件或碰撞体已变化，请重新检查。"))
        collider_check.select(item, frame)
        return
    cloth = scene.validation_info(cmds.pyrValidate(cloth=garments[i]))
    body = item["collider"]
    sources = cmds.listConnections(body + ".inMesh", s=True, d=False, shapes=True) or []
    if (uid(body) != item["colliderId"] or not cmds.getAttr(body + ".enabled") or
            len(sources) != 1 or cmds.ls(sources[0], long=True) != [item["source"]] or
            cloth["clothId"] != members[i]["clothId"] or cloth["topologyHash"] != members[i]["topologyHash"]):
        raise ValueError(tr("衣件或碰撞体已变化，请重新检查。"))
    selection = om.MSelectionList()
    add_triangle(selection, cloth["result"], item["clothFace"], item["clothCorners"])
    add_triangle(selection, item["source"], item["colliderFace"], item["colliderCorners"])
    if abs(cmds.currentTime(q=True) - frame) > 1.e-6:
        raise ValueError(tr("时间已变化，请重试。"))
    om.MGlobal.selectCommand(selection, om.MGlobal.kReplaceList)


def select_faces(garments, expected, faces, frame, group=None):
    names = [uid(g) for g in garments]
    if group:
        require_playback(garments, group)
    cmds.currentTime(frame)
    selection = om.MSelectionList()
    for name, garment, topology, index in zip(names, garments, expected, faces):
        if name != uid(garment):
            raise ValueError(tr("衣件已变化，请重新检查。"))
        info = scene.validation_info(cmds.pyrValidate(cloth=garment))
        if info["topologyHash"] != topology or not 0 <= index < info["triangles"]:
            raise ValueError(tr("当前帧的面序与记录不一致。"))
        source = om.MSelectionList().add(info["source"]).getDagPath(0)
        corners = om.MFnMesh(source).getPolygonVertices(index)
        add_triangle(selection, info["result"], index, corners)
    if abs(cmds.currentTime(q=True) - frame) > 1e-6:
        raise ValueError(tr("时间已变化，请重试。"))
    if group:
        require_playback(garments, group, True)
    om.MGlobal.selectCommand(selection, om.MGlobal.kReplaceList)


def require_playback(garments, group, evaluated=False):
    for garment in garments:
        cache = scene.cache_for(garment)
        if (not cache or cmds.getAttr(cache + ".layerGroup") != group
                or not cmds.getAttr(cache + ".enabled")):
            raise ValueError(tr("请先挂载此联合版本，并让两件都显示缓存。"))
        if evaluated and cmds.getAttr(cache + ".outStatus") != "cache":
            raise ValueError(tr("至少一件已回退到输入，请核对缓存。"))
