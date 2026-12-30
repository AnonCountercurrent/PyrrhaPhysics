"""Inject one downstream-only display offset after a real pinch solve."""
from maya import cmds
from fixture import run
from pinch_test import prepare
from wrap import wrapped
from display_test import snapshot
from layer_task import rejected
import single_run


def test(project):
    from pyrrha_physics import grip, display_scan as d
    cloth, shape, display, pads, grab, pure = prepare()
    grip.change_curve(grab, [12,16,38,44], 1., replace=True)
    path, _ = single_run.capture(cloth)
    single_run.mount(path, cloth)
    cmds.currentTime(0)
    cmds.select(display)
    wrap = cmds.pyrBindWrap(cloth=cloth)
    result = wrapped(wrap)
    final = cmds.createNode("mesh", name="FinalShape")
    cmds.connectAttr(result+".outMesh", final+".inMesh")
    vertex = 24*45
    plug = final+".pnts[{}].pntz".format(vertex)
    for f, value in [(0,0.),(32,0.),(33,.2),(34,0.),(60,0.)]:
        cmds.setKeyframe(plug, time=f, value=value)
    cmds.currentTime(19)
    before = snapshot()
    data = d.scan(final, 0, 60, pads, wrap=wrap, self_check=True)
    assert d.worst(data,"final","added") == 33
    assert d.worst(data,"sim","jump") == 45
    for r in data["rows"][1:-1]:
        s = r["stages"]
        assert s["corrected"]["added"]["mm"] < .001 and s["raw"]["added"]["mm"] < .001
    stage = data["rows"][33]["stages"]["final"]
    assert stage["added"]["vertex"] == vertex and abs(stage["added"]["mm"]-4) < .001
    assert abs(stage["offset"]["mm"]-2) < .001
    assert before == snapshot()
    d.locate(data, 33, "final", "added")
    assert cmds.currentTime(q=True) == 33 and ".vtx[1080]" in cmds.ls(sl=True)[0]
    cmds.setKeyframe(plug, time=33, value=0.)
    cmds.currentTime(19)
    before = snapshot()
    rejected(lambda: d.locate(data, 33, "final", "added"))
    clean = d.scan(final, 30, 48, pads, wrap=wrap)
    assert max(r["stages"]["final"]["added"]["mm"] for r in clean["rows"][1:-1]) < .001
    assert before == snapshot()


if __name__ == "__main__":
    run(test)
