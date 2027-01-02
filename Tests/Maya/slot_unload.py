"""Hold the F42 pose and test three editable release schedules at two lengths.

Use a new project. Include Tests/Physics/cloth_study on PYTHONPATH.
"""
import argparse
import json
import os
from pathlib import Path

from maya import cmds, standalone

from fixture import maya_directory
from grip_test import prepare, mount
from release_strength import prepare_keys
from slot_allowance import profiles
import slot_rig as slot


def set_curve(node, end, mode, table):
    from pyrrha_physics import grip
    plug = node+".strength"
    cmds.cutKey(plug, time=(0, 76), clear=True)
    grip.change_curve(node, [29, 32, 42, end], 1., replace=True, fade=3)
    if mode == "cubic":
        return
    values = table[mode]
    cmds.cutKey(plug, time=(43, end), clear=True)
    for time, value in enumerate(values[1:], 43):
        cmds.setKeyframe(plug, time=time, value=value)
    cmds.keyTangent(plug, edit=True, time=(29, end), lock=False)
    cmds.keyTangent(plug, edit=True, time=(29, end), inTangentType="linear", outTangentType="linear")
    for t, v in enumerate(values, 42):
        assert abs(cmds.getAttr(plug, time=t)-v) < 1.e-6


def run(root, code, profile):
    from pyrrha_physics import grip, layer_probe
    base = {}

    def save(name, record):
        with (root.parent/(code+"-"+name+".json")).open("x", encoding="utf8") as f:
            json.dump(dict(variant=code, heightMm=profile.height_mm, waves=profile.waves,
                           lengthMm=profile.length(), **record), f, allow_nan=False, indent=2)

    def baseline(nodes, solver, tip, goal):
        cmds.setAttr(tip+".enabled", False)
        cmds.setAttr(goal+".strength", 0.)
        for sub in (4, 8):
            cmds.setAttr(solver+".substeps", sub)
            other = slot.solve(nodes, record_substeps=True)
            base[sub] = other.folder/other.jobs[0]
            save("base-"+str(sub), other.stats)
        cmds.setAttr(solver+".substeps", 4)
        cmds.setAttr(tip+".enabled", True)

    nodes, grab, goal, tip = prepare(slack=profile, before_bind=baseline)
    solver, = cmds.ls(type="pyrSolver")
    opts, record = grip.inspect(grab, 203, 29, 46, radius=14.)
    cmds.pyrGripStudy(grab, json.dumps(dict(opts, apply=record["patch"]["token"])))
    weights = cmds.getAttr(grab+".weights")
    assert sum(w > 0 for w in weights) == 31
    cmds.setAttr(grab+".grabStiffness", 2.)
    cmds.cutKey(goal+".strength", time=(0, 76), clear=True)
    grip.change_curve(goal, [0, 0, 42, 52], 1., replace=True, fade=3)
    recipes = {}
    for end in (48, 52):
        for mode in ("cubic", "path", "matched"):
            set_curve(grab, end, mode, recipes.get(end))
            for sub in (4, 8):
                name = "{}-{}-{}".format(mode, end, sub)
                cmds.setAttr(solver+".substeps", sub)
                shot = slot.solve(nodes, slot.settings(nodes, tip, 10, 52), record_substeps=True)
                probes = layer_probe.recorded(shot.result)
                order = next(r["proxy"]["order"] for r in probes if r["step"] == 18*sub)
                assert cmds.getAttr(grab+".weights") == weights
                save(name, dict(tip=slot.uid(tip), grab=slot.uid(grab), style=mode,
                                end=end, substeps=sub, insertion=order, **shot.stats))
                if not recipes:
                    assert (end, mode, sub) == (48, "cubic", 4)
                    for tail in (48, 52):
                        recipes[tail] = prepare_keys(shot.folder/shot.jobs[0], base[4], tail)
                    save("curves", dict(curves=recipes))
                if sub == 4:
                    mount(shot, nodes)
                    cmds.currentTime(42)
                    cmds.select("Band", "Outer", "Tip")
                    cmds.viewFit("persp")
                    cmds.file(rename=(root/"scenes"/(code+"-"+name+".mb")).as_posix())
                    cmds.file(save=True, type="mayaBinary", force=True)
                print(code, name, order, shot.stats["group"], flush=True)


if __name__ == "__main__":
    variants = dict(profiles())
    variants["H3"] = slot.BandProfile(5.55)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cases", nargs="+", choices=variants)
    args = cli.parse_args()
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        maya_directory(project)
        for variant in args.cases:
            run(project, variant, variants[variant])
    finally:
        standalone.uninitialize()
