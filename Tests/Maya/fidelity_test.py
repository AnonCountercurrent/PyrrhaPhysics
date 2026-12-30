"""Keep corner associations and check dense position sequences against independent references."""
from collections import Counter

from maya import cmds
from maya.api import OpenMaya as om

from fixture import run, swatch
from playback import diagnostic
from sequence_test import rejects, same_scene
from wrap import wrapped, original
import fit_rig
import ribbon_rig


def shading():
    from pyrrha_physics.fidelity import snapshot, differences
    for partial in (True,False):
        swatch()
        cmds.currentTime(1)
        cloth = cmds.pyrCreateCloth()
        plane = cmds.polyPlane(width=9,height=9,subdivisionsX=3,subdivisionsY=2,constructionHistory=False)[0]
        cmds.setAttr(plane+".ty",10)
        cmds.sets(plane,edit=True,remove="initialShadingGroup")
        if partial:
            cmds.sets(plane+".f[0:2]",edit=True,forceElement="initialShadingGroup")
        recorded = snapshot(plane)
        assert recorded["materials"].count(None)==(3 if partial else 6)
        cmds.select(plane)
        node = cmds.pyrBindWrap(cloth=cloth)
        for name in (original(node),wrapped(node)):
            assert not differences(recorded,snapshot(name))


def corners():
    from pyrrha_physics.fidelity import snapshot, differences
    obj,_ = ribbon_rig.decorate()
    name = cmds.listRelatives(obj,shapes=True,fullPath=True)[0]
    mesh = om.MFnMesh(om.MSelectionList().add(name).getDagPath(0))
    before = snapshot(obj)

    def changed():
        return {d["kind"]:d for d in differences(before,snapshot(name))}

    chart = "Turns"
    u,v = mesh.getUVs(chart)
    counts,ids = mesh.getAssignedUVs(chart)
    # A bijection of UV IDs leaves all corner associations unchanged.
    mesh.setUVs(list(reversed(u)),list(reversed(v)),chart)
    mesh.assignUVs(counts,[len(u)-i-1 for i in ids],chart)
    assert not changed()
    mesh.setUVs(u,v,chart)
    mesh.assignUVs(counts,ids,chart)
    mesh.setUV(ids[0],u[ids[0]]+.01,v[ids[0]],chart)
    item = changed()["uv"]
    assert item["face"]==0 and item["corner"]==0 and item["error"]>.009
    mesh.setUV(ids[0],u[ids[0]],v[ids[0]],chart)
    # Preserve coordinates but split a shared corner into a second ID.
    duplicate = list(ids).index(ids[1],2)
    split = list(ids)
    split[duplicate] = len(u)
    mesh.setUVs(list(u)+[u[ids[1]]],list(v)+[v[ids[1]]],chart)
    mesh.assignUVs(counts,split,chart)
    diff = changed()
    assert set(diff)=={"seam"} and diff["seam"]["face"]==duplicate//4, diff
    mesh.assignUVs(counts,ids,chart)
    mesh.setCurrentUVSetName(chart)
    assert set(changed())=={"active"}
    mesh.setCurrentUVSetName("map1")
    cmds.sets(name+".f[32]",edit=True,forceElement="RibbonMat1SG")
    assert changed()["material"]==dict(kind="material",face=32,count=1)
    edge = next(i for i in range(mesh.numEdges) if mesh.isEdgeSmooth(i))
    mesh.setEdgeSmoothing(edge,False)
    mesh.cleanupEdgeSmoothing()
    assert "edge" in changed()
    mesh.lockVertexNormals([11])
    assert "locks" in changed()
    exchanged = list(before["corners"])
    exchanged[1],exchanged[2] = exchanged[2],exchanged[1]
    assert differences(before,dict(before,corners=tuple(exchanged)))==[dict(kind="order",face=0,corner=1)]


