"""Inspect the first sample without launching a worker, touching playback or saving a job."""
import math

from maya import cmds
from maya.api import OpenMaya as om

from fixture import run, expect_error, output
from sag_free import setup


def vertices():
    selected = om.MGlobal.getActiveSelectionList()
    assert selected.length()==1
    path,component = selected.getComponent(0)
    assert component.apiType()==om.MFn.kMeshVertComponent
    return path.fullPathName(),list(om.MFnSingleIndexedComponent(component).getElements())


def layers(support):
    cmds.file(new=True,force=True)
    cmds.currentUnit(linear="cm",time="ntsc")
    cmds.currentTime(1)
    # Two large, disconnected triangles. No local altitude warning can
    # find the tight fold between these surfaces.
    mesh = om.MFnMesh()
    points = [om.MPoint(x,y,z) for y in (0,.125) for x,z in ((0,0),(2,0),(0,2))]
    mesh.create(points,[3,3],[0,2,1,3,5,4])
    cmds.select(mesh.fullPathName())
    cloth = cmds.pyrCreateCloth()
    cmds.select(output()+".vtx[0]",output()+".vtx[3]",replace=True)
    assert cmds.pyrBindRest()==2
    cmds.setAttr(cloth+".initialization",2)
    cmds.setAttr(cloth+".selfContact",True)
    cmds.setAttr(cloth+".thicknessMm",1.)
    cmds.select(cloth)
    info = support.inspect(cloth)
    assert info["clear"] and not info["bodies"]
    assert info["self"]["pairs"]==1 and info["self"]["conflicts"]==0
    assert abs(info["self"]["marginMm"]-.25)<1.e-5
    previous = support.Location(info)
    cmds.setAttr(cloth+".thicknessMm",1.5)
    bad = support.inspect(cloth)
    assert not bad["clear"] and bad["self"]["conflicts"]==1
    assert not support.passed(bad) and "mm" in support.summary(bad)
    expect_error(lambda:previous.select("self"))
    support.Location(bad).select("self")
    selected = om.MGlobal.getActiveSelectionList()
    path,component = selected.getComponent(0)
    assert selected.length()==1 and path.fullPathName()==bad["result"]
    assert component.apiType()==om.MFn.kMeshPolygonComponent
    assert sorted(om.MFnSingleIndexedComponent(component).getElements())==[0,1]
    cmds.undo()
    cmds.setAttr(cloth+".selfContact",False)
    assert "self" not in support.inspect(cloth)


def test(project):
    from pyrrha_physics import support,scene
    cloth,tray,collider = setup()
    cmds.setAttr(cloth+".initialization",2)
    cmds.setKeyframe(tray+".translateY",time=0,value=0.)
    cmds.setKeyframe(tray+".translateY",time=5,value=-2.)
    cmds.currentTime(5)
    cmds.select(cloth)
    path = project/"check.mb"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    previous = cmds.undoInfo(q=True,undoName=True)
    info = support.inspect(cloth)
    assert cmds.currentTime(q=True)==5 and cmds.ls(sl=True)==[cloth]
    assert not cmds.file(q=True,modified=True) and previous==cmds.undoInfo(q=True,undoName=True)
    assert support.passed(info) and info["pins"]==info["drives"]==0 and info["parts"]==1
    assert info["self"]["pairs"]==0 and "gapMm" not in info["self"]
    body, = info["bodies"]
    assert body["candidates"]==36 and "candidateVertices" not in body
    assert abs(body["marginMm"]-.49)<.0001
    assert body["colliderId"]==cmds.ls(collider,uuid=True)[0]
    assert math.isclose(body["reactionY"],-info["gravityForceY"],rel_tol=1e-8)
    point = support.Location(info)
    point.select("candidates",0)
    assert cmds.currentTime(q=True)==0 and vertices()==(info["result"],list(range(36)))
    cmds.undo()
    assert cmds.ls(sl=True)==[cloth]
    cmds.currentTime(5)
    # Edit a key at a different frame. Re-reading a cached DG context must
    # not keep the former support or select obsolete indices.
    cmds.setKeyframe(tray+".translateY",time=0,value=-.2)
    moved = support.inspect(cloth)
    assert moved["clear"] and moved["unsupported"]==1, moved
    assert moved["firstUnsupported"]["vertices"]==36
    assert not support.passed(moved)
    expect_error(lambda:point.select("candidates",0))
    assert cmds.ls(sl=True)==[cloth]
    support.Location(moved).select("unsupported")
    assert vertices()==(info["result"],list(range(36)))
    cmds.setKeyframe(tray+".translateY",time=0,value=.08)
    cmds.currentTime(3)
    overlap = support.inspect(cloth)
    assert not overlap["clear"] and not support.passed(overlap)
    support.Location(overlap).select("faces",0)
    assert cmds.currentTime(q=True)==0
    selected = om.MGlobal.getActiveSelectionList()
    assert selected.length()==2
    for i,label in enumerate(("clothFace","colliderFace")):
        _,c = selected.getComponent(i)
        assert c.apiType()==om.MFn.kMeshPolygonComponent
        assert list(om.MFnSingleIndexedComponent(c).getElements())==[overlap["bodies"][0][label]]
    # Same names and UUIDs after a file reopen are not the same live objects.
    cmds.file(path.as_posix(),open=True,force=True)
    assert not point.current()
    expect_error(lambda:point.select("faces",0))
    cmds.setAttr(cloth+".initialization",1)
    assert support.passed(support.inspect(scene.current()))
    cmds.setAttr(collider+".enabled",False)
    expect_error(lambda:support.inspect(cloth))
    layers(support)
    assert not (project/"cache"/"pyrrha").exists()


if __name__=="__main__":
    run(test)
