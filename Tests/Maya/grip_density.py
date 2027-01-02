"""Reproduce the local hem refinement experiment. Add --gpu for ten CUDA jobs."""
import json
import math
import struct
import sys

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from fixture import run
from graded import altitude, check_map
from hem_metrics import Shot, separation_mm
import hem_rig
from single_run import capture, mount


def radial(rig, point):
    return min(math.sqrt(sum((x-y)**2 for x,y in zip(point, rig["points"][i])))
               for i in rig["hem"])


def region(base, cm):
    if cm is None:
        return None
    if not cm:
        return set()
    keep = {i for i,p in enumerate(base["points"]) if radial(base,p) <= cm}
    return {i for i,face in enumerate(base["faces"]) if not keep.isdisjoint(face)}


def expand(values, edges):
    return list(values) + [(values[a]+values[b])*.5 for a,b in edges]


def check_axis(values, edges, tolerance):
    axis = list(values)
    expected = expand(axis[:len(axis)-len(edges)], edges)
    assert max(abs(x-y) for x,y in zip(axis,expected)) < tolerance


def check_mesh(rig, base, boundary_count=120):
    mesh = rig["refinement"]
    points = rig["points"]
    assert check_map(mesh) == boundary_count
    assert points[:len(base["points"])] == base["points"]
    assert len(points) == len(base["points"])+len(mesh.midpoints)
    assert rig["hem"] == base["hem"] and rig["opposite"] == base["opposite"]
    for axis in zip(*points):
        check_axis(axis, mesh.midpoints, 1.e-8)
    fn = om.MFnMesh(hem_rig.dag(rig["shape"]))
    assert list(fn.getVertices()[1]) == [v for face in mesh.faces for v in face]
    assert list(fn.getAssignedUVs()[1]) == [v for face in mesh.uv.faces for v in face]
    assert fn.numUVs() == len(mesh.uv.parents) > len(mesh.parents)
    for axis in fn.getUVs():
        check_axis(axis, mesh.uv.midpoints, 1.e-6)
    skin = oma.MFnSkinCluster(om.MSelectionList().add("Jersey_skin").getDependNode(0))
    components = om.MFnSingleIndexedComponent()
    verts = components.create(om.MFn.kMeshVertComponent)
    components.setCompleteData(len(points))
    shape, = skin.getOutputGeometry()
    weights, cols = skin.getWeights(om.MDagPath.getAPathTo(shape), verts)
    assert cols == 2 and len(weights) == cols*len(points)
    check_axis(list(weights)[1::2], mesh.midpoints, 1.e-8)
    check_axis(cmds.getAttr(rig["cloth"]+".followWeights"), mesh.midpoints, 1.e-8)
    total = sum(cmds.polyEvaluate(n, triangle=True) for n in cmds.ls(type="mesh", allPaths=True, long=True))
    minimum = 10*min(altitude([points[i] for i in f]) for f in mesh.faces)
    assert minimum >= 1.15-1.e-5 and total < 100000
    return dict(vertices=len(points), triangles=len(mesh.faces), dagTriangles=total,
                uv=fn.numUVs(), minimumMm=minimum, splits=mesh.stats)


