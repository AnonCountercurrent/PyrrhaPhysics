"""Rebuild the F29 slot with matched strip lengths and two release schedules."""
import argparse
import json
import os
from pathlib import Path

from maya import cmds, standalone

from fixture import maya_directory
from grip_test import prepare, mount
import slot_rig as slot


def equal_length(height):
    target = slot.BandProfile(height).length()
    low, high = 0., 6.
    for _ in range(50):
        mid = (low+high)/2
        if slot.BandProfile(mid, 4).length() < target:
            low = mid
        else:
            high = mid
    result = slot.BandProfile(high, 4)
    if abs(result.length()-target) > 1.e-9:
        raise ValueError("Unable to match rest length")
    return result


def profiles():
    for code, height in zip("ABC", (4., 5.2, 5.9)):
        yield code+"3", slot.BandProfile(height)
        yield code+"4", equal_length(height)
    yield "D4", slot.BandProfile(4.75, 4)


def run(root, code, profile):
    from pyrrha_physics import grip, layer_probe
    index = root.parent

    def save(name, record):
        with (index/(code+"-"+name+".json")).open("x", encoding="utf8") as f:
            json.dump(dict(variant=code, heightMm=profile.height_mm, waves=profile.waves,
                           lengthMm=profile.length(), **record), f, allow_nan=False, indent=2)

    def baseline(nodes, solver, tip, goal):
        cmds.setAttr(tip+".enabled", False)
        cmds.setAttr(goal+".strength", 0.)
        for sub in (4, 8):
            cmds.setAttr(solver+".substeps", sub)
            save("base-"+str(sub), slot.solve(nodes).stats)
        cmds.setAttr(solver+".substeps", 4)
        cmds.setAttr(tip+".enabled", True)

    nodes, grab, goal, tip = prepare(slack=profile, before_bind=baseline)
    solver, = cmds.ls(type="pyrSolver")
    options, record = grip.inspect(grab, 203, 29, 46, radius=14.)
    cmds.pyrGripStudy(grab, json.dumps(dict(options, apply=record["patch"]["token"])))
    weights = cmds.getAttr(grab+".weights")
    assert sum(w > 0 for w in weights) == 31
    assert abs(profile.length()-record["restMm"]) < .001
    save("bind", dict(tip=slot.uid(tip), paint=weights, restMm=record["restMm"]))
    for take, gain, fade, tail, outer in (("02", 1, 1, 46, 46), ("11", 2, 3, 48, 42)):
        for constraint in (grab, goal):
            cmds.cutKey(constraint+".strength", time=(0, 76), clear=True)
        grip.change_curve(grab, [29, 32, 42, tail], 1., replace=True, fade=fade)
        grip.change_curve(goal, [0, 0, outer, 52], 1., replace=True, fade=fade)
        cmds.setAttr(grab+".grabStiffness", float(gain))
        for sub in (4, 8):
            name = take+"-"+str(sub)
            cmds.setAttr(solver+".substeps", sub)
            shot = slot.solve(nodes, slot.settings(nodes, tip, 10, 52))
            probes = layer_probe.recorded(shot.result)
            order = next(row["proxy"]["order"] for row in probes if row["step"] == 18*sub)
            assert cmds.getAttr(grab+".weights") == weights
            save(name, dict(tip=slot.uid(tip), grab=slot.uid(grab), take=take, substeps=sub,
                            insertion=order, **shot.stats))
            if sub == 4:
                mount(shot, nodes)
                cmds.currentTime(29)
                cmds.select("Band", "Outer", "Tip")
                cmds.viewFit("persp")
                cmds.file(rename=(root/"scenes"/(code+"-"+take+".mb")).as_posix())
                cmds.file(save=True, type="mayaBinary", force=True)
            print(code, name, order, shot.stats["group"], flush=True)


if __name__ == "__main__":
    variants = dict(profiles())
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
