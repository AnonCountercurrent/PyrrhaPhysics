"""Compare true held-out geometry with a pinned prediction in VP2."""
from hashlib import sha256
import json
import os
from pathlib import Path
from struct import iter_unpack

from maya import cmds, OpenMaya as legacy, OpenMayaRender as render
from maya.api import OpenMaya as om

from fixture import only, output
from lighting import panel, material, capture
from shading import attributes, checked as verify_bake, read, shape, set_mode
from sleeve_basis import checked, load_pair, require, surfaces
from sleeve_correct import close, points
from sleeve_preview import aim
from sleeve_replay import images
from sleeve_rig import read_pose


def comparison(project, stem, key, receipt):
    meta = read(project/"data"/stem/"solve.json")
    proof = read(project/meta["proof"])
    require(proof["evaluationSha256"] == receipt, "Wrong score")
    test = json.loads(checked(project/"data"/proof["evaluation"]/"evaluation.json", receipt))
    frozen = json.loads(checked(project/"data"/proof["experiment"]/"freeze.json", test["freezeSha256"]))
    folder, doc = load_pair(project, Path(frozen["pair"]["file"]).parent.name, frozen["pair"]["sha256"])
    name, = meta["versions"]
    item = meta["versions"][name]
    result = test["results"][name]
    row, = [a for a in doc["rows"] if a["name"] == name]
    source = result["input"]
    require(result["prediction"] == row["geometry"]["pointSha256"] == proof["points"] and
            source["job"] == item["job"] and source["frame"] == meta["end"] and
            source["snapshot"] == proof["source"]["snapshot"], "Changed sample")
    k = row["frame"]
    mixed = images(project, doc)[k]
    base = frozen["training"]["samples"]["Neutral"]
    neutral = project/"data"/"pyrrha"/"bakes"/base["snapshot"]/"textures"/("frame-%d" % base["frame"])/"normal.png"
    checked(neutral, base["maps"]["normal"])
    frame = meta["end"]
    snapshot, desc, direct, batch = verify_bake(project, key, frame, kind="mesh")
    orig = project/"data"/"pyrrha"/"bakes"/source["snapshot"]
    raw = json.loads(checked(orig/"snapshot.json", source["snapshotSha256"]))
    require(raw["source"] == desc["source"] and raw["receiver"] == desc["receiver"] and
            raw["layoutSha256"] == desc["layoutSha256"] == doc["layoutSha256"] and
            desc["frames"] == [frame] and desc["texture"] == raw["texture"], "Changed high source")
    scene = project/item["scene"]
    stamp = sha256(scene.read_bytes()).hexdigest()
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    cmds.currentTime(frame)
    require(cmds.getAttr(only("pyrCache")+".outStatus") == "cache" and
            max(abs(a-b) for a, b in zip(row["angles"], read_pose())) < .00001, "Wrong evaluation")
    low, = cmds.listRelatives(meta["target"], shapes=True, fullPath=True, noIntermediate=True)
    high, = cmds.ls(output(), long=True)
    for part, path in (("source", high), ("receiver", low)):
        require(cmds.ls(path, uuid=True) == [desc[part]["shapeId"]], "Wrong shape")
        cmds.setAttr(cmds.listRelatives(path, parent=True, fullPath=True)[0]+".visibility", True)
    attributes(snapshot, desc, frame, shape(high), shape(low))
    geo = row["geometry"]
    directory = folder/geo["folder"]
    def check_mesh(skin):
        cmds.setAttr(item["corrective"]+".envelope", int(not skin))
        if skin:
            rig = dict(low=dict(name=meta["target"]), body=dict(name="Body"))
            surfaces(checked(directory/"input.bin", geo["inputSha256"]), rig)
        else:
            raw = checked(directory/"points.bin", geo["pointSha256"])
            target = [om.MPoint(100*x, 100*y, 100*z) for x, y, z in iter_unpack("<3f", raw)]
            close(points(meta["target"]), target)
    check_mesh(True)
    check_mesh(False)
    for obj in cmds.ls(type="mesh", noIntermediate=True, long=True):
        if obj not in (high, low):
            cmds.setAttr(obj+".visibility", False)
    info = dict(pose=name, angles=row["angles"], frame=frame, stage=stem, receipt=receipt, source=source,
                prediction=result["prediction"], snapshot=key, batch=batch, sceneSha256=stamp,
                mixed=doc["mixSha256"], complete=test["complete"])
    paths = dict(neutral=neutral, mixed=mixed, direct=direct)
    return info, scene, high, low, paths, check_mesh


