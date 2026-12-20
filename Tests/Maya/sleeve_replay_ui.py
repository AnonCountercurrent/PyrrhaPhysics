"""Isolated Maya VP2 sequence replay and endpoint lighting checks."""
import json
import os
from struct import iter_unpack

from maya import cmds
from maya.api import OpenMaya as om

from hem_preview import render
from lighting import panel, material, capture
from sleeve_basis import load_pair, checked, require
from sleeve_preview import aim
from sleeve_replay import RECEIVER, images, check_frame
from sleeve_rig import surface
from sleeve_shading import views


COLOR = (.8, .8, .8)


def high_mesh(project, item):
    source = project/"data"/"pyrrha"/"bakes"/item["snapshot"]
    meta = json.loads(checked(source/"snapshot.json", item["metadata"]))
    rest = checked(source/"layout.bin", meta["layoutSha256"])
    raw = checked(source/"poses.bin", item["sample"])
    n, faces = meta["source"]["vertices"], meta["source"]["triangles"]
    require((n, faces) == (80806, 160720), "Wrong high reference")
    ids = [k for k, in iter_unpack("<I", rest[n*12:n*12+faces*12])]
    points = [om.MPoint(x*100, y*100, z*100) for x, y, z in iter_unpack("<3d", raw[4:4+24*n])]
    mesh = om.MFnMesh()
    mesh.create(points, [3]*faces, ids)
    name = cmds.rename(cmds.listRelatives(mesh.fullPathName(), parent=True)[0], "PhysicalReference")
    # Use the actual source face normals where the reconstructed smooth fans agree.
    mesh = surface(name)
    offset = 4+24*n
    normals = list(iter_unpack("<3f", raw[offset:offset+faces*36]))
    _, corners = mesh.getNormalIds()
    require(len(corners) == len(normals), "Missing high corners")
    slots = [None]*mesh.numNormals
    for i, k in enumerate(corners):
        if slots[k] is None:
            slots[k] = normals[i]
        elif slots[k] != normals[i]:
            raise ValueError("High reference contains split normals")
    mesh.setNormals(om.MFloatVectorArray([om.MFloatVector(*v) for v in slots]), om.MSpace.kObject)
    mesh.updateSurface()
    data = surface(name).getNormals(om.MSpace.kWorld)
    error = max(abs(v[j]-data[k][j]) for k, v in enumerate(slots) for j in range(3))
    require(error < .00001, "Invalid high normal transfer")
    cmds.setAttr(name+".visibility", False)
    return name, error


def assign(obj, group):
    cmds.sets(obj, edit=True, forceElement=group)
    cmds.select(clear=True)


