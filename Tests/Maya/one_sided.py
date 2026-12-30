"""One-sided control frames, overlapping energies and free sides in Maya 2022."""
import csv
import json
from pathlib import Path
import sys

from maya import cmds
from maya.api import OpenMaya as om
from colliders import capture
from constraints import close, key, matrix, read, uid
from fixture import expect_error, run
from physical import grid
from surface import attach, setup, surface
from tasks import wait_for


def samples(project):
    from pyrrha_physics import grip, scene
    _, cloth, shape = setup(3)
    cmds.currentTime(1.5)
    cmds.select(shape+".vtx[0:1]")
    held = cmds.pyrCreateConstraint(kind="hold", cloth=cloth)
    assert cmds.getAttr(held+".constraintType") == 5
    assert cmds.getAttr(held+".constraintType", asString=True) == "Hold"
    assert cmds.getAttr(held+".bindFrame") == 1.5 and cmds.getAttr(held+".strength") == 0.
    cmds.undo()
    assert not cmds.objExists(held)
    cmds.redo()
    control = cmds.spaceLocator(name="Support")[0]
    group = cmds.group(control, name="Root")
    pick = lambda: cmds.pyrPickTarget(constraint=held, target=control)
    for attr, value in ((".scaleX", -1), (".scaleY", 2), (".shearYZ", .02)):
        cmds.setAttr(group+attr, value)
        expect_error(pick)
        assert not scene.target_for(held)
        cmds.undo()
    key(group+".rotateZ", [(1, -20), (1.5, 0), (2.25, -90), (3, 15)])
    key(control+".translateY", [(1, 0), (3, 2)])
    cmds.currentTime(2.75)
    assert pick() == held and cmds.currentTime(q=True) == 2.75
    cmds.undo()
    assert not scene.target_for(held)
    cmds.redo()
    assert scene.target_for(held) == "|Root|Support"
    assert grip.change_curve(held, [1,2,3,3], .8, through_end=True) == 3
    close([cmds.getAttr(held+".strength", time=t) for t in (1,1.5,2,2.5,3)], [0,.4,.8,.8,.8])
    cmds.undo()
    assert cmds.getAttr(held+".strength") == 0. and not cmds.keyframe(held+".strength", q=True)
    cmds.redo()
    # Rebinding reports only deficits in height. Tangential and downward
    # controller offsets move anchors but must not pull the cloth back.
    cmds.currentTime(1.5)
    cmds.setAttr(group+".translateX", 6.)
    for y in (-3., 0., 1.):
        cmds.setAttr(group+".translateY", y)
        data = json.loads(cmds.pyrRebindConstraint(constraint=held))
        assert data["kind"] == "hold"
        for name in ("currentTargets","proposedTargets"):
            close([data[name]["maxMm"]], [max(0.,10*y)])
    cmds.setAttr(group+".translate", 0,0,0)
    disk = attach(shape, "1:3")
    cmds.pyrPickTarget(constraint=disk, target=surface("Sleeve"))
    cmds.setAttr(disk+".slideRadiusMm", 3.)
    cmds.select(shape+".vtx[1]")
    cmds.pyrCreateConstraint(kind="pin")
    doc, streams = read(Path(capture("rotating")))
    assert doc["driveStreams"]["slideNormals"]["shape"] == [9,5,3]
    channels = doc["physics"]["drives"]
    assert sorted(d["kind"] for d in channels) == ["hold","pin","surface"]
    bind = matrix(control, 1.5).inverse()
    bound = cmds.getAttr(held+".bindPositions")
    for j in range(9):
        world = matrix(control, 1+j/4)
        t, n = 18*j, 15*j
        for channel in channels:
            count = channel["pointCount"]
            if channel["kind"] == "hold":
                assert channel["id"] == uid(held) and count == 2 and "slideRadiusMetres" not in channel
                normal = om.MVector(0,1,0)*world
                close(streams["slideNormals"][n:n+6], list(normal)*2)
                for i in range(2):
                    p = om.MPoint(bound[i])*bind*world
                    close(streams["targets"][t+3*i:t+3*i+3], [p.x*.01,p.y*.01,p.z*.01])
            if channel["kind"] == "surface":
                close(streams["slideNormals"][n:n+9], [0.,1.,0.]*3)
            n += (0 if channel["kind"] == "pin" else count*3)
            t += count*3
    for ext, mode in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project/("hold."+ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=mode, force=True)
        cmds.file(path, open=True, force=True)
        assert capture() == doc["inputHash"]
    cmds.setAttr(control+".rotateX", 12.)
    assert capture() != doc["inputHash"]
    cmds.undo()
    assert capture() == doc["inputHash"]
    # Non-rigid animation between whole frames cannot be hidden by a mute.
    cmds.setAttr(held+".muteStrength", True)
    key(control+".scaleX", [(1,1.), (2,1.), (2.25,1.1), (2.5,1.), (3,1.)])
    expect_error(capture)
    cmds.pyrCapture(abort=True)


