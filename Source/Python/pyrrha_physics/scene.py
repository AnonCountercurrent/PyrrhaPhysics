"""Short-lived views of the current scene. Node attributes own all editable values."""
import json
import math
import re
from pathlib import Path

from maya import cmds
from .i18n import tr


_active_id = None


def garments():
    return sorted(cmds.ls(type="pyrCloth", long=True) or [])


def choose(node):
    global _active_id
    if not node or not cmds.objExists(node) or cmds.nodeType(node) != "pyrCloth":
        raise RuntimeError(tr("请选择一件布料。"))
    _active_id = cmds.ls(node, uuid=True)[0]
    return node


def current():
    garments_in_scene = garments()
    if len(garments_in_scene) == 1:
        return garments_in_scene[0]
    if _active_id:
        names = cmds.ls(_active_id, long=True) or []
        if len(names) == 1 and names[0] in garments_in_scene:
            return names[0]
    return None


def material_for(cloth):
    if not cloth:
        return None
    src = cmds.connectionInfo(cloth + ".material", sourceFromDestination=True) or ""
    if not src.endswith(".message"):
        return None
    node = src.rsplit(".", 1)[0]
    return node if cmds.nodeType(node) == "pyrMaterial" else None


def constraints(cloth):
    if not cloth:
        return []
    links = cmds.listConnections(cloth + ".message", type="pyrConstraint",
                                 source=False, destination=True, plugs=True) or []
    return sorted(plug.split(".")[0] for plug in links if plug.endswith(".cloth"))


def stitches(cloth):
    if not cloth or not hasattr(cmds, "pyrCreateStitch"):
        return []
    links = cmds.listConnections(cloth + ".message", type="pyrStitch",
                                 source=False, destination=True) or []
    return sorted(set(links))


def stitch_peers(cloth):
    peers = set()
    for node in stitches(cloth):
        if cmds.getAttr(node + ".enabled"):
            for side in ("clothA", "clothB"):
                peers.update(cmds.listConnections(node + "." + side, type="pyrCloth",
                                                  source=True, destination=False) or [])
    return peers - {cloth}


def target_for(constraint):
    if not constraint:
        return None
    found = cmds.listConnections(constraint + ".targetMatrix", source=True,
                                 destination=False, shapes=True) or []
    if len(found) == 1 and cmds.objectType(found[0], isAType="transform"):
        return cmds.ls(found[0], long=True)[0]
    return None


def cache_for(cloth):
    if not cloth:
        return None
    matches = cmds.listConnections(cloth + ".message", source=False, destination=True, type="pyrCache") or []
    return matches[0] if len(matches) == 1 else None


def validate(physics=False):
    target = current()
    mode = {"physics": True} if physics else {}
    if target:
        mode["cloth"] = target
    return validation_info(cmds.pyrValidate(**mode))


def validation_info(values):
    identity, vertices, triangles, topology, start, end, fps, cloth, source, result = values
    return dict(clothId=identity, vertices=int(vertices), triangles=int(triangles),
                topologyHash=topology, start=int(start), end=int(end), fps=float(fps),
                cloth=cloth, source=source, result=result)


def first(kind):
    found = cmds.ls(type=kind, long=True) or []
    return found[0] if len(found) == 1 else None


def colliders(active_only=False):
    nodes = cmds.ls(type="pyrCollider", long=True) or []
    if active_only:
        nodes = [node for node in nodes if cmds.getAttr(node + ".enabled")]
    return sorted(nodes, key=lambda node: cmds.ls(node, uuid=True)[0])