def ribbon(project):
    from pyrrha_physics import fidelity, sequence
    from pyrrha_sequence import Sequence
    r = ribbon_rig.build(144,3,physics=False)
    recorded = fidelity.snapshot(r["display"],points=True)
    assert recorded["vertices"]==4913 and len(recorded["corners"])==16128
    assert {k:v["count"] for k,v in recorded["uv"].items()}==dict(map1=4913,Weave=4913,Turns=4947)
    assert sorted(Counter(recorded["materials"]).values())==[288,288,3456]
    path = diagnostic("display")
    cmds.select(r["display"])
    node = cmds.pyrBindWrap(cloth=r["cloth"],materialPoint=ribbon_rig.supports(r))
    result = wrapped(node)
    for mesh in (original(node),result):
        assert not fidelity.differences(recorded,fidelity.snapshot(mesh,points=True))
    cmds.pyrAttachCache(path)
    cmds.currentTime(3)
    assert cmds.getAttr(node+".outStatus")=="wrap"
    assert fidelity.differences(recorded,fidelity.snapshot(result,points=True))[0]["kind"]=="points"
    del recorded["xyz"]
    scene = (project/"corners.mb").as_posix()
    cmds.file(rename=scene)
    cmds.file(save=True,type="mayaBinary")
    cmds.file(scene,open=True,force=True)
    for mesh in (original(node),result):
        assert not fidelity.differences(recorded,fidelity.snapshot(mesh))
    for uv in ("map1","Weave","Turns"):
        path = sequence.export(node,uv_set=uv,include_bind_pose=True,allow_unchecked=True)
        data = Sequence(path)
        assert len(data.mesh.uv_ids)==16128 and len(data.mesh.uv)==2*recorded["uv"][uv]["count"]
        receipt = fidelity.readback(path)
        assert receipt["passed"] and receipt["uv"]==uv and receipt["points"]==5*4913
    cmds.setAttr(node+".envelope",.5)
    receipt = fidelity.readback(path)
    assert not receipt["passed"] and receipt["first"]["role"]=="motion",receipt


def animation(start):
    from pyrrha_physics import fidelity, sequence
    from pyrrha_sequence import Sequence
    from pyrrha_sequence.measure import compare
    r = fit_rig.build(start)
    initial = fidelity.snapshot(r["panel"],skin=True)
    assert len(initial["skin"])==1 and len(initial["skin"][0][2])==2
    cloth = cmds.pyrCreateCloth()
    job = diagnostic("keys"+str(start))
    cmds.select(r["target"])
    node = cmds.pyrBindWrap(cloth=cloth,maxDistanceMm=40)
    cmds.setAttr(node+".envelope",0.)
    cmds.pyrAttachCache(job)
    cmds.currentTime(4.5)
    assert cmds.getAttr(node+".outStatus")=="wrap"
    expected = r["expected"]
    bind = start,expected[start]
    for space in ("world","object"):
        path = sequence.export(node,include_bind_pose=True,space=space,allow_unchecked=True)
        before = same_scene()
        receipt = fidelity.readback(path,frames=(start,24))
        assert receipt["passed"] and receipt["bind"]==start and receipt["points"]==117*(26-start)
        assert before==same_scene()
        data = Sequence(path)
        known = compare(data,start,24,expected.__getitem__,bind)
        assert known["passed"] and known["worst"]["mm"]<.0001, known
        rejects(lambda: compare(data,start,23,expected.__getitem__,bind))
        rejects(lambda: compare(data,start,24,expected.__getitem__))
        rejects(lambda: fidelity.readback(path,frames=(start,23)))
        shifted = compare(data,start,24,lambda t:expected[min(t+1,24)],bind)
        assert shifted["first"]["frame"]==start and shifted["first"]["role"]=="motion"
        moved = compare(data,start,24,lambda t:[x+.05 if i%3==1 else x for i,x in enumerate(expected[t])],bind)
        assert 49.999<moved["worst"]["mm"]<50.001
        def swapped(t):
            points = expected[t]
            return points[3:6]+points[:3]+points[6:] if t==17 else points
        order = compare(data,start,24,swapped,bind)
        assert order["first"]["frame"]==17 and order["first"]["vertex"]==0 and order["failures"]==2
        if start==0:
            wrong_rest = compare(data,start,24,expected.__getitem__,(start,expected[-1]))
            assert wrong_rest["first"]["role"]=="bindInput"
    assert not fidelity.differences(initial,fidelity.snapshot(r["panel"],skin=True))
    cmds.skinPercent(r["skin"],r["panel"]+".vtx[0]",transformValue=[(r["tip"],1.)])
    assert fidelity.differences(initial,fidelity.snapshot(r["panel"],skin=True))==[dict(kind="skin")]


def test(project):
    shading()
    corners()
    ribbon(project)
    animation(0)
    animation(-1)


if __name__ == "__main__":
    run(test)
