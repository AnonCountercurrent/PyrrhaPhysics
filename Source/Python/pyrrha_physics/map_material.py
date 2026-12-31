"""Assign a reversible inspection material to just the fitted preview."""
from pathlib import Path
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om
from maya import OpenMaya as legacy, OpenMayaRender as render

from .atlas_meta import require
from .i18n import tr
from .map_report import scene_match


def attached(reader):
    for sg in cmds.listConnections(reader+".message", source=False, type="shadingEngine") or []:
        if cmds.attributeQuery("pyrrhaMapSource", node=sg, exists=True) and cmds.isConnected(
                reader+".message", sg+".pyrrhaMapSource"):
            return sg
    return None


def target(doc):
    require(not cmds.play(q=True, state=True), tr("请先停止播放。"))
    require(cmds.undoInfo(query=True, state=True), tr("请先启用 Maya 撤销。"))
    require(not doc["texture"]["invertGreen"], tr("目前视口材质已标定 +Y，请使用未翻转绿色通道的贴图。"))
    shape, reader = scene_match(doc)
    require(cmds.getAttr(reader+".outValid") and cmds.getAttr(reader+".outStatus") == "clip",
            tr("请在片段范围内选择预览有效的时间。"))
    require(not cmds.referenceQuery(shape, isNodeReferenced=True)
            and not cmds.referenceQuery(reader, isNodeReferenced=True)
            and not cmds.lockNode(shape, query=True, lock=True)[0]
            and not cmds.lockNode(reader, query=True, lock=True)[0], tr("请使用可编辑的本地预览。"))
    require(not attached(reader), tr("此预览已有连续贴图材质。如需重新安装，请先撤销上次安装。"))
    selected = doc["template"]["uvSet"]
    mesh = om.MFnMesh(om.MSelectionList().add(shape).getDagPath(0))
    require(mesh.getUVSetNames().count(selected) == 1, tr("预览找不到唯一的烘焙 UV 集。"))
    indices = _slots(shape)
    if selected in indices:
        return shape, reader, indices[selected]
    # On single-material input, the evaluated mesh may carry more sets
    # than the shape's sparse name plugs. Reuse the original logical slot.
    original = cmds.ls(doc["template"]["shapeId"], long=True, type="mesh")[0]
    index = _slots(original).get(selected)
    require(index is not None and index not in indices.values(), tr("预览的 UV 集索引与原低模冲突。"))
    return shape, reader, index


def _slots(shape):
    names = cmds.polyUVSet(shape, query=True, allUVSets=True) or []
    ids = cmds.polyUVSet(shape, query=True, allUVSetsIndices=True) or []
    require(len(set(names)) == len(names) == len(ids), tr("预览 UV 集索引不完整。"))
    return dict(zip(names, ids))


def resolved(node):
    items = legacy.MSelectionList()
    items.add(node)
    obj = legacy.MObject()
    items.getDependNode(0, obj)
    return render.MRenderUtil.exactFileTextureName(obj)


