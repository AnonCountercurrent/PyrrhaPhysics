"""One scaled Grab versus two identical pulls with the exact same binding."""
from array import array
import json

from maya import cmds

from fixture import run
from grip_test import mount, prepare
from layer_material import compare
from slot_rig import solve, uid
from slot_release import distance, positions


def floats(path):
    data = array("f")
    data.frombytes(path.read_bytes())
    return data


def check_streams(one, two):
    # Each channel in the repeated case must use identical trajectories,
    # weights and strength keys. The other garment is untouched.
    assert one.result.peer["inputHash"] == two.result.peer["inputHash"]
    single = one.folder / one.jobs[0] / "input"
    repeat = two.folder / two.jobs[0] / "input"
    for name in ("driveVertices.bin", "driveWeights.bin"):
        assert 2*(single/name).read_bytes() == (repeat/name).read_bytes()
    for name, width in (("targets.bin",31*3), ("strengths.bin",1)):
        data, other = floats(single/name), floats(repeat/name)
        assert len(other)==2*len(data)==2*width*305
        for i in range(0,len(data),width):
            assert 2*data[i:i+width] == other[2*i:2*(i+width)]
    for name in ("triangles.bin","motion.bin","samples.bin","colliderTriangles.bin"):
        assert (single/name).read_bytes() == (repeat/name).read_bytes()
    for i, count in enumerate((410, 1271)):
        a,b = positions(one,i), positions(two,i)
        peak = max(distance(a(t,v), b(t,v)) for t in range(77) for v in range(count))
        print("Repeated vs single, member",i,"max difference in mm",peak)
        assert peak < .01, peak


def test(project):
    from pyrrha_physics import diagnostics, grip, layer_capture, scene
    from pyrrha_physics.input_change import Comparison

    nodes, grab, goal, tip = prepare(slack=True)
    args, data = grip.inspect(grab,203,29,46,radius=14.)
    cmds.pyrGripStudy(grab,json.dumps(dict(args,apply=data["patch"]["token"])))
    weights = cmds.getAttr(grab+".weights")
    grip.change_curve(goal,[0,0,46,52],1.,replace=True)
    grip.change_curve(grab,[29,32,42,46],1.,replace=True,fade=3)
    cmds.setAttr(grab+".grabStiffness",2.)
    solver, = cmds.ls(type="pyrSolver")
    cmds.setAttr(solver+".strictConvergence",True)
    one = solve(nodes)
    pair = one.result
    import timing_test
    distribution = timing_test.verify(pair.path,pair.doc,pair)
    assert distribution["maximumIterations"] == 320
    print("Strict peak Newton iterations",distribution["peakNewtonIterations"],distribution["peakNewtonStep"])
    assert pair.doc["layers"]["memberSchema"]==10
    channel, = pair.doc["physics"]["drives"]
    assert channel["grabStiffness"]==2. and channel["pointCount"]==31
    assert "grabStiffness" not in pair.peer["physics"]["drives"][0]
    readings = []
    list(diagnostics.report(pair.path,pair.doc,readings,pair=pair))
    assert [(r.owner,r.value) for r in readings if r.label=="抓取刚度倍率"] == [(0,"×2")]
    cmds.setAttr(grab+".grabStiffness",1.)
    changes = Comparison(pair.doc,pair.peer)
    comparison = layer_capture.Capture(*nodes,compare=True,comparison=changes)
    comparison.begin()
    while not comparison.advance():
        pass
    assert not pair.matches(comparison.fingerprints)
    changed = changes.changes[uid(nodes[0])]
    assert changed["field"]=="drives" and changed["step"]==0 and changed["id"]==uid(grab), changed
    assert changes.changes[uid(nodes[1])]["field"]=="same"

    # The original ungripped pose is still mounted. Bind a second channel there.
    cmds.currentTime(29)
    shape, = cmds.listConnections(scene.cache_for(nodes[0])+".resultShape",s=True,d=False,shapes=True)
    cmds.select(shape+".vtx[203]")
    extra = cmds.pyrCreateConstraint(kind="grab",cloth=nodes[0])
    cmds.pyrPickTarget(constraint=extra,target="Tip")
    cmds.setAttr(extra+".weights",weights,type="doubleArray")
    grip.change_curve(extra,[29,32,42,46],1.,fade=3)
    two = solve(nodes)
    check_streams(one,two)
    mount(two,nodes)
    _, repeated = grip.inspect(grab,203,29,46,cached=True)
    full = next(row for row in repeated["rows"] if row["frame"]==42)
    assert full["combined"]["channels"]==2 and full["combined"]["influence"]==2.
    cmds.delete(extra)
    cmds.setAttr(grab+".grabStiffness",2.)
    mount(one,nodes)
    path = (project/"stiffness.mb").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True,type="mayaBinary")
    cmds.file(path,open=True,force=True)
    assert compare(one,nodes)
    _, recorded = grip.inspect(grab,203,29,46,cached=True)
    assert recorded["grabStiffness"]==cmds.getAttr(grab+".grabStiffness")==2.
    assert recorded["areaMm2"]==repeated["areaMm2"]
    assert abs(cmds.getAttr(grab+".strength",time=44)-.125)<1.e-7
    peak = next(row for row in recorded["rows"] if row["frame"]==42)
    assert peak["combined"]["channels"]==1 and peak["combined"]["influence"]==2.
    assert 4.9 < distance(peak["targetMm"],peak["observedMm"]) < 5.5
    assert distance(full["combined"]["targetMm"],peak["combined"]["targetMm"])<1.e-7


if __name__=="__main__":
    run(test)
