"""Replay the same inclined swatch through Maya, optionally delaying withdrawal.

Supply the directory created by incline.build_input at slope 0.175.
The two exit times share a constant support through frame 120.
"""
import json
import os
from pathlib import Path
import struct
import sys

from maya import cmds, standalone

from fixture import maya_directory, only, output
from single_run import capture, mount
from study_plate import surface


def panel(source, name, folder):
    xyz = list(struct.iter_unpack("<fff", (folder/(source+".xyz")).read_bytes()))
    ids = [x[0] for x in struct.iter_unpack("<I", (folder/(source+".tri")).read_bytes())]
    return surface(name, xyz, ids)


def one(root, folder, strict, kind):
    length = 128 if kind in ("early", "late") else 124
    tag = ("strict" if strict else "normal")+"-"+kind
    scene = root/"scenes"/(tag+".mb")
    info = root/(tag+".json")
    if scene.exists() or info.exists():
        raise FileExistsError("Use a fresh project for "+tag)
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(min=0, max=length, ast=0, aet=length)
    cmds.currentTime(0)
    sheet = panel("cloth", "Swatch", folder)
    plane = panel("body0", "Ramp", folder)
    if kind != "still":
        start = 124 if kind == "late" else 120
        for t, y in [(0, 0), (start, 0), (start+4, -25)]:
            cmds.setKeyframe(plane+".ty", time=t, value=y, inTangentType="linear", outTangentType="linear")
        cmds.currentTime(0)
    cmds.select(sheet)
    cloth = cmds.pyrCreateCloth()
    cmds.setAttr(cloth+".thicknessMm", 1)
    cmds.setAttr(cloth+".selfContact", True)
    assert cmds.pyrBindRest(cloth=cloth, noFixed=True) == 0
    solver = only("pyrSolver")
    cmds.setAttr(solver+".substeps", 8)
    cmds.setAttr(solver+".strictConvergence", strict)
    cmds.select(plane)
    table = cmds.pyrCreateCollider()
    cmds.setAttr(table+".radiusMm", .5)
    cmds.setAttr(table+".friction", .35)
    cmds.currentTime(0)
    cmds.setAttr(cloth+".initialization", 1)
    path, _ = capture(cloth)
    mount(path, cloth)
    physics = json.loads((path/"result.json").read_bytes())["physics"]
    assert not physics["fixedWorldVertices"] and not physics.get("drives")
    shape = output()
    worst = 0.
    pos = (path/"output/positions.bin").read_bytes()
    assert len(pos) == (length+1)*49*12
    for frame in sorted({0, 30, 60, 90, 120, 121, 124, length}):
        cmds.currentTime(frame)
        actual = cmds.xform(shape+".vtx[*]", query=True, worldSpace=True, translation=True)
        assert len(actual) == 49*3
        expected = struct.unpack_from("<147f", pos, frame*49*12)
        worst = max(worst, max(abs(10*x-1000*y) for x,y in zip(actual,expected)))
    assert worst < .001
    cmds.currentTime(0)
    cmds.select(sheet)
    cmds.viewFit("persp")
    cmds.file(rename=scene.as_posix())
    cmds.file(save=True, type="mayaBinary", force=True)
    with info.open("x") as f:
        json.dump(dict(job=path.name, visibleErrorMm=worst), f)
    print(tag, path.name, worst, flush=True)


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        project = maya_directory(Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve())
        for motion in ("still", "liftOff", "early", "late"):
            for precise in (True, False):
                one(project, Path(sys.argv[1]).resolve(), precise, motion)
    finally:
        standalone.uninitialize()
