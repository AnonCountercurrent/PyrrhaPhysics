"""Fill F49 to F51 between the two cubic cases from slot_unload.py."""
import argparse
import json
import os
from pathlib import Path

from maya import cmds, standalone

from fixture import maya_directory
from grip_test import mount
import slot_rig as slot
from slot_unload import set_curve


def lookup(uid):
    result, = cmds.ls(uid)
    assert slot.uid(result) == uid
    return result


def run(project, code):
    from pyrrha_physics import layer_probe
    source = code+"-cubic-48-4"
    ref = json.loads((project.parent/(source+".json")).read_bytes())
    cmds.file((project/"scenes"/(source+".mb")).as_posix(), open=True, force=True)
    nodes = []
    for job in ref["jobs"]:
        entry = json.loads((project/"cache"/"pyrrha"/job/"job.json").read_bytes())
        nodes.append(lookup(entry["clothId"]))
    grab, tip = lookup(ref["grab"]), lookup(ref["tip"])
    solver, = cmds.ls(type="pyrSolver")
    assert cmds.getAttr(grab+".grabStiffness") == 2.
    common = {k: ref[k] for k in ("variant", "heightMm", "waves", "lengthMm", "tip", "grab", "style")}
    for end in (49, 50, 51):
        set_curve(grab, end, "cubic", None)
        for sub in (4, 8):
            key = "{}-cubic-{}-{}".format(code, end, sub)
            path = project.parent/(key+".json")
            scene = project/"scenes"/(key+".mb")
            if path.exists() or scene.exists():
                raise RuntimeError("Refusing to replace a duration case")
            cmds.setAttr(solver+".substeps", sub)
            shot = slot.solve(nodes, slot.settings(nodes, tip, 10, 52), record_substeps=True)
            probes = layer_probe.recorded(shot.result)
            order = next(r["proxy"]["order"] for r in probes if r["step"] == 18*sub)
            data = dict(common, end=end, substeps=sub, insertion=order, **shot.stats)
            with path.open("x", encoding="utf8") as f:
                json.dump(data, f, allow_nan=False, indent=2)
            if sub == 4:
                mount(shot, nodes)
                cmds.currentTime(42)
                cmds.select("Band", "Outer", "Tip")
                cmds.viewFit("persp")
                cmds.file(rename=scene.as_posix())
                cmds.file(save=True, type="mayaBinary", force=True)
            print(key, order, shot.stats["group"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cases", nargs="+", choices=("A3", "A4", "C3", "D4", "H3"))
    args = cli.parse_args()
    root = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        maya_directory(root)
        for case in args.cases:
            run(root, case)
    finally:
        standalone.uninitialize()
