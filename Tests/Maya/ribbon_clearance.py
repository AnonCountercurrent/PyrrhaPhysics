"""Check the finished trim on each solved pose of the two-grip take."""
import math

from maya import cmds

from fixture import run
from ribbon_rig import build
from ribbon_take import set_up, pick, compare_control
from tasks import wait_for
from wrap import wrapped


def prepared():
    from pyrrha_physics import ribbon, fidelity, wrap_scene
    initial = build(144)
    reference = ribbon.Strip(initial["cloth"], list(range(7))).arc
    display = fidelity.snapshot(initial["display"], points=True)
    assert display["vertices"] == 4913 and set(display["uv"]) == {"map1","Turns","Weave"}
    assert len(set(display["materials"])) == 3
    r, strip, channels, first, outputs = set_up(144, reference, refine=(74,90), cover_trim=True)
    assert r["count"] == 160 and len(r["rest"]) == 1127
    assert len(channels) == 10 and first
    assert sum(cmds.polyEvaluate(s, triangle=True) for s in
               cmds.ls(type="mesh", long=True, allPaths=True)) < 100000
    node = outputs["material"]
    source = wrap_scene.source(node, "inMesh")
    assert not fidelity.differences(display, fidelity.snapshot(source, points=True))
    return r, strip, channels, reference, node


def solve(project, cloth, record):
    from pyrrha_physics import scene, tasks
    scene.choose(cloth)
    task = tasks.instance()
    task.start(physics=True, record_substeps=record)
    wait_for(task, 180000)
    assert task.phase == "complete", task.message
    path = task.directory / "result.json"
    cmds.pyrAttachCache(path.relative_to(project).as_posix(), cloth=cloth)
    assert cmds.getAttr(scene.cache_for(cloth)+".outStatus") == "cache"
    return path.parent


def inspect(wrap, grip_node, center):
    from pyrrha_physics import display_scan, fidelity, grip, wrap_scene
    source = wrap_scene.source(wrap, "inMesh")
    shape = wrapped(wrap)
    assert source != shape and not fidelity.differences(fidelity.snapshot(source), fidelity.snapshot(shape))
    peak = grip.inspect(grip_node, center, 60, 60, cached=True)[1]["rows"][0]
    assert peak["combined"]["channels"] == 1
    assert math.sqrt(sum(d*d for d in peak["deltaMm"])) < 3.
    assert display_scan.playback_grid(shape, 0) == 4
    report = display_scan.scan(shape, 0, 96, ["Drum"], wrap=wrap, subdivisions=4, self_check=True)
    assert len(report["rows"]) == 385
    for row in report["rows"]:
        playback, = row["playback"]
        assert playback["frame"] == row["frame"] and playback["rate"] == 4
        for name in ("sim", "raw", "corrected", "final"):
            stage = row["stages"][name]
            assert stage["selfPairs"] == 0, (row["frame"], name, stage.get("selfPair"))
            assert stage["nearest"]["mm"] >= 1., (row["frame"], name, stage["nearest"])


def test(project):
    from pyrrha_physics import ribbon, solver_options
    r, strip, channels, reference, wrap = prepared()
    cloth = r["cloth"]
    solve(project, cloth, False)
    second = pick(strip, reference)
    ribbon.retime(channels[1], 48, 52)
    solver_options.ribbon_preset(r["solver"])
    center = 7*r["stations"].index(84)+3
    early = solve(project, cloth, True)
    inspect(wrap, second, center)
    cmds.currentTime(72)
    ribbon.retime(second, 72, 84)
    late = solve(project, cloth, True)
    compare_control(early, late, second)
    inspect(wrap, second, center)


if __name__ == "__main__":
    run(test)
