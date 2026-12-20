"""Use the saved fitted sleeve with its sequence and independently loaded controls."""
from hashlib import sha256
import json
import os
from pathlib import Path

from maya import cmds

from clip_preview_test import error_mm, expected, read_samples, status
from lighting import panel, capture, material
from mapped_ui import opened, sample
from redraw import stable
from sleeve_basis import checked, require
from sleeve_comparison_ui import checked_shader
from sleeve_preview import aim


SHOTS = (24, 35, 45, 54, 54.5, 55, 55.5, 58, 143)
LIGHTS = dict(front=(-22, -36, 0), grazing=(8, 69, 0))


def label(t):
    return ("%g" % t).replace(".", "p")


def transform(shape):
    return cmds.listRelatives(shape, parent=True, fullPath=True)[0]


def check_clip(doc, source):
    cloth, = cmds.ls(source["clothId"])
    data = json.loads(cmds.pyrCheckFitClip(checkOnly=True, midpoints=True, cloth=cloth,
                                           target="Knit", clipId=doc["clipId"],
                                           manifestHash=doc["clipSha256"]))
    require(data["sceneChecked"] and data["integerFrames"] == 120 and data["job"] == source["jobId"]
            and data["completed"] == 953 and data["midpoints"]["samples"] == 952, "Wrong motion")
    return data


