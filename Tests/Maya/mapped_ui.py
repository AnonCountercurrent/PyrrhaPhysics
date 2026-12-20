"""Exercise the saved sequence in VP2 without changing its material or scene on disk."""
import json
import os

from maya import cmds, OpenMayaUI as ui

from clip_preview_test import layout, status
from lighting import capture
from sleeve_basis import checked, require


def opened(root):
    from pyrrha_physics import map_material, map_meta
    project = root.parents[1].resolve()
    stem = os.environ["PYRRHA_GUI_DEMO"]
    stamp = os.environ["PYRRHA_GUI_RECEIPT"]
    evidence = json.loads(checked(project/"data"/stem/"applied.json", stamp))
    scene = project/evidence["scene"]
    checked(scene, evidence["sceneSha256"])
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    mat = evidence["material"]
    ref = map_meta.Ref(project, mat["id"], mat["batchSha256"])
    ref.check()
    package = json.loads(checked(ref.folder/"motion.json", ref.stamp))
    doc = package["review"]
    require(cmds.currentUnit(q=True, time=True) == "ntsc" and doc["fps"] == 30 and
            int(cmds.playbackOptions(q=True, minTime=True)) == doc["firstFrame"] == 24 and
            int(cmds.playbackOptions(q=True, maxTime=True)) == doc["lastFrame"] == 143 and
            cmds.playbackOptions(q=True, by=True) == 1 and cmds.currentTime(q=True) == 55,
            "Unexpected time slider")
    require(map_material.attached(mat["reader"]) == mat["group"], "Missing motion group")
    require(set(cmds.ls(visible=True, type="mesh", long=True, noIntermediate=True)) ==
            {mat["shape"], "|Body|BodyShape"}, "Visible duplicate or missing mesh")
    require(cmds.ls(doc["source"]["shapeId"], long=True) == [evidence["proof"]["source"]] and
            cmds.ls(doc["previewId"], long=True) == [mat["shape"]], "Wrong scene nodes")
    require(package["id"] == ref.id and len(package["frames"]) == 120, "Wrong sequence")
    return project, evidence, ref, package


def sample(evidence, ref, package, time):
    from pyrrha_physics import map_material
    cmds.currentTime(time, update=True)
    status(evidence["preview"], "clip")
    mat = evidence["material"]
    result = map_material._verify(mat, ref, package["review"])
    number = result["fileFrame"]
    row = package["frames"][number-1]
    normal = row["normal"]
    require(number == int(time)-23 == row["fileFrame"] and row["frame"] == int(time)
            and normal["path"] == "normal.%04d.png" % number, "Time mismatch")
    checked(ref.folder/normal["path"], normal["sha256"])
    topology, groups, uv = layout(mat["shape"])
    require(set(groups) == {mat["group"]} and len(topology) == len(uv["map1"][0]) == 9840 and
            len(uv["map1"][1][0]) == 1811, "Incomplete assignment")
    return normal["path"]


def checks(root, log):
    project, evidence, ref, package = opened(root)
    from pyrrha_physics import manager
    dock = manager.show()
    dock.tabs.setCurrentIndex(dock.CACHE)
    yield 430
    target = "modelPanel4"
    cmds.modelPanel(target, edit=True, camera="persp")
    cmds.modelEditor(target, edit=True, rendererName="vp2Renderer", displayTextures=True,
                     displayAppearance="smoothShaded", displayLights="default", grid=False,
                     selectionHiliteDisplay=False, joints=False, twoSidedLighting=True)
    view = ui.M3dView()
    ui.M3dView.getM3dViewFromModelPanel(target, view)
    yield 650
    out = project/"images"/root.name
    out.mkdir()
    report = dict(stem=os.environ["PYRRHA_GUI_DEMO"], receipt=os.environ["PYRRHA_GUI_RECEIPT"],
                  width=view.portWidth(), height=view.portHeight(), frames={})
    for name, pitch, yaw, factor in (("normal", -16, 37, 1.18), ("near", -16, 37, 1.18),
                                    ("again", -16, 37, 1.18), ("front", -9, 19, 1.23),
                                    ("motion", -9, 19, .94)):
        cmds.setAttr("persp.rotate", pitch, yaw, 0)
        cmds.viewFit("persp", all=True, animate=False, fitFactor=factor)
        cmds.setAttr("persp.nearClipPlane", 4. if name == "near" else .1)
        log("Camera {} {} {} {}".format(name, cmds.getAttr("persp.translate"),
                                           cmds.getAttr("persp.centerOfInterest"),
                                           cmds.getAttr("persp.nearClipPlane")))
        times = [55, 54, 55] if name != "motion" else [55, 24, 35, 45.375, 54, 55, 58, 143, 54.5, 35, 24, 55]
        for i, t in enumerate(times):
            texture = sample(evidence, ref, package, t)
            yield 180
            key = "{}-{:02d}".format(name, i)
            raw = capture(view, out/(key+".png"))
            report["frames"][key] = dict(time=t, file=texture, imageSha256=raw,
                                         pitch=pitch, yaw=yaw, factor=factor,
                                         near=cmds.getAttr("persp.nearClipPlane"))
            log("{} {} {} {}".format(key, t, texture, raw[:10]))
    for a, b in ((0, 5), (0, 11), (1, 10), (2, 9)):
        require(report["frames"]["motion-%02d" % a]["imageSha256"] ==
                report["frames"]["motion-%02d" % b]["imageSha256"], "Image changed on seek")
    ref.check()
    checked(project/evidence["scene"], evidence["sceneSha256"])
    with (root/"mapped.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2)
