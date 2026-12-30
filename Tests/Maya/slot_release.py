"""Quantitative gate for the 76-frame reach, spread and late release case."""
from array import array
import csv
import json
import math

from maya import cmds

from fixture import run
from grip_test import mount, prepare
import slot_rig as rig


def positions(run, member):
    folder = run.folder / run.jobs[member]
    result = json.loads((folder / "result.json").read_bytes())
    count = result["vertexCount"]
    data = array('f')
    with (folder / "output/positions.bin").open("rb") as stream:
        data.fromfile(stream, count*3*77)

    def point(frame, vertex):
        i = (frame*count+vertex)*3
        return [1000*x for x in data[i:i+3]]
    return point


def distance(a, b):
    return math.sqrt(sum((x-y)**2 for x, y in zip(a, b)))


def check(nodes, tip, grab, steps, baseline):
    from pyrrha_physics import layer_probe, grip
    shot = rig.solve(nodes, rig.settings(nodes, tip, 10, 52))
    trace = layer_probe.recorded(shot.result)
    assert next(row["proxy"]["order"] for row in trace if row["step"] == 18*steps) == "between"
    assert min(g["marginMm"] for r in trace for g in r["proxy"]["gaps"]) > 0
    assert max(r["trackingMm"] for r in trace) < .25
    mount(shot, nodes)
    _, result = grip.inspect(grab, 203, 29, 46, cached=True)
    assert result["jobId"] == shot.jobs[0] and result["pointCount"] == 31
    from pyrrha_physics import grip_contact
    body = rig.uid(tip)
    args, data = grip_contact.inspect(grab,203,shot.jobs[0],29,body,2.,1,True,True)
    part = data["contact"]
    assert part["counts"] == [0,0,11] and len(part["excluded"]) == 20
    assert not part["canApply"] and part["includesCenter"]
    assert .4 < part["center"]["proxyMm"] < .6 and part["radiiMm"] == 1
    assert 7.1 < part["farthestMm"] < 7.3
    assert abs(part["sum"]-10.4076)<.001
    from layer_task import rejected
    rejected(lambda:cmds.pyrGripStudy(grab,json.dumps(dict(args,apply=part["token"]))))
    assert grip_contact.read(grab,args) == data
    by_frame = {r["frame"]: r for r in result["rows"]}
    at42 = by_frame[42]
    assert abs(at42["requiredMm"]-165.066) < .08
    assert distance(by_frame[29]["deltaMm"], [0., 0., 0.]) < .1
    assert abs(at42["deltaMm"][1]+6.74) < .2 and abs(at42["deltaMm"][2]-1.95) < .2
    assert at42["observedMm"][2]-by_frame[29]["observedMm"][2] > 9.5
    with (shot.directory/"simulation/drives.csv").open() as file:
        grip_rows = [r for r in csv.DictReader(file) if r["kind"] == "grab" and float(r["strength"]) == 1.]
    assert len(grip_rows) == 10*steps+1
    peak = max(float(r["max_error_m"])*1000 for r in grip_rows)
    assert peak < 10, peak
    from pyrrha_physics import diagnostics
    values = []
    pair = shot.result
    list(diagnostics.report(pair.path,pair.doc,values,pair=pair))
    assert {(v.owner,v.kind) for v in values} == {(0,"grab"),(1,"goal")}
    full, = [v for v in values if v.owner==0 and v.label=="满强度单点峰值"]
    worst = max(grip_rows, key=lambda r:float(r["max_error_m"]))
    base = pair.mapping["members"][pair.doc["layers"]["index"]]["vertexBase"]
    assert full.frame == int(worst["step"])/steps and full.value == diagnostics.millimeters(peak*.001)
    assert full.component == "vtx[{}]".format(int(worst["vertex"])-base)
    phase = []
    list(diagnostics.report(pair.path,pair.doc,phase,(32,42),pair))
    assert all(32<=v.frame<=42 for v in phase)
    assert full._replace(label="最大单点偏差") in phase
    inner, outer = positions(shot, 0), positions(shot, 1)
    assert all(inner(f, i) == inner(0, i) for i in (3, 403) for f in range(77))
    far = [31*i for i in range(41) if abs(i-20)>10]
    rim = max(distance(outer(f, 620), baseline(f, 620)) for f in range(52, 77))
    p95 = max(sorted(outer(f, v)[1]-baseline(f, v)[1] for v in far)[-2] for f in range(77))
    assert rim < 1 and p95 < 2, (rim, p95)
    print(steps, "substeps, grip peak, return and far lift (mm)", peak, rim, p95)


def test(project):
    from pyrrha_physics import grip
    baselines = {}
    def no_probe(nodes, solver, tip, goal):
        cmds.setAttr(tip+".enabled", False)
        cmds.setAttr(goal+".strength", 0)
        for steps in (4, 8):
            cmds.setAttr(solver+".substeps", steps)
            baselines[steps] = positions(rig.solve(nodes), 1)
        cmds.setAttr(solver+".substeps", 4)
        cmds.setAttr(tip+".enabled", True)

    nodes, grab, goal, tip = prepare(slack=True, before_bind=no_probe)
    args, study = grip.inspect(grab, 203, 29, 46, radius=14.)
    assert abs(study["restMm"]-169.369) < .001
    cmds.pyrGripStudy(grab, json.dumps(dict(args, apply=study["patch"]["token"])))
    grip.change_curve(goal, [0, 0, 46, 52], 1., replace=True)
    for steps in (4, 8):
        solver, = cmds.ls(type="pyrSolver")
        cmds.setAttr(solver+".substeps", steps)
        check(nodes, tip, grab, steps, baselines[steps])


if __name__ == "__main__":
    run(test)
