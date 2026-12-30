"""Non-destructive local pose previews and explicit per-shot review."""
from contextlib import contextmanager
import json
import math
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om

from . import display_scan as audit, wrap_scene
from .i18n import tr


@contextmanager
def transaction():
    if not cmds.undoInfo(q=True, state=True):
        raise RuntimeError(tr("请先打开撤销。"))
    name = "Pyrrha shape "+uuid4().hex[:8]
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        try:
            yield
        finally:
            cmds.undoInfo(closeChunk=True)
    except Exception:
        if cmds.undoInfo(q=True, undoName=True) == name:
            cmds.undo()
        raise


def resolve(uid):
    names = cmds.ls(uid, long=True) or []
    if len(names) != 1:
        raise RuntimeError(tr("修型对象丢失或已被替换。"))
    return names[0]


def info(node):
    return json.loads(cmds.getAttr(node+".recipe"))


def result(node):
    return wrap_scene.source(node, "resultShape")


def _shade(source, target):
    path = om.MSelectionList().add(source).getDagPath(0)
    groups, indices = om.MFnMesh(path).getConnectedShaders(0)
    for i, node in enumerate(groups):
        faces = [j for j, index in enumerate(indices) if index == i]
        if not faces:
            continue
        items = target if len(faces) == len(indices) else [target+".f[{}]".format(f) for f in faces]
        cmds.sets(items, edit=True, forceElement=om.MFnDependencyNode(node).name())


def sculpt(source, reference):
    """An editable copy of the current shape, detached from animation and caches."""
    return detach(source, reference)


def detach(source, reference, cache=None):
    """Copy a shape or its verified low-resolution cache without its history."""
    shape = audit.shape(source)
    original = wrap_scene.parent(shape)
    if (not cache and not reference) or (reference and not cmds.objectType(reference, isAType="transform")):
        raise ValueError(tr("请选择单一网格和独立的刚性参考体。"))
    # Only the evaluated surface is copied, never the rig or its hidden inputs.
    def world(mesh):
        path = om.MSelectionList().add(mesh).getDagPath(0)
        return om.MFnMesh(path).getPoints(om.MSpace.kWorld)
    src = om.MMatrix(cmds.getAttr(original+".worldMatrix[0]"))
    plug = (cache or shape)+".outMesh"
    if cache:
        data = om.MSelectionList().add(plug).getPlug(0).asMObject()
        points = om.MFnMesh(data).getPoints(om.MSpace.kObject)
        expected = [p*src for p in points]
    else:
        expected = world(shape)
    ref = om.MMatrix(cmds.getAttr(reference+".worldMatrix[0]")) if reference else om.MMatrix()
    label = "PyrrhaGoalPose" if cache else "PyrrhaSculpt"
    parent = {"parent": reference} if reference else {}
    with transaction():
        item = cmds.createNode("transform", name=label+"#", skipSelect=True, **parent)
        name = cmds.ls(item, long=True)[0]
        cmds.setAttr(name+".offsetParentMatrix", list(src*ref.inverse()), type="matrix")
        cmds.createNode("mesh", parent=name, name=label+"Shape#", skipSelect=True)
        duplicate = audit.shape(name)
        cmds.connectAttr(plug, duplicate+".inMesh")
        world(duplicate)
        cmds.disconnectAttr(plug, duplicate+".inMesh")
        _shade(shape, duplicate)
        actual = world(duplicate)
        if len(actual) != len(expected) or any((p-q).length() > .001 for p,q in zip(actual,expected)):
            raise RuntimeError(tr("副本与取形帧不符，已撤销复制。"))
        cmds.select(name, replace=True)
        return audit.shape(name)


