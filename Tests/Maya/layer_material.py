"""Exercise the paired material contract and the actual CUDA response."""
from array import array
import json
import math

from maya import cmds as c
from maya.api import OpenMaya as om

from fixture import run
import slot_rig as rig


def panel(name, height):
    pts = [(i*.5-5, height/10., j*.5-4) for i in range(21) for j in range(17)]
    ids=[]
    for i in range(20):
        for j in range(16):
            a=i*17+j
            ids.extend([a,a+1,a+18,a,a+18,a+17])
    shape = om.MFnMesh().create(om.MPointArray(pts), [3]*640, ids)
    obj = c.rename(om.MFnDagNode(shape).fullPathName(),name)
    c.sets(obj,e=True,forceElement="initialShadingGroup")
    return obj

def build(reverse=False, end=48):
    c.file(new=True,force=True)
    c.currentUnit(linear='cm', time='film')
    c.playbackOptions(min=0,max=end,ast=0,aet=end)
    c.currentTime(0)
    panel('Lower',25)
    panel('Upper',35)
    c.polyCube(name='Table',w=20,h=1,d=16,ch=False)
    c.setAttr('Table.ty',-.5)
    c.polyTriangulate('Table',ch=False)
    objects = ['Lower','Upper']
    ids = ['baba0000-0000-0000-0000-000000000001','baba0000-0000-0000-0000-000000000002']
    nodes=[]
    for k,name in enumerate(objects):
        c.select(name)
        node=c.pyrCreateCloth()
        # Force each physical layer into each identity block in turn.
        c.rename(node, ids[int(bool(k) != bool(reverse))],uuid=True)
        c.setAttr(node+'.thicknessMm', 1.)
        c.setAttr(node+'.selfContact', True)
        shape, = c.listRelatives(name,shapes=True,noIntermediate=True,fullPath=True)
        c.select(shape+'.vtx[0:16]')
        assert c.pyrBindRest(cloth=node)==17
        nodes.append(node)
    solver, = c.ls(type='pyrSolver')
    c.setAttr(solver+'.substeps', 4)
    c.select('Table')
    support = c.pyrCreateCollider()
    c.setAttr(support+'.radiusMm', .5)
    return nodes,support

def read(path):
    return json.loads(path.read_bytes())


def positions(take, nodes):
    root = take.directory.parent
    m = take.result.mapping
    table = {v["clothId"]:v["jobId"] for v in m["members"]}
    data = []
    for name in nodes:
        job = root/table[rig.uid(name)]
        values = array('f')
        values.frombytes((job/"output"/"positions.bin").read_bytes())
        assert len(values) == 49*357*3 and all(map(math.isfinite, values))
        frames = [values[i:i+357*3] for i in range(0, len(values), 357*3)]
        assert all(f[:51] == frames[0][:51] for f in frames)
        data.append(frames)
    assert m["stepSamples"] == 193
    assert m["stepMinimum"]["distance"] >= m["thickness"] - 1.e-6
    return data


def solve(nodes, mixed, swapped=False):
    take = rig.solve(nodes[::-1] if swapped else nodes)
    assert read(take.directory/"pair.json")["schemaVersion"] == (3 if mixed else 1)
    info = take.result.mapping
    opts = read(take.directory/"simulation"/"job.json")
    assert info["schemaVersion"] == (2 if mixed else 1)
    assert len(opts["physics"]["colliders"]) == 1
    if mixed:
        assert opts["schemaVersion"] == 9
        first, second = info["members"]
        assert opts["physics"]["material"] == first["material"]
        assert opts["physics"]["secondMaterial"] == dict(second["material"], vertexBase=357, faceBase=640)
        assert first["material"] != second["material"]
    else:
        assert opts["schemaVersion"] == 5 and "secondMaterial" not in opts["physics"]
    return take, positions(take, nodes)


def compare(take, nodes):
    from pyrrha_physics.layer_capture import Capture
    cap = Capture(*nodes, compare=True)
    cap.begin()
    while not cap.advance():
        pass
    return take.result.matches(cap.fingerprints)


