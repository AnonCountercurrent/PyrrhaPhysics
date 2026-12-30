"""Self-clearance diagnostics must use the active body, F0, and the original face order."""
from copy import deepcopy
from time import perf_counter

from maya import cmds

from fixture import expect_error, run
from layer_cache import setup, snapshot
from layer_task import state, rejected
from resolution_test import selection


def tip(sx=16, sy=12):
    cmds.polySphere(name="Tip", r=.5, sx=sx, sy=sy, ch=False)
    cmds.setAttr("Tip.scale", 1.2, 2.2, 1, type="double3")
    cmds.makeIdentity("Tip", apply=True, scale=True)
    cmds.polyTriangulate("Tip", ch=False)
    cmds.select("Tip")
    body = cmds.pyrCreateCollider()
    cmds.setAttr(body+".radiusMm", .5)
    cmds.setAttr(body+".selfContact", True)
    return body


def test(project):
    from pyrrha_physics import collider_check, layer_capture, layer_start, layer_scene, resolution, diagnostics, scene
    garments = setup()
    a, b = [g["cloth"] for g in garments]
    scene.choose(a)
    body = tip()
    cmds.setKeyframe("Tip.scaleX", time=0, value=1)
    cmds.setKeyframe("Tip.scaleX", time=22, value=3)
    cmds.select("outer", "inner")
    before = state(), snapshot(garments), cmds.file(q=True, modified=True)
    uid = layer_scene.uid(body)

    def inspect():
        return layer_capture.inspect(a, b)

    def row(report):
        return next(r for r in report["colliderSelf"] if r["colliderId"] == uid)

    start = perf_counter()
    for _ in range(10):
        data = inspect()
    print("Two garments and two colliders, mean start check (ms)", (perf_counter()-start)*100)
    assert data["layersClear"] and not data["clear"] and len(data["contacts"]) == 4
    assert all(r["clear"] for r in data["contacts"])
    hit = row(data)
    assert hit == row(layer_capture.inspect(b, a)) == row(resolution.inspect())
    assert hit["state"] == "blocked" and abs(hit["gapMm"]-.478636) < 1.e-5, hit
    assert hit["requiredMm"] == 1 and abs(hit["marginMm"]+.521364) < 1.e-5
    assert hit["conflicts"] == 496, hit
    assert cmds.polyEvaluate("Tip", face=True) == 352
    print("Tip", hit)
    assert before == (state(), snapshot(garments), cmds.file(q=True, modified=True))
    assert "Tip" in layer_start.warning(data) and "Tip" in collider_check.summary(data["colliderSelf"])
    for key, value in (("source", "|other|shape"), ("marginMm", 42), ("state", "clear"), ("firstFace", -1)):
        broken = deepcopy(data)
        row(broken)[key] = value
        rejected(lambda: layer_start.validate(broken), "完整")
    rejected(lambda: layer_capture.Capture(a, b, False), "Tip")
    rejected(lambda: cmds.pyrValidate(physics=True, cloth=a), "collider self gap")
    assert state() == before[0]
    info = resolution.inspect()
    locate = resolution.ProxyLocation(info, hit)
    item = layer_start.rows(data)[0]
    assert item["member"] == "self"
    for select in (locate.select, lambda: layer_scene.select_start((a, b), data, item)):
        select()
        assert cmds.currentTime(q=True) == 0
        assert selection() == (hit["source"], [hit["firstFace"], hit["secondFace"]])
        cmds.undo()
        cmds.currentTime(22)
        assert state() == before[0]
    cmds.setAttr(body+".selfContact", False)
    expect_error(locate.select)
    clear = inspect()
    assert clear["clear"] and row(clear)["state"] == "off" and data["contacts"] == clear["contacts"]
    assert all(cmds.getAttr(g+".selfContact") for g in (a, b))
    cmds.pyrValidate(physics=True, cloth=a)
    cmds.setAttr(body+".enabled", False)
    assert inspect()["colliders"] == 1
    cmds.setAttr(body+".enabled", True)
    cmds.setAttr(body+".selfContact", True)
    # The public node and job schema require a positive radius.
    expect_error(lambda: cmds.setAttr(body+".radiusMm", 0.))
    cmds.setAttr(body+".radiusMm", .000001)
    assert row(inspect())["state"] == "clear"
    cmds.setAttr(body+".radiusMm", .5)
    assert row(inspect()) == hit
    cmds.setKeyframe("Tip.scaleX", time=0, value=.3)
    assert row(inspect())["gapMm"] < hit["gapMm"]
    expect_error(locate.select)
    assert before[0] == state() and before[1] == snapshot(garments)
    finding = diagnostics.problem("Collider tip, step 0 (frame 0): collider self gap on faces 3 and 8 is "
                                  "0.478636 mm, need more than 1 mm", {"tip":"Tip"}, 0, 22, 4)
    assert finding.frame == 0 and "0.478636" in finding.text and "自身" in finding.text
    cmds.delete(body, "Tip")
    body = tip(8, 6)
    uid = layer_scene.uid(body)
    assert row(inspect())["state"] == "clear"


if __name__ == "__main__":
    run(test)