def checks(root, log):
    from pyrrha_physics import map_material
    suite = os.environ["PYRRHA_GUI_SUITE"]
    long_run = suite != "MotionShade"
    project, proof, ref, package = opened(root)
    doc = package["review"]
    mat = proof["material"]
    low, high = mat["shape"], proof["proof"]["source"]
    source = doc["source"]
    cache, = cmds.ls(source["cacheId"])
    clip = project/"data"/"pyrrha"/"fitClips"/doc["clipId"]
    header = json.loads(checked(clip/"clip.json", doc["clipSha256"]))
    require(header["source"] == source, "Unexpected high mesh source")
    samples = read_samples(clip)
    files = {}
    for row in package["frames"]:
        spec = row["normal"]
        path = ref.folder/spec["path"]
        checked(path, spec["sha256"])
        files[row["frame"]] = path
    require(list(files) == list(range(24, 144)), "Unexpected frame list")

    out = project/"images"/root.name
    out.mkdir()
    cmds.setAttr("Body.visibility", False)
    cmds.setAttr(mat["shader"]+".color", .8, .8, .8)
    require(cmds.getAttr(mat["shader"]+".diffuse") == 1 and
            cmds.getAttr(mat["bump"]+".bumpInterp") == 1, "Wrong preview shading")

    view, cam, sun = panel("MotionTest", 90, (0, 116, 0))
    elbow = cmds.xform("Left_Elbow", query=True, translation=True, worldSpace=True)
    cameras = dict(front=((0, 116, 0), (-3, 6, 0), 204),
                   elbow=(elbow, (-43, -32, 0), 64), inner=(elbow, (31, 28, 0), 64))
    poses = [("elbow", "grazing")] if long_run else [(k, d) for k in cameras for d in LIGHTS]
    modes = ("sequence", "single", "neighbor") if long_run else (
        "sequence", "single", "neighbor", "plain", "high")
    times = list(range(24, 144)) if long_run else list(SHOTS)
    info = dict(version=1, suite=os.environ["PYRRHA_GUI_SUITE"], stem=os.environ["PYRRHA_GUI_DEMO"],
                receipt=os.environ["PYRRHA_GUI_RECEIPT"], sceneSha256=proof["sceneSha256"],
                motion=ref.id, stamp=ref.stamp, clip=doc["clipId"], source=source,
                width=view.portWidth(), height=view.portHeight(), cameras=cameras, lights=LIGHTS,
                poses=poses, modes=modes, times=times, files={}, samples={},
                view=cmds.colorManagementPrefs(query=True, viewTransformName=True))
    log("Ready {} {}x{} {}".format(elbow, info["width"], info["height"], info["view"]))

    def save(name):
        require(name not in info["files"] and (view.portWidth(), view.portHeight()) ==
                (info["width"], info["height"]), "Changed viewport or repeated output")
        info["files"][name] = capture(view, out/(name+".png"))

    def settled(name):
        yield from stable(view, out, info, name, log)

    def position(camera, light):
        aim(cam, *cameras[camera])
        cmds.setAttr(sun+".rotate", *LIGHTS[light])

    def visible(obj, sg):
        require(cmds.ls(visible=True, type="mesh", long=True, noIntermediate=True) == [obj]
                and cmds.sets(obj, isMember=sg), "Unexpected draw list "+obj)

    def verify(t):
        status(proof["preview"], "clip")
        require(abs(t-cmds.currentTime(q=True)) < 1.e-7 and
                cmds.getAttr(cache+".outStatus") == "cache", "Wrong time or source")
        mm = error_mm(low, expected(samples, t))
        require(mm < .001, "Changed receiver at "+str(t))
        return mm

    position("elbow", "grazing")
    yield 520
    require(Path(map_material.resolved(mat["file"])).samefile(files[55]), "Initial file")
    visible(low, mat["group"])
    save("cold")
    yield 450
    save("still")
    cmds.setAttr(transform(low)+".visibility", False)
    yield 100
    save("empty")
    cmds.setAttr(transform(low)+".visibility", True)
    yield 180
    save("shown")
    plain = material("MotionControl")
    frozen = {}
    cmds.select(clear=True)

    def texture(frame):
        if suite in ("MotionNode", "MotionNumber"):
            name = "Manual"
            node = name+"RGB"
            numbered = suite == "MotionNumber"
            if name not in frozen:
                frozen[name] = checked_shader(project, name, files[24])
                if numbered:
                    cmds.setAttr(node+".useFrameExtension", True)
            if numbered:
                cmds.setAttr(node+".frameExtension", frame-23)
            else:
                cmds.setAttr(node+".fileTextureName", files[frame].as_posix(), type="string")
            require(cmds.getAttr(node+".useFrameExtension") == numbered and
                    cmds.getAttr(node+".colorSpace") == "Raw" and
                    not cmds.connectionInfo(node+".frameExtension", isDestination=True) and
                    not cmds.connectionInfo(node+".fileTextureName", isDestination=True) and
                    Path(map_material.resolved(node)).samefile(files[frame]), "Wrong manual file")
            return frozen[name]
        name = "CheckFrame%d" % frame
        if frame not in frozen:
            frozen[frame] = checked_shader(project, name, files[frame])
        node = name+"RGB"
        require(not cmds.getAttr(node+".useFrameExtension") and
                Path(map_material.resolved(node)).samefile(files[frame]), "Wrong static file")
        return frozen[frame]

    for mode in modes:
        obj = high if mode == "high" else low
        if mode == "high":
            cmds.setAttr(transform(low)+".visibility", False)
            cmds.setAttr(transform(high)+".visibility", True)
            require(cmds.polyEvaluate(high, vertex=True) == source["vertices"] and
                    cmds.polyEvaluate(high, face=True) == source["triangles"], "Wrong high topology")
        for j, t in enumerate(times):
            frame = int(t)
            group = plain
            if mode == "sequence":
                require(sample(proof, ref, package, t) == files[frame].name, "Wrong sample")
                group = mat["group"]
            else:
                cmds.currentTime(t, update=True)
                if mode == "neighbor":
                    frame += -1 if frame > 24 else 1
                if mode in ("neighbor", "single"):
                    group = texture(frame)
                if not cmds.sets(obj, isMember=group):
                    cmds.sets(obj, edit=True, forceElement=group)
                cmds.select(clear=True)
            mm = verify(t)
            visible(obj, group)
            key = label(t)+"-"+mode
            info["samples"][key] = dict(time=t, errorMm=mm, group=group, image=files[frame].name
                                        if mode in ("sequence", "single", "neighbor") else None)
            for camera, light in poses:
                if not long_run:
                    position(camera, light)
                yield 58
                yield from settled("-".join((label(t), camera, light, mode)))
            if (j+1) % 20 == 0 or j == len(times)-1:
                log("{} at {} of {}".format(mode, t, times[-1]))
        if mode == "sequence":
            position("elbow", "grazing")
            for t in reversed(SHOTS):
                sample(proof, ref, package, t)
                verify(t)
                yield 85
                yield from settled("seek-"+label(t))
            info["audit"] = check_clip(doc, source)
            log("Checked all high and low input samples")
    cmds.setAttr(transform(obj)+".visibility", False)
    yield 120
    save("last")
    ref.check()
    checked(project/proof["scene"], proof["sceneSha256"])
    for row in package["frames"]:
        checked(files[row["frame"]], row["normal"]["sha256"])
    raw = (json.dumps(info, allow_nan=False, indent=2)+"\n").encode()
    with (root/"measure.json").open("xb") as stream:
        stream.write(raw)
    log("Captured {} images {}".format(len(info["files"]), sha256(raw).hexdigest()))