def guidance(message):
    for condition, action in (
        ("Use a standard Viewport 2.0 panel", tr("请使用未启用其他渲染覆盖的 Viewport 2.0 视口。")),
        ("Show the simulation output", tr("请先显示解算输出网格，并关闭模板显示。")),
        ("Select vertices on this cloth", tr("退出绘制，先选这件布料上的顶点，再启用选区。")),
        ("Mesh topology or weights changed", tr("绘制期间输入已改变，请检查拓扑和权重图后重试。")),
        ("Choose an editable, unlocked", tr("请使用可编辑的本地布料并解锁权重属性。")),
        ("Binding preview changed", tr("布面、权重、缓存或控制器发生变化，请重新检查。")),
        ("valid cached frame", tr("请选择有效的缓存帧，或切回输入动画。")),
        ("Cache output differs", tr("当前布面与磁盘缓存不符，请先核对回放。")),
        ("Mounted cache identity", tr("当前缓存与布料不符，请重新核对版本。")),
        ("Pick one independent target mesh", tr("请选择独立的同拓扑网格。")),
        ("Pick an independent surface mesh", tr("请选择独立三角网格，允许不同拓扑。")),
        ("Surface topology", tr("目标拓扑或绑定数据已变化，请重新拾取表面。")),
        ("Pick the surface again", tr("目标拓扑或绑定数据已变化，请重新拾取表面。")),
        ("Unlock the surface binding", tr("请解锁表面绑定数据并重新拾取目标。")),
        ("Collapsed wrap triangle", tr("请检查目标面的三角形，避免在动画中压扁或折叠到零面积。")),
        ("Invalid surface slide radius", tr("请检查限滑半径和法线偏移。")),
        ("One-sided Hold requires", tr("单向托举需要更新 Pyrrha CUDA 后端。")),
        ("A reference cannot", tr("参考体及其上级只能平移和旋转。请移除缩放、镜像和错切。")),
        ("Surface sliding requires", tr("请更新 Pyrrha CUDA 后端，或将限滑半径设为 0。")),
        ("Goal topology", tr("请检查目标与布料的顶点编号和三角形顺序。")),
        ("Missing constraint target", tr("在约束页选中对应约束，选择控制器后点「使用当前选择」。")),
        ("Target changed", tr("在约束页重新拾取目标，更新绑定偏移。")),
        ("Bind the rest pose first", tr("请回到起始帧，在 Setup（配置）页绑定静止帧。")),
        ("solver start frame", tr("请切到起始帧，在 Setup（配置）页绑定静止帧。")),
        ("Switch playback to input", tr("请先在 Cache（缓存）页切回输入动画。")),
        ("Clear old fixed vertices", tr("网格拓扑已改变，请重新绑定静止帧。如有固定顶点，先在约束页清除。")),
        ("editable cloth with unlocked", tr("请使用本地布料，并解锁需要修改的属性。")),
        ("Select some, but not all", tr("请选择当前布料上的部分顶点。")),
        ("Choose vertices from the corresponding mesh", tr("请只选择当前布料上的顶点。")),
        ("Expected only vertices of", tr("选区包含其他网格，请只选择当前布料上的顶点。")),
        ("Missing fixed vertex array", tr("请在约束页重新设置或清除固定顶点。")),
        ("Contact-only startup", tr("仅接触需要启用碰撞体，并清除固定点、软目标和缝线。")),
        ("stitched garments together", tr("跨布缝线需在运行页联合解算两件布料。")),
        ("Stitching requires", tr("请更新 Pyrrha CUDA 后端，或停用缝线。")),
        ("Stitch ", tr("请检查两侧布料和拓扑，必要时重建缝线。")),
        ("Sag-free startup", tr("无下坠需要固定点或能承托衣服的碰撞体。")),
        ("Joint simulation requires standard", tr("联合解算前，请把两件衣服的起步方式都设为常规。")),
        ("Select a supported cloth initialization", tr("请重新选择起步方式。")),
        ("provide soft targets", tr("请在 Constraints（约束）页固定顶点、设置跟随权重或创建约束。")),
        ("Set the input follow weights", tr("请先在约束页选择跟随输入，为布料顶点设置权重。")),
        ("Follow topology changed", tr("点序已变动，请在约束页清空跟随图并重新设置。")),
        ("Constraint topology changed", tr("点序已变动，请重建对应约束。")),
        ("singular transform", tr("检查目标和上级变换的缩放，避免零缩放。")),
        ("Bending plasticity requires", tr("请更新 Pyrrha CUDA 后端，或将材质的塑性速率设为 0。")),
        ("Invalid bending plasticity", tr("请检查材质的塑性速率、屈服曲率和折角变化上限。")),
        ("material. Assign", tr("请在材质页重新指定物理材质。")),
        ("Triangle indices changed", tr("请检查该帧是否改变了三角索引或点序。")),
    ):
        if condition in message:
            return action + "\n" + message
    return message


def contact_error(message, names):
    from .diagnostics import problem
    return problem(message,names).text


def project():
    return Path(cmds.workspace(query=True, rootDirectory=True))


def read_json(path):
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Manifest too large")
    with path.open(encoding="utf-8") as stream:
        doc = json.load(stream)
    if not isinstance(doc, dict):
        raise ValueError("Expected a JSON object")
    return doc


def result_summary(path, cloth_id):
    return summary_entry(path, cloth_id)[0]


def summary_entry(path, cloth_id):
    doc = read_json(path)
    schema = doc.get("schemaVersion")
    if schema == 7 and doc.get("clothId") == cloth_id:
        from . import layer_result
        try:
            entry = layer_result.record(path, cloth_id)
            return entry.doc, entry
        except layer_result.ERRORS as exc:
            raise ValueError("Invalid joint result") from exc
    if "layers" in doc:
        raise ValueError("Unexpected layer data")
    return validate_summary(path, doc, cloth_id, schema), None


