"""Trace both ways, blend in mm, reject stale edits, verify seams and detect wrong turns."""
import math
from maya import cmds
from maya.api import OpenMaya as om

from fixture import run
from layer_task import rejected
from ribbon_rig import build
from ribbon_take import displays


def grid():
    from pyrrha_physics.material_strip import trace
    # Shuffled vertices, opposite diagonals. No dependence on original vertex numbering.
    rows = [[2,4,0],[1,3,5]]
    triangles = [0,5,3,0,3,4,4,3,2,2,3,1]
    result,cells = trace(6,triangles,[2,0,4])
    assert [list(reversed(row)) for row in rows]==result and len(cells)==2
    for edge in ([0,2],[2,2,4],[4,3],[1,5,4],[1,3,2]):
        rejected(lambda:trace(6,triangles,edge))
    rejected(lambda:trace(6,triangles[:-3],rows[0]))
    rejected(lambda:trace(6,triangles+triangles[:3],rows[0]))
    rejected(lambda:trace(6,triangles[:3]+[0,4,3]+triangles[6:],rows[0]))


def author():
    from pyrrha_physics import ribbon as band,scene
    r = build(144,display=False)
    cloth = r["cloth"]
    edge = list(range(7))
    z = band.Strip(cloth,edge,list(range(1008,1015)))
    assert len(z.rows)==145 and z.fixed==set(edge) and abs(z.mm[-1]-1492.85)<.01
    assert abs(z.arc[84]-.570393)<.00001 and abs(z.arc[84]-84./144)>.01
    reverse = band.Strip(cloth,z.rows[-1])
    assert reverse.rows==z.rows[::-1] and abs(reverse.arc[60]+z.arc[84]-1)<1.e-6
    rejected(lambda:band.Strip(cloth,z.rows[1]))
    rejected(lambda:band.Strip(cloth,edge,z.rows[-2]))
    rejected(lambda:band.schedule(0.,1.,257,(4,14,4)))
    target = cmds.createNode("transform",name="Carrier")
    start = cmds.ls(sl=True,long=True)
    curve = band.schedule(0.,1.,4,(12,36,4))
    smooth = band.preview(z,target,curve,transition_mm=40.,edge_weight=.3)
    assert smooth["points"]==1008 and not smooth["overlap"] and smooth["mixed"]
    assert len(band.preview(z,target,band.schedule(0.,1.,4,(16,16,4)))["channels"])==1
    rejected(lambda:band.preview(z,target,curve+curve))
    rejected(lambda:band.preview(z,target,band.schedule(.5,.500001,2)))
    rejected(lambda:band.preview(z,target,curve,transition_mm=400.))
    cmds.currentTime(1)
    rejected(lambda:band.apply(smooth))
    cmds.currentTime(0)
    cmds.setAttr(target+".tx",1.)
    rejected(lambda:band.apply(smooth))
    cmds.setAttr(target+".tx",0.)
    assert cmds.ls(sl=True,long=True)==start and not scene.constraints(cloth)
    nodes = band.apply(smooth)
    assert len(nodes)==4 and cmds.ls(sl=True,long=True)==start
    values = [cmds.getAttr(k+".weights") for k in nodes]
    for i,total in enumerate(map(sum,zip(*values))):
        expected = 0 if i<7 else 1.-.7*abs(2.*(i%7)/6.-1.)
        assert abs(total-expected)<1.e-5,(i,total)
    assert abs(cmds.getAttr(nodes[-1]+".strength",time=14)-.5)<1.e-6
    cmds.undo()
    assert not scene.constraints(cloth)
    cmds.redo()
    assert set(nodes)==set(scene.constraints(cloth))
    band.retime(nodes[0],37,48)
    assert cmds.keyframe(nodes[0]+".strength",q=True,timeChange=True)==[37,48]
    assert [cmds.getAttr(k+".weights") for k in nodes]==values
    cmds.undo()
    assert cmds.keyframe(nodes[0]+".strength",q=True,timeChange=True)==[36,40]
    occluded = band.preview(z,target,band.schedule(z.arc[76],z.arc[81]),"grab",approach=(35.,1))
    assert len(occluded["overlap"])==35 and len(occluded["exposure"]["hits"])>=20
    rejected(lambda:band.apply(occluded))
    exposed = band.preview(z,target,band.schedule(z.arc[136],1.),"grab",approach=(35.,1))
    assert not exposed["exposure"]["hits"]
    assert len(scene.constraints(cloth))==4
    # Inject a failure on the second channel after the first is completely wired.
    from unittest.mock import patch
    more = band.preview(z,target,curve)
    write = band._key
    def fail_second(node,keys):
        if len(scene.constraints(cloth))==6:
            raise RuntimeError("interrupted")
        write(node,keys)
    with patch.object(band,"_key",fail_second):
        rejected(lambda:band.apply(more),"interrupted")
    assert set(nodes)==set(scene.constraints(cloth)) and cmds.ls(sl=True,long=True)==start


def wrong_turn():
    from pyrrha_physics.ribbon import Strip
    r = build()
    z = Strip(r["cloth"],list(range(7)))
    path = om.MSelectionList().add(cmds.listRelatives(r["display"],shapes=True)[0]).getDagPath(0)
    mesh = om.MFnMesh(path)
    xyz = mesh.getPoints()
    moved = set()
    for i in range(38,58):
        for j in range(6,11):
            k = 13*i+j
            moved.add(k)
            a = math.tau*i/128.
            xyz[k] = xyz[k]+om.MVector(.35*math.sin(a),0,.35*math.cos(a))
    mesh.setPoints(xyz)
    expected = []
    for t,v in r["samples"]:
        x = t*144
        i = min(143,int(x))
        expected.append((z.arc[i]+(x-i)*(z.arc[i+1]-z.arc[i]),v))
    for mode,node in displays(r,z).items():
        data = z.anchors(node,expected)
        assert len(data)==4913
        wrong = {d["vertex"] for d in data if d["arcErrorMm"]>300}
        assert wrong==(moved if mode=="nearest" else set()),(mode,len(wrong))
        if mode=="material":
            assert max(d["arcErrorMm"] for d in data)<1.e-7
        if mode=="region":
            assert max(d["arcErrorMm"] for d in data)<.05


def test(project):
    grid()
    author()
    wrong_turn()


if __name__=="__main__":
    run(test)
