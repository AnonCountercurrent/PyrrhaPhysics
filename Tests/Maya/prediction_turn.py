"""Jersey with a moving torso and one full turn. No Grab or hand contact."""
import json
import os
from pathlib import Path

from maya import cmds, standalone

from fixture import maya_directory
from hem_rig import animate, build
from single_run import capture, mount


def scene(project):
    save = project/"scenes/turn.mb"
    index = project.parent/"turn.json"
    if save.exists() or index.exists():
        raise FileExistsError("Use a fresh test project")
    rig = build(count=32, spacing=3.5, end=120, palm_collision=False, substeps=6)
    cmds.setAttr(rig["solver"]+".extendNewtonLimit", True)
    cmds.setAttr("Palm.visibility", False)
    animate("Pelvis", "rotateY", [(0,0),(12,0),(24,20),(96,340),(108,360),(120,360)], True)
    cmds.currentTime(0)
    dest, result = capture(rig["cloth"])
    mount(dest, rig["cloth"])
    result.update(collar=rig["collar"], hem=rig["hem"])
    cmds.select(rig["shape"])
    cmds.viewFit("persp")
    cmds.file(rename=save.as_posix())
    cmds.file(save=True, type="mayaBinary", force=True)
    with index.open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        scene(maya_directory(Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()))
    finally:
        standalone.uninitialize()