def checks(root, log):
    project = root.parents[1]
    stem = os.environ["PYRRHA_GUI_DEMO"]
    receipt = os.environ["PYRRHA_GUI_RECEIPT"]
    manifest = project/"data"/stem/"replay.json"
    meta = json.loads(checked(manifest, receipt))
    folder, doc = load_pair(project, meta["pair"], meta["pairSha256"])
    paths = images(project, doc)
    scene = project/meta["scene"]
    checked(scene, meta["sceneSha256"])
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    view, cam, light = panel("PreviewProof", 95, (0, 116, 0))
    yield 500
    aim(cam, (0, 116, 0), (-6, 15, 0), 205)
    cmds.setAttr(light+".rotate", 8, 69, 0)
    base = root/"preview"
    base.mkdir()
    report = dict(stem=stem, receipt=receipt, width=view.portWidth(), height=view.portHeight(),
                  cycle=doc["cycle"], apex=doc["apex"], files={}, errors={}, endpoints={},
                  view=cmds.colorManagementPrefs(query=True, viewTransformName=True))

    def frame(k):
        row = doc["rows"][k-1]
        report["errors"][k] = check_frame(project, folder, row, meta["layout"], paths[k])

    def snap(name):
        report["files"][name] = capture(view, base/(name+".png"))

    original = "SleeveDetailSG"
    cmds.setAttr("SleeveDetail.color", *COLOR)
    cmds.setAttr(RECEIVER+".visibility", False)
    yield 180
    snap("empty")
    cmds.setAttr(RECEIVER+".visibility", True)
    neutral = material("NeutralImage", paths[1])
    plain = material("NoImage")
    keys = list(range(1, doc["cycle"]+1))
    for mode, order, group in [("animated", keys, original), ("reverse", keys[::-1], original),
                               ("neutral", keys, neutral), ("plain", keys, plain)]:
        assign(RECEIVER, group)
        yield 230
        for k in order:
            frame(k)
            yield 65
            snap("%s-%02d" % (mode, k))
        log("Captured "+mode)
    for k in (1, 4, 7, 10, 13, 16, 19, 22, 25):
        frame(k)
        assign(RECEIVER, material("Frozen%02d" % k, paths[k]))
        yield 240
        snap("static-%02d" % k)
    for k in (7, 1, 13, 22, 4, 19, 25):
        frame(k)
        assign(RECEIVER, original)
        yield 140
        snap("seek-%02d" % k)
    log("Captured standalone and seek checks")
    for name in ("Flex120", "Raise", "Turn"):
        item = doc["endpoints"][name]
        frame(item["frame"])
        reference = project/item["normal"]
        checked(reference, item["normalSha256"])
        baked = material("Endpoint"+name, reference)
        high, error = high_mesh(project, item)
        assign(high, plain)
        cameras = views(name)
        lights = dict(front=(-22, -36, 0), grazing=(8, 69, 0))
        report["endpoints"][name] = dict(error=error, cameras=cameras, lights=lights)
        for mode, group in [("plain", plain), ("neutral", neutral), ("mixed", original),
                            ("baked", baked), ("high", plain)]:
            cmds.setAttr(high+".visibility", mode == "high")
            cmds.setAttr(RECEIVER+".visibility", mode != "high")
            if mode != "high":
                assign(RECEIVER, group)
            yield 200
            for camera, framing in cameras.items():
                aim(cam, *framing)
                for direction, rotation in lights.items():
                    cmds.setAttr(light+".rotate", *rotation)
                    yield 80
                    snap("-".join((name, camera, direction, mode)))
        cmds.delete(high)
        cmds.setAttr(RECEIVER+".visibility", True)
        log("Captured endpoint "+name)
    assign(RECEIVER, original)
    cmds.setAttr("SleeveDetail.color", .055, .245, .315)
    cmds.setAttr(light+".rotate", -31, -38, 0)
    cmds.setAttr(light+".intensity", 1.12)
    for title, angles, strength in [("Bounce", (6, 65, 0), .52), ("Edge", (-32, 167, 0), 1.2)]:
        shape = cmds.directionalLight(name=title, intensity=strength)
        cmds.setAttr(cmds.listRelatives(shape, parent=True)[0]+".rotate", *angles)
    cmds.ambientLight(intensity=.14, ambientShade=0.)
    cmds.modelEditor("modelPanel4", edit=True, twoSidedLighting=True)
    for attr, value in [("multiSampleEnable", 1), ("multiSampleCount", 4), ("ssaoEnable", 1),
                        ("ssaoRadius", 2.), ("ssaoAmount", 1.4)]:
        cmds.setAttr("hardwareRenderingGlobals."+attr, value)
    cmds.displayRGBColor("background", .145, .165, .195)
    dest = project/"images"/root.name
    dest.mkdir()
    for k in [1, 7, doc["apex"], doc["endpoints"]["Flex120"]["frame"]]:
        frame(k)
        aim(cam, (0, 116, 0), (-5, 14, 0), 204)
        yield 250
        render(view, dest/("pose-%02d.png" % k), 640)
    checked(scene, meta["sceneSha256"])
    with (base/"measure.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    log("Saved "+str(len(report["files"]))+" raw VP2 images")
