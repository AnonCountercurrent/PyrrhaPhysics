"""Frame-aligned VP2 recordings of a joint garment pair and its independent controls."""
from hashlib import sha256
import json
import os
import re

from maya import cmds

from hem_preview import open_panel, render
from lift_ui import camera
from pressure_solve import stamp


def setup():
    view, cam = open_panel()
    # Screen-space occlusion leaves a dotted fringe in the deep folds.
    cmds.setAttr("hardwareRenderingGlobals.ssaoEnable",False)
    for name, yaw, pitch, intensity, color in (
            ("WarmKey", -48., -31., 1.06, (1., .95, .87)),
            ("CoolFill", 73., 5., .29, (.78, .89, 1.)),
            ("Edge", 151., -31., 1.02, (1., .95, .89))):
        node = cmds.directionalLight(name=name, intensity=intensity, rgb=color)
        parent, = cmds.listRelatives(node, parent=True)
        cmds.setAttr(parent+".rotate", pitch, yaw, 0.)
    cmds.ambientLight(name="Room", intensity=.23, ambientShade=.32)
    cmds.modelEditor("modelPanel4", edit=True, displayLights="all", twoSidedLighting=True, lights=False)
    return view,cam


def capture(root, log, data, item, name, paths, frames, tags, proof):
    from pyrrha_physics import scene
    archive = root.parents[1]/"scenes"/data["id"]
    path = archive/item["scene"]
    assert path.parent == archive and stamp(path) == item["sceneSha256"]
    cmds.file(new=True, force=True)
    cmds.file(path.as_posix(), open=True, force=True)
    yield 260
    view, cam = setup()
    yield 480
    caches = []
    for member, job in zip(data["members"],item["jobs"]):
        cloth = member["cloth"]
        assert cmds.ls(cloth, uuid=True) == [member["clothId"]]
        cache = scene.cache_for(cloth)
        assert cmds.getAttr(cache+".manifestPath") == "cache/pyrrha/{}/result.json".format(job)
        assert (cmds.getAttr(cache+".layerGroup") or "") == item.get("job", "")
        caches.append(cache)
    cmds.select(clear=True)
    configs = dict(front=(17., -6., (0.,113.,3.), 82.), hem=(52., 9., (4.,96.,10.), 42.))
    for tag in tags:
        camera(view, cam, *configs[tag])
        yield 240
        for frame in frames:
            cmds.currentTime(frame)
            assert all(cmds.getAttr(node+".outStatus") == "cache" for node in caches)
            yield 10
            label = "{}-{}-{:03d}.png".format(name,tag,frame)
            target = paths/label
            render(view,target,654)
            proof["images"][label] = stamp(target)
        log("Recorded {} {} x {}".format(name,tag,len(frames)))
    assert stamp(path) == item["sceneSha256"]


def checks(root, log):
    project = root.parents[1]
    stem = os.environ["PYRRHA_GUI_DEMO"]
    receipt = os.environ["PYRRHA_GUI_RECEIPT"]
    assert re.fullmatch("(Tunic|PressPair)_[a-f0-9]{12}", stem)
    source = project/"data"/stem/"shot.json"
    assert stamp(source) == receipt
    data = json.loads(source.read_bytes())
    assert data["id"] == stem and data["complete"]
    cmds.workspace(project.as_posix(), openWorkspace=True)
    paths = root/"frames"
    paths.mkdir()
    proof = dict(id=stem, sha256=receipt, images={})
    for item in data["versions"]:
        if item["phase"] != "complete" or item["name"] == "Drape":
            continue
        if stem.startswith("Tunic_"):
            tags = ("front","hem") if item["grab"] else ("front",)
            frames = list(range(121))
        else:
            tags = ("front","hem")
            frames = [20,40,55,60,66,80,85,88,95,120]
        for separate in (False,True):
            if separate and "independent" not in item:
                continue
            entry = item["independent"] if separate else item
            name = item["name"]+("Separate" if separate else "")
            yield from capture(root,log,data,entry,name,paths,frames,tags,proof)
    assert stamp(source) == receipt and proof["images"]
    content = (json.dumps(proof,indent=2)+"\n").encode("utf8")
    with (root/"poses.json").open("xb") as out:
        out.write(content)
    log("Captured {} frames {}".format(len(proof["images"]),sha256(content).hexdigest()))