def paired():
    from layer_material import build, solve as solve_layers, compare, edge_height
    from pyrrha_physics import scene
    nodes, _ = build()
    upper = nodes[1]
    cmds.setAttr(upper+".thicknessMm", .6)
    cache = scene.cache_for(upper)
    mesh = cmds.listConnections(cache+".outMesh", shapes=True, d=True, s=False)[0]
    control = cmds.spaceLocator(name="Lift")[0]
    cmds.select(mesh+".vtx[0:356]")
    held = cmds.pyrCreateConstraint(kind="hold", cloth=upper)
    cmds.pyrPickTarget(constraint=held, target=control)
    cmds.setAttr(held+".strength", 1.)
    key(control+".translateY", [(0,0.), (12,.2), (48,.2)])
    take, layers = solve_layers(nodes, True, True)
    # Only the second, thinner panel has the support. The first 17
    # fixed vertices of each panel stay exact (checked by solve_layers).
    assert 36.9 < edge_height(layers[1]) < 37.1 and edge_height(layers[0]) < 10.
    with (take.directory/"simulation/drives.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows)==192 and all(int(r["active"])==340 for r in rows)
    # The pinned row owns half of a 5 x 80 mm strip.
    assert all(abs(float(r["painted_area_m2"])*1.e6-7800) < .01 for r in rows)
    from pyrrha_physics import diagnostics, layer_result
    support, = [m for m in take.result.mapping["members"] if m["clothId"] == uid(upper)]
    seen = set()
    for job in take.jobs:
        path = take.directory.parent/job/"result.json"
        pair = layer_result.record(path,json.loads(path.read_bytes())["clothId"])
        data = []
        list(diagnostics.report(path,pair.doc,data,None,pair))
        peak, = [v for v in data if v.label == "切向位移 · 单点最大值"]
        worst = max(rows,key=lambda r:float(r["hold_tangent_max_m"]))
        local_id = int(worst["hold_tangent_vertex"])-support["vertexBase"]
        assert 17 <= local_id < 357
        assert peak.component == "vtx[{}]".format(local_id) and peak.identity == uid(held)
        assert peak.frame == float(worst["frame"])
        assert (pair.doc,pair.peer)[peak.owner]["clothId"] == uid(upper)
        seen.add(peak.owner)
        assert peak.value == "{:.4f} mm".format(float(worst["hold_tangent_max_m"])*1000)
    assert seen == {0,1}
    assert compare(take, nodes)
    relative = "cache/pyrrha/{}/result.json".format(take.jobs[0])
    assert cmds.pyrAttachLayers(relative) == take.directory.name
    cmds.currentTime(48)
    assert cmds.getAttr(cache+".outStatus") == "cache"
    cmds.setAttr(control+".rotateZ", 7.)
    assert not compare(take, nodes)
    cmds.undo()
    assert compare(take, nodes)
    print("Joined hold on the second material with fixed points", list(map(edge_height, layers)))


def solve(project):
    from pyrrha_physics import tasks
    _, cloth, shape = setup(45)
    node = attach(shape, "0:15")
    cmds.pyrPickTarget(constraint=node, target=surface("Guide"))
    cmds.setAttr(node+".slideRadiusMm", 10)
    control = cmds.spaceLocator(name="Support")[0]
    cmds.select(shape+".vtx[0:15]")
    held = cmds.pyrCreateConstraint(kind="hold")
    cmds.pyrPickTarget(constraint=held, target=control)
    cmds.setAttr(held+".strength", 1.)
    key(control+".translateY", [(1,0), (10,3), (25,3), (35,-1.5), (45,-1.5)])
    driver = grid(4,4,"Pull")
    cmds.select(shape+".vtx[0:15]")
    goal = cmds.pyrCreateConstraint(kind="goal")
    cmds.pyrPickTarget(constraint=goal, target=driver)
    cmds.setAttr(goal+".strength", .5)
    key(driver+".translateX", [(1,0), (10,3), (45,3)])
    cmds.select(cloth)
    ctl = tasks.instance()
    ctl.start(physics=True)
    wait_for(ctl, 180000)
    assert ctl.phase == "complete", ctl.message
    cmds.pyrAttachCache((ctl.directory/"result.json").relative_to(project).as_posix(), cloth=cloth)
    with (ctl.directory/"drives.csv").open(newline="") as stream:
        table = list(csv.DictReader(stream))
    rows = [r for r in table if r["kind"] == "hold"]
    for row in table:
        if row["kind"] != "hold":
            assert not any(value for key,value in row.items() if key.startswith("hold_"))
    assert len(rows) == 44*4
    # Tangential X balances the sliding disk and Goal only. Y balances
    # all three energies until the support recedes below the free solution.
    x = (10+.5*30)/1.5
    for frame, y, deficit in ((25, 30/2.5, 18.), (45, 0., 0.)):
        cmds.currentTime(frame)
        for i in range(16):
            pos = cmds.pointPosition(shape+".vtx[{}]".format(i), world=True)
            close([v*10 for v in pos], [20*(i%4)+x, 300+y, 20*(i//4)], .03)
        row = rows[(frame-1)*4-1]
        close([1000*float(row[name]) for name in ("max_error_m","hold_tangent_rms_m",
               "hold_tangent_max_m","hold_lift_max_m")], [deficit,x,x,15. if frame==45 else 0.], .03)
        assert 0 <= int(row["hold_tangent_vertex"]) < 16
        if frame==45:
            assert 0 <= int(row["hold_lift_vertex"]) < 16
        else:
            assert not row["hold_lift_vertex"]
        print("Goal + surface + hold, frame and measured X and Y in mm", frame, 10*pos[0]-60, 10*pos[1]-300)
    paired()


if __name__ == "__main__":
    run(solve if "--gpu" in sys.argv else samples)