def validate_initialization(doc, fields):
    """Check version 8 support against the same rules as the capture and worker."""
    p = doc["physics"]
    mode = p.get("initialization")
    gravity = p.get("gravityY")
    pins = p.get("fixedWorldVertices")
    colliders = p.get("colliders", [])
    targets = p.get("drives", [])
    n = doc["vertexCount"]
    if (type(p.get("selfContact")) is not bool
            or type(gravity) not in (float, int) or not math.isfinite(gravity)
            or p.get("initialVelocity") != "zero" or p.get("initialState") != "rest"
            or type(p.get("restFrame")) is not int or p["restFrame"] != doc["startFrame"]
            or type(p.get("substeps")) is not int or not 1 <= p["substeps"] <= 128):
        raise ValueError("Invalid startup configuration")
    if (type(n) is not int or not isinstance(pins, list) or len(pins) >= n
            or any(type(v) is not int or not 0 <= v < n or (i and pins[i-1] >= v)
                   for i, v in enumerate(pins))
            or not isinstance(colliders, list) or not isinstance(targets, list)
            or mode not in ("sag-free-v1", "sag-free-v2", "contact-only")
            or (mode == "contact-only" and (pins or targets or p.get("stitches") or not colliders))
            or (mode != "contact-only" and gravity and not (pins or colliders))):
        raise ValueError("Invalid startup support")
    if (fields.get("animatedColliderStrainRate") != 0.
            or isinstance(fields["animatedColliderStrainRate"], bool)
            or type(fields.get("newtonLimit")) is not int or fields["newtonLimit"] != 320
            or ("femPreconditioner" in fields and fields["femPreconditioner"] != "mas")):
        raise ValueError("Invalid initialization metadata")


def validate_summary(path, doc, cloth_id, schema):
    if type(schema) is not int:
        raise ValueError("Invalid result schema")
    backend = "diagnostic.offset" if schema == 1 else ("uipc.cuda" if schema in (2, 3, 4, 5, 6, 8, 10) else None)
    if schema in (5, 6, 8, 10):
        fields = doc["physics"]["solver"]
        if not isinstance(fields, dict) or (schema == 6 and fields.get("femPreconditioner") != "mas"):
            raise ValueError("Invalid solver metadata")
        if "velocityPrediction" in fields and fields["velocityPrediction"] is not True:
            raise ValueError("Invalid velocity prediction setting")
        if schema == 5 and "femPreconditioner" in fields:
            raise ValueError("Unexpected solver metadata")
        if ("secondMaterial" in doc["physics"] or
                fields.get("velocityTolerance") != (.00025 if schema == 10 else .005) or
                (schema == 10 and fields.get("femPreconditioner", "mas") != "mas")):
            raise ValueError("Invalid convergence or material settings")
        if schema == 8 or (schema == 10 and "initialization" in doc["physics"]):
            validate_initialization(doc, fields)
        elif "initialization" in doc["physics"] or "animatedColliderStrainRate" in fields:
            raise ValueError("Unexpected initialization metadata")
        elif "newtonLimit" in fields and (schema not in (5, 6)
                                         or type(fields["newtonLimit"]) is not int
                                         or fields["newtonLimit"] != 320):
            raise ValueError("Invalid Newton limit")
    if (not backend or doc.get("backend") != backend or doc.get("clothId") != cloth_id
            or doc.get("jobId") != path.parent.name):
        raise ValueError("Different result identity")
    start, end, count = doc["startFrame"], doc["endFrame"], doc["vertexCount"]
    frames = end - start + 1
    if frames <= 0 or count < 3:
        raise ValueError("Invalid cache dimensions")
    expected = dict(path="output/positions.bin", type="float32", shape=[frames, count, 3],
                    bytes=frames * count * 12)
    if "subframePositions" in doc:
        from . import subframes
        subframes.validate(path, doc)
    if doc["positions"] != expected:
        raise ValueError("Invalid cache descriptor")
    if (path.parent / expected["path"]).stat().st_size != expected["bytes"]:
        raise ValueError("Incomplete output")
    return doc


def change_range(start, end):
    solver = first("pyrSolver")
    if not solver:
        return
    cmds.undoInfo(openChunk=True, chunkName="Pyrrha frame range")
    try:
        for field, value in (("startFrame", start), ("endFrame", end)):
            address = solver + "." + field
            if cmds.getAttr(address) != value:
                cmds.setAttr(address, value)
    finally:
        cmds.undoInfo(closeChunk=True)