def create(source, guide, reference, pick, keep, full, weights, mode="shape"):
    """Freeze one target in reference space. Shape and delta have the same cubic transition."""
    if any(type(f) is not int for f in (pick, keep, full)) or keep >= full or mode not in ("shape", "delta"):
        raise ValueError(tr("请指定整数帧，完全生效帧须晚于保留帧。"))
    source, guide = audit.shape(source), audit.shape(guide)
    if (not cmds.objectType(reference, isAType="transform") or
            not all(math.isfinite(w) and 0 <= w <= 1 for w in weights)):
        raise ValueError(tr("请检查刚性参考体和逐点遮罩。"))
    options = dict(pick=pick, keep=keep, full=full, mode=mode, weights=list(weights))
    plan = json.loads(cmds.pyrCaptureShape(source, guide, reference, json.dumps(options, allow_nan=False)))
    entry = json.loads(plan["recipe"])
    parent = resolve(entry["parent"])
    reg = entry["upstream"]
    with transaction():
        node = cmds.createNode("pyrShapeHold", name="pyrShapeHold#", skipSelect=True)
        group = cmds.createNode("transform", name="PyrrhaPreview#", skipSelect=True)
        shape = cmds.createNode("mesh", name="PyrrhaPreviewShape#", parent=group, skipSelect=True)
        shape = audit.shape(group)
        for field in ("recipe", "checksum"):
            cmds.setAttr(node+"."+field, plan[field], type="string")
        cmds.setAttr(node+".samples", plan["samples"], type="Int32Array")
        plugs = {"inMesh":source+".outMesh", "sourceMatrix":parent+".worldMatrix[0]",
                 "referenceMatrix":reference+".worldMatrix[0]", "inTime":"time1.outTime",
                 "resultShape":shape+".message"}
        if reg:
            cache = resolve(reg["cache"])
            plugs["cacheHash"] = cache+".boundOutputHash"
            plugs["manifest"] = cache+".manifestPath"
            if reg.get("wrap"):
                wrap = resolve(reg["wrap"])
                plugs["wrapKey"] = wrap+".outBindingKey"
                plugs["sourceStatus"] = wrap+".outStatus"
            else:
                plugs["sourceStatus"] = cache+".outStatus"
        for field, address in plugs.items():
            cmds.connectAttr(address, node+"."+field)
        cmds.connectAttr(parent+".worldMatrix[0]", group+".offsetParentMatrix")
        cmds.connectAttr(node+".outMesh", shape+".inMesh")
        for base in ("translate", "rotate", "scale", "shear"):
            cmds.setAttr(group+"."+base, lock=True)
        # A frame outside the mounted range may legitimately be a passthrough.
        status = cmds.getAttr(node+".outStatus", time=pick)
        if status != "hold":
            raise RuntimeError(status)
        _shade(source, shape)
        return node


def source_node(node):
    """The exact original simulation or wrap for a registered preview."""
    data = info(node)["upstream"]
    if "wrap" in data:
        return resolve(data["wrap"])
    if "cache" in data:
        return wrap_scene.source(resolve(data["cache"]), "cloth")
    return None


def review(node, first, last, obstacles=(), gap_mm=1.):
    if type(first) is not int or type(last) is not int:
        raise ValueError(tr("请指定整数帧。"))
    meta = info(node)
    wrap = meta["upstream"].get("wrap")
    report = audit.scan(result(node), first, last, obstacles, resolve(wrap) if wrap else None,
                        resolve(meta["reference"]), gap_mm, self_check=True)
    report["recipe"] = cmds.getAttr(node+".checksum")
    report["hold"] = cmds.ls(node, uuid=True)[0]
    return report


def problems(report):
    for row in report["rows"]:
        final = row["stages"]["final"]
        pair = final.get("nearest", {})
        if row.get("holdState") != "hold":
            yield row["frame"], tr("修型未生效")
        elif final.get("selfPairs", 0):
            yield row["frame"], tr("非邻接面相交")
        elif pair.get("touching") or pair.get("near"):
            yield row["frame"], tr("最终面间距不足")
        elif final.get("turns"):
            yield row["frame"], tr("相邻样本法线突转")
        elif (final.get("locked") or {}).get("mm", 0.) > .01:
            yield row["frame"], tr("零权重点偏移超过 0.01 mm")


def approve(node, report, allow_no_obstacles=False):
    """Confirm only the reviewed whole-frame samples. The exporter verifies them again."""
    opts = report["options"]
    if "region" in opts:
        raise ValueError(tr("确认修型需要检查整个最终面。"))
    if not opts["obstacles"] and not allow_no_obstacles:
        raise ValueError(tr("请指定比较网格，或明确允许未查外部接触。"))
    if not source_node(node):
        raise ValueError(tr("独立网格可预览。序列输出需要已挂载的布料或回绑来源。"))
    start = opts["first"]
    current = review(node, start, start+opts["count"]-1, opts["obstacles"], opts["gapMm"])
    keys = [r["sampleKey"] for r in current["rows"]]
    if (keys != [r["sampleKey"] for r in report["rows"]]
            or any(report[k] != current[k] for k in ("recipe","hold","options","units","identities"))):
        raise RuntimeError(tr("场景或采样已变化，请重新检查。"))
    issue = next(problems(current), None)
    if issue:
        raise ValueError("F{:g} · {}".format(*issue))
    record = dict(version=1, options=opts, node=current["hold"], checksum=current["recipe"],
                  keys=keys, ids=current["identities"], noObstacles=not bool(opts["obstacles"]))
    cmds.setAttr(node+".approval", json.dumps(record, sort_keys=True, allow_nan=False), type="string")
    return len(keys)