def max_change(x, y):
    return max(abs(p-q)*1000 for a,b in zip(x,y) for u,v in zip(a,b) for p,q in zip(u,v))


def edge_height(values):
    return sum(values[-1][-50::3])*1000/17


def curvature(frames):
    edge = [om.MVector(*frames[-1][k:k+3]) for k in range(24, 357*3, 51)]
    axes = [b-a for a,b in zip(edge, edge[1:])]
    return max(2*(u.normal()-v.normal()).length()/(u.length()+v.length()) for u,v in zip(axes, axes[1:]))


def test(project):
    from pyrrha_physics import scene, layer_capture
    nodes, support = build()
    lower, upper = nodes
    for gap in (.5, 1., 1.001):
        c.setAttr("Upper.ty", (gap-10)*.1)
        r = layer_capture.inspect(*nodes)
        assert r["clear"] == (gap > 1.) and r["layersClear"] == r["clear"]
        assert all(row["clear"] for row in r["contacts"])
        assert 0 <= r["firstFace"] < 640 and 0 <= r["secondFace"] < 640
    c.setAttr("Upper.ty", 0.)
    first, reference = solve(nodes, False)
    swapped, control = solve(nodes, False, True)
    assert swapped.result.mapping["combinedInputHash"] == first.result.mapping["combinedInputHash"]
    assert max_change(reference, control) < .5
    c.setAttr(upper+".thicknessMm", .6)
    assert not compare(first, nodes)
    start = layer_capture.inspect(*nodes)
    assert abs(start["requiredMm"]-.8) < 1.e-9
    for row, expected in zip(start["contacts"], (1., .8)):
        assert abs(row["requiredMm"]-expected) < 1.e-9
    thin, layers = solve(nodes, True, True)
    assert abs(edge_height(layers[0])-edge_height(reference[0])) < .05
    assert .14 < edge_height(reference[1])-edge_height(layers[1]) < .26
    assert thin.result.mapping["stepMinimum"]["distance"] < first.result.mapping["stepMinimum"]["distance"] - .0001
    c.setAttr("Upper.overrideEnabled", 1)
    c.setAttr("Upper.overrideColor", 17)
    assert compare(thin, nodes)
    relative = "cache/pyrrha/%s/result.json" % thin.jobs[0]
    assert c.pyrAttachLayers(relative) == thin.directory.name
    c.currentTime(48)
    path = (project/"materials.mb").as_posix()
    c.file(rename=path)
    c.file(save=True, type="mayaBinary", force=True)
    c.file(path, open=True, force=True)
    for node,expected in zip(nodes, layers):
        cache = scene.cache_for(node)
        assert c.getAttr(cache+".layerGroup") == thin.directory.name
        mesh = c.listConnections(cache+".outMesh", shapes=True, d=True, s=False)[0]
        point = c.pointPosition(mesh+".vtx[356]", world=True)
        assert max(abs(100*p-q) for p,q in zip(expected[-1][-3:], point)) < .00002
        assert c.getAttr(cache+".outStatus") == "cache"
    c.currentTime(0)
    c.setAttr(upper+".thicknessMm", 1.)
    assert not compare(thin, nodes)
    mat = scene.material_for(upper)
    bend = mat+".bending"
    c.setAttr(bend, .25*c.getAttr(bend))
    _, flexible = solve(nodes, True)
    assert curvature(flexible[1]) > 1.15*curvature(reference[1])
    c.setAttr(mat+".arealDensity", 320.)
    c.setAttr(mat+".stretch", 45000.)
    c.setAttr(mat+".shear", 50.)
    take, extra = solve(nodes, True)
    assert max_change(flexible, extra) > .1
    reversed_nodes, _ = build(reverse=True)
    c.setAttr(reversed_nodes[1]+".thicknessMm", .6)
    _, other = solve(reversed_nodes, True)
    assert max_change(layers, other) < .5
    print("Paired CUDA materials verified, terminal heights (mm)", list(map(edge_height,layers)))


if __name__ == "__main__":
    run(test)
