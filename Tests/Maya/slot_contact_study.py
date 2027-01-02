"""Recapture the two-layer slot with a 31-vertex painted Grab at F29."""
import argparse
import json
import os
from pathlib import Path
from maya import cmds, standalone

from fixture import maya_directory
from grip_test import prepare, mount
import slot_rig as slot


def release_cases(root, nodes, grab, goal, tip, save, mode):
    """Cross gains and release schedules, or vary both channels separately."""
    from pyrrha_physics import grip
    solver, = cmds.ls(type="pyrSolver")
    weights = cmds.getAttr(grab+".weights")
    separate = mode == "separate"
    schedules = ((1, 1), (1, 3), (3, 1), (3, 3)) if separate else ((1, 1), (3, 3))
    for fade, other in schedules:
        grip_end = 46 if fade == 1 else 48
        outer_start = 46 if other == 1 else 42
        for constraint in (grab, goal):
            cmds.cutKey(constraint+".strength", time=(0, 76), clear=True)
        grip.change_curve(grab, [29, 32, 42, grip_end], 1., replace=True, fade=fade)
        grip.change_curve(goal, [0, 0, outer_start, 52], 1., replace=True, fade=other)
        gains = (2,) if separate else (1, 2, 3)
        for gain in gains:
            cmds.setAttr(grab+".grabStiffness", float(gain))
            for substeps in (4, 8):
                if separate:
                    name = "split-{}-{}-{}".format(fade, other, substeps)
                else:
                    name = "grip-{}-{}-{}".format(gain, fade, substeps)
                cmds.setAttr(solver+".substeps", substeps)
                shot = slot.solve(nodes, slot.settings(nodes, tip, 10, 52))
                assert cmds.getAttr(grab+".weights") == weights
                save(name, dict(tip=slot.uid(tip), grab=slot.uid(grab), fade=fade, outerFade=other,
                                gain=gain, substeps=substeps, **shot.stats))
                if substeps == 4:
                    mount(shot, nodes)
                    cmds.currentTime(29)
                    cmds.select("Band", "Outer", "Tip")
                    cmds.viewFit("persp")
                    cmds.file(rename=(root/"scenes"/(name+".mb")).as_posix())
                    cmds.file(save=True, type="mayaBinary", force=True)
                print(name, shot.stats["group"], flush=True)


def run(root, release=None):
    import pyrrha_physics as pp
    from pyrrha_physics import grip, grip_contact, layer_probe
    pp.load_plugin()
    maya_directory(root)

    def baseline(nodes, solver, tip, goal):
        cmds.setAttr(tip+".enabled", False)
        cmds.setAttr(goal+".strength", 0.)
        before = slot.solve(nodes)
        save("base", before.stats)
        cmds.setAttr(tip+".enabled", True)

    def save(tag, data):
        with (root.parent/(tag+".json")).open("x", encoding="utf8") as f:
            json.dump(data, f, indent=2, allow_nan=False)

    nodes, grab, goal, tip = prepare(slack=True, before_bind=baseline)
    options, record = grip.inspect(grab, 203, 29, 46, radius=14.)
    cmds.pyrGripStudy(grab, json.dumps(dict(options, apply=record["patch"]["token"])))
    grip.change_curve(goal, [0, 0, 46, 52], 1., replace=True)
    points = cmds.getAttr(grab+".weights")
    assert sum(w > 0 for w in points) == 31
    before = grip_contact.recording(nodes[0])
    _, proximity = grip_contact.inspect(grab, 203, before["jobId"], 29, slot.uid(tip), 2., 1, False)
    save("bind", dict(job=before["jobId"], tip=slot.uid(tip), points=points, results=proximity["contact"]))
    if release:
        release_cases(root, nodes, grab, goal, tip, save, release)
        return
    for name, substeps in (("primary", 4), ("again", 4), ("finer", 8)):
        solver, = cmds.ls(type="pyrSolver")
        cmds.setAttr(solver+".substeps", substeps)
        shot = slot.solve(nodes, slot.settings(nodes, tip, 10, 52))
        probes = layer_probe.recorded(shot.result)
        save(name, dict(tip=slot.uid(tip), grab=slot.uid(grab), records=probes, **shot.stats))
        if name == "primary":
            mount(shot, nodes)
            cmds.currentTime(29)
            cmds.select("Band", "Outer", "Tip")
            cmds.viewFit("persp")
            cmds.file(rename=(root/"scenes"/"slot29.mb").as_posix())
            cmds.file(save=True, type="mayaBinary", force=True)
        print(name, shot.stats["group"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--release", nargs="?", const="together", choices=("together", "separate"),
                     help="Use paired releases or isolate the inner and outer curves at 2x gain")
    args = cli.parse_args()
    standalone.initialize(name="python")
    try:
        run(Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve(), release=args.release)
    finally:
        standalone.uninitialize()