def solve(rig, brush, summary):
    def uid(node):
        return cmds.ls(node, uuid=True)[0]

    cloth = rig["cloth"]
    rest, first = capture(cloth)
    mount(rest, cloth)
    nodes = hem_rig.bind(rig)
    if not brush:
        brush.extend(cmds.getAttr(n+".weights") for n in nodes)
    for n,values in zip(nodes,brush):
        expected = expand(values, rig["refinement"].midpoints)
        cmds.setAttr(n+".weights", expected, type="doubleArray")
        assert cmds.getAttr(n+".weights") == expected
    lifted, second = capture(cloth)
    mount(lifted, cloth)
    shot = Shot(lifted)
    for key in ("samples","triangles","colliderTriangles","motion"):
        assert (rest/"input"/(key+".bin")).read_bytes() == shot.read(key)
    left, right = map(uid, nodes)
    names = {uid(n):name for name,n in rig["colliders"].items()}
    report = shot.summarize(left, right, rig["hem"][0], names)
    assert report["release"] == 85 and report["hem_hold_error_mm"] < 10
    h = report.pop("hem_y_cm")
    assert h[60]-h[20] > 12 and h[80]-h[120] > 12
    hand = [r for r in shot.drives if r["id"] == left]
    area, = {float(r["painted_area_m2"]) for r in hand}
    hold = [r for r in hand if 60 <= float(r["frame"]) <= 80]
    peak = max(hold, key=lambda r:float(r["max_error_m"]))
    assert math.isclose(float(peak["peak_weight"]), shot.weights[shot.offsets[left,int(peak["vertex"])]],
                        rel_tol=1.e-9)
    summary.update(restSeconds=first["workerSeconds"], liftSeconds=second["workerSeconds"],
                   areaCm2=area*1.e4, holdRmsAreaMm=1000*max(float(r["area_rms_m"]) for r in hold),
                   peakVertex=int(peak["vertex"]), peakWeight=float(peak["peak_weight"]), **report)
    return shot


def p95(values):
    values.sort()
    p = .95*(len(values)-1)
    k = int(p)
    return values[k]+(values[math.ceil(p)]-values[k])*(p-k)


def compare(current, reference, base):
    # Sample each reference vertex on the same material edge in the other
    # mesh. In a region without a midpoint the linear edge is still intact.
    shot, edges = current
    dense, all_edges = reference
    count = len(base["points"])
    lookup = {e:i for i,e in enumerate(edges, count)}
    match = [lookup.get(e) for e in all_edges]
    assert len(set(edges)) == len(edges) <= len(all_edges)
    assert sum(i is not None for i in match) == len(edges)
    assert dense.n == count+len(match) and shot.n == count+len(edges)
    near = [radial(base,[100*x for x in dense.point(0,i)]) <= 6.5 for i in range(dense.n)]
    assert sum(near) == 166
    summary = {}
    for name,frames in (("bind",[20]), ("lift",range(21,60)),
                        ("held",range(60,81)), ("released",range(85,121))):
        inside, outside = [], []
        for t in frames:
            pts = list(struct.iter_unpack("<fff", shot.positions[t*12*shot.n:(t+1)*12*shot.n]))
            samples = pts[:count]
            for i,(a,b) in zip(match,all_edges):
                samples.append(pts[i] if i is not None else tuple((x+y)*.5 for x,y in zip(pts[a],pts[b])))
            for v,p in enumerate(samples):
                (inside if near[v] else outside).append(separation_mm(p,dense.point(t,v)))
        summary[name] = dict(gripP95Mm=p95(inside), gripMaxMm=max(inside), restOfMeshP95Mm=p95(outside))
    return summary


def test(project):
    gpu = "--gpu" in sys.argv
    brush, shots, reports = [], [], {}
    base = hem_rig.build(segments=2)
    for cm in (0,8,15,25,None):
        selected = region(base, cm)
        rig = hem_rig.build(segments=4, minimum_mm=1.15, selected_faces=selected)
        label = str(cm) if cm is not None else "all"
        summary = reports[label] = check_mesh(rig,base)
        assert summary["splits"]["split"] == len(rig["refinement"].midpoints)
        print(label, json.dumps(summary), flush=True)
        if gpu:
            shot = solve(rig,brush,summary)
            shots.append((shot,rig["refinement"].midpoints))
            assert abs(summary["areaCm2"]-reports["0"]["areaCm2"]) < .001
    assert [r["vertices"] for r in reports.values()] == [3174,3395,3810,5044,12462]
    if gpu:
        assert [r["points"] for r in reports.values()] == [36,156,156,156,156]
        for row,shot in zip(reports.values(),shots):
            row["againstFull"] = compare(shot,shots[-1],base)
        assert reports["all"]["againstFull"]["held"]["gripMaxMm"] == 0
        print(json.dumps(reports, sort_keys=True, allow_nan=False), flush=True)


if __name__ == "__main__":
    run(test)