def _verify(result, ref, doc):
    file, slot = result["file"], result["uvSlot"]
    shape = result["shape"]
    plug = ".uvSet[{}].uvSetName".format(slot)
    links = cmds.uvLink(q=True, texture=file) or []
    require(any(path.endswith(plug) and cmds.ls(path[:-len(plug)], long=True) == [shape]
                for path in links), tr("预览材质未连接到正确的 UV 集。"))
    time = cmds.currentTime(query=True)
    # Maya scene times may land a few ULPs below the expected integer.
    number = int((time-doc["firstFrame"]+1.e-8)//1)+1
    actual = resolved(file)
    image = ref.folder/("normal.%04d.png" % number)
    require(cmds.getAttr(file+".frameExtension") == number and cmds.getAttr(file+".useFrameExtension")
            and cmds.getAttr(file+".colorSpace") == "Raw" and actual and image.samefile(Path(actual)),
            tr("Maya 未解析到当前帧的线性贴图。"))
    require(cmds.getAttr(file+".fileTextureName").replace("\\", "/") == result["relativePath"],
            tr("贴图路径必须相对于当前工程。"))
    require(cmds.getAttr(result["reader"]+".outValid"), tr("安装后预览不可用。"))
    return dict(result, fileFrame=number)


def _attach(shader, ref, doc, shape, reader, index):
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="pyrrhaMotionSG#")
    cmds.setAttr(shader+".color", .055, .245, .315)
    cmds.setAttr(shader+".diffuse", 1.)
    cmds.connectAttr(shader+".outColor", sg+".surfaceShader")
    file = cmds.shadingNode("file", asTexture=True, isColorManaged=True, skipSelect=True,
                            name="pyrrhaMotionRGB#")
    uv = cmds.shadingNode("place2dTexture", asUtility=True, skipSelect=True, name="pyrrhaMotionUV#")
    bump = cmds.shadingNode("bump2d", asUtility=True, skipSelect=True, name="pyrrhaMotionTangent#")
    relative = (ref.folder/"normal.0001.png").relative_to(ref.project).as_posix()
    cmds.setAttr(file+".ignoreColorSpaceFileRules", True)
    # A direct setAttr on an existing image expands its project-relative
    # path on Maya 2022. Keep the portable value in a plain string instead.
    cmds.addAttr(uv, longName="pyrrhaMapPath", dataType="string")
    cmds.setAttr(uv+".pyrrhaMapPath", relative, type="string", lock=True)
    cmds.connectAttr(uv+".pyrrhaMapPath", file+".fileTextureName")
    cmds.setAttr(file+".colorSpace", "Raw", type="string")
    cmds.setAttr(file+".useFrameExtension", True)
    # Connect only after the keys exist. Setting keys on the file directly
    # can leave the first number cached until the next time change.
    curve = cmds.createNode("animCurveTU", name="pyrrhaImageNumber#", skipSelect=True)
    cmds.connectAttr(":time1.outTime", curve+".input")
    for i in range(doc["count"]):
        cmds.setKeyframe(curve, time=doc["firstFrame"]+i, value=i+1,
                         inTangentType="linear", outTangentType="step")
    cmds.connectAttr(curve+".output", file+".frameExtension")
    cmds.connectAttr(uv+".outUV", file+".uvCoord")
    cmds.connectAttr(uv+".outUvFilterSize", file+".uvFilterSize")
    cmds.setAttr(bump+".bumpInterp", 1)
    cmds.setAttr(bump+".bumpDepth", 1.)
    cmds.connectAttr(file+".outAlpha", bump+".bumpValue")
    cmds.connectAttr(bump+".outNormal", shader+".normalCamera")
    cmds.sets(shape, edit=True, forceElement=sg)
    selected = doc["template"]["uvSet"]
    if selected not in _slots(shape):
        # The mesh data already contains this UV set. Expose its name for
        # Maya's uvChooser in the same undo chunk as the assignment.
        cmds.setAttr(shape+".uvSet[{}].uvSetName".format(index), selected, type="string")
    require(_slots(shape).get(selected) == index, tr("预览 UV 集索引有变。"))
    if index:
        cmds.uvLink(make=True, texture=file, uvSet=shape+".uvSet[{}].uvSetName".format(index))
    cmds.addAttr(sg, longName="pyrrhaMapSource", attributeType="message")
    cmds.connectAttr(reader+".message", sg+".pyrrhaMapSource")
    for attr, value in (("pyrrhaMapId", ref.id), ("pyrrhaMapSha256", ref.stamp)):
        cmds.addAttr(sg, longName=attr, dataType="string")
        cmds.setAttr(sg+"."+attr, value, type="string", lock=True)
    result = dict(shape=shape, reader=reader, file=file, shader=shader, bump=bump, placement=uv, curve=curve,
                  uvSlot=index, uvSet=doc["template"]["uvSet"], group=sg, relativePath=relative,
                  id=ref.id, batchSha256=ref.stamp)
    return _verify(result, ref, doc)


def install(ref, doc):
    """Call only after a live comparison and a final pass over the pinned files."""
    ref.check()
    args = target(doc)
    name = "Pyrrha motion material "+uuid4().hex[:8]
    shader = None
    try:
        cmds.undoInfo(openChunk=True, chunkName=name)
        try:
            shader = cmds.shadingNode("lambert", asShader=True, skipSelect=True, name="pyrrhaMotion#")
            return _attach(shader, ref, doc, *args)
        finally:
            cmds.undoInfo(closeChunk=True)
    except Exception as exc:
        # Never undo an unrelated command when the first edit was rejected.
        if shader:
            if cmds.undoInfo(query=True, undoName=True) != name:
                raise RuntimeError(tr("无法确认撤销记录，请检查预览材质。")) from exc
            cmds.undo()
        raise