def checked_shader(project, name, path):
    shader = material(name, path.relative_to(project))
    node = name+"RGB"
    items = legacy.MSelectionList()
    items.add(node)
    obj = legacy.MObject()
    items.getDependNode(0, obj)
    resolved = render.MRenderUtil.exactFileTextureName(obj)
    require(resolved and Path(resolved).samefile(path) and
            cmds.getAttr(node+".colorSpace") == "Raw" and
            cmds.getAttr(name+"Tangent.bumpInterp") == 1 and
            cmds.isConnected(node+".outAlpha", name+"Tangent.bumpValue") and
            cmds.isConnected(name+"Tangent.outNormal", name+".normalCamera"), "Wrong normal material")
    return shader

def checks(root, log):
    project = root.parents[1]
    variables = ("PYRRHA_GUI_DEMO", "PYRRHA_GUI_SNAPSHOT", "PYRRHA_GUI_RECEIPT")
    info, scene, high, low, paths, check_mesh = comparison(project, *(os.environ[k] for k in variables))
    objects = [high, low]
    plain = material("NeutralGrey")
    groups = {m: checked_shader(project, "Measure"+m, p) for m, p in paths.items()}
    for obj in objects:
        cmds.setAttr(obj+".visibility", False)
    cmds.select(clear=True)
    view, cam, light = panel("Holdout", 90, (0, 116, 0))
    yield 550
    elbow = cmds.xform("Left_Elbow", query=True, translation=True, worldSpace=True)
    cameras = dict(front=((0, 116, 0), (-3, 6, 0), 204),
                   elbow=(elbow, (-43, -32, 0), 64),
                   inner=(elbow, (31, 28, 0), 64))
    lights = dict(front=(-22, -36, 0), grazing=(8, 69, 0))
    folder = root/"comparison"
    folder.mkdir()
    info.update(width=view.portWidth(), height=view.portHeight(), cameras=cameras, lights=lights,
                view=cmds.colorManagementPrefs(query=True, viewTransformName=True), files={},
                textures={k: sha256(p.read_bytes()).hexdigest() for k, p in paths.items()})
    def save(name):
        info["files"][name] = capture(view, folder/(name+".png"))

    save("empty")
    for mode in ("skin", "plain", "neutral", "mixed", "direct", "high"):
        check_mesh(mode == "skin")
        obj = high if mode == "high" else low
        group = groups.get(mode, plain)
        set_mode(objects, obj, group)
        require(cmds.ls(obj, visible=True) and cmds.sets(obj, isMember=group), "Invisible or wrong mesh")
        yield 260
        for camera, framing in cameras.items():
            aim(cam, *framing)
            for direction, angles in lights.items():
                cmds.setAttr(light+".rotate", *angles)
                yield 95
                save("-".join((camera, direction, mode)))
        log("Captured "+mode)
    for obj in objects:
        cmds.setAttr(obj+".visibility", False)
    yield 100
    save("last")
    checked(scene, info["sceneSha256"])
    with (folder/"measure.json").open("x", encoding="utf8") as stream:
        json.dump(info, stream, indent=2, allow_nan=False)
    log("Captured "+info["pose"]+" "+str(elbow)+" comparison")
