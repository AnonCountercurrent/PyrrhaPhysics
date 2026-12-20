"""Inspect actual scene surfaces on a wrapped polygon mesh."""
import json

from maya import cmds
from fixture import expect_error, only, output, run, swatch
from playback import diagnostic
from wrap import close, points, properties, wrapped


def body(name,y):
    tr = cmds.polyPlane(n=name, sx=1, sy=1, width=24, height=24)[0]
    cmds.polyTriangulate(tr,constructionHistory=True)
    cmds.setAttr(tr+".translateY",y)
    return tr,cmds.listRelatives(tr,s=True,noIntermediate=True)[0]


def state(node,expected=None):
    report = json.loads(cmds.getAttr(node+".outContactReport"))
    actual = cmds.getAttr(node+".outContact")
    assert actual==report["state"],(actual,report)
    if expected is not None:
        assert actual==expected,(expected,report)
    return report


def test(project):
    tr,_ = swatch()
    cmds.pyrCreateCloth()
    first = diagnostic("first")
    target = cmds.polyPlane(n="Skinned",sx=2,sy=1,width=8,height=8)[0]
    cmds.setAttr(target+".translateY",10)
    cmds.select(target)
    w = cmds.pyrBindWrap()
    result = wrapped(w)
    props = properties(result)
    assert state(w,"unchecked")
    def configure(mode="inspect",**options):
        return cmds.pyrSetWrapContacts(node=w,mode=mode,**options)
    expect_error(configure)
    a,shape = body("Floor",31.96)
    far,far_shape = body("Other",20)
    expect_error(lambda: configure(surface=target))
    expect_error(lambda: configure(surface=output()))
    expect_error(lambda: configure(surface=[a,a]))
    expect_error(lambda: configure("correct",surface=a))
    expect_error(lambda: configure("correct",surface=a,limitMm=-1))
    expect_error(lambda: configure("off",surface=a))
    expect_error(lambda: configure("inspect",surface=a,limitMm=3))
    assert configure(surface=[a,far])==2
    assert state(w,"unchecked")
    cmds.pyrAttachCache(first)
    cmds.currentTime(3)
    close0 = points(result)
    assert all(abs(p.y-32)<0.0001 for p in close0)
    data = state(w,"tooClose")
    assert abs(data["bodies"][0]["before"]["mm"]-0.4)<0.001
    assert data["bodies"][1]["display"]["mm"]>100
    assert data["bodies"][0]["before"]["polygon"] in (0,1)
    # A nominal separation just below the requested gap cannot be
    # approved after rounding either world-space array to floats.
    cmds.setAttr(a+".translateY",close0[0].y-0.1+1e-7)
    near = state(w,"tooClose")
    assert near["bodies"][0]["display"]["lowerMm"] < 1
    for mode in ("off","parallel"):
        cmds.evaluationManager(mode=mode)
        cmds.setAttr(a+".translateY",31.8)
        state(w,"clear")
        cmds.setAttr(a+".translateY",32)
        # Deliberately cross the display. Equal authored heights can
        # differ by a float ULP after the world-space round trip.
        cmds.setAttr(a+".rotateX",0.15)
        state(w,"intersection")
        cmds.setAttr(a+".rotateX",0)
        cmds.setAttr(a+".translateY",31.96)
        state(w,"tooClose")
    assert configure("correct",surface=a,gapMm=1,limitMm=0.3)==1
    assert state(w,"limit")["maxMm"]==0
    close(points(result),close0)
    assert configure("correct",surface=a,limitMm=3)==1
    verified = state(w,"adjusted")
    assert 0.6 <= verified["maxMm"] < 0.61
    assert verified["bodies"][0]["display"]["mm"]>=1
    assert cmds.getAttr(w+".outStatus")=="adjusted"
    corrected = points(result)
    assert all(32.06 < p.y < 32.061 for p in corrected)
    assert properties(result)==props
    cmds.undo()
    state(w,"limit")
    close(points(result),close0)
    cmds.redo()
    state(w,"adjusted")
    close(points(result),corrected)
    cmds.currentTime(1)
    cmds.setAttr(a+".translateY",9.96)
    state(w,"adjusted")
    cmds.setAttr(w+".weights",[0,1,1,1,1,1],type="doubleArray")
    state(w,"locked")
    assert all(abs(p.y-10)<1e-5 for p in points(result))
    cmds.setAttr(w+".weights",[1]*6,type="doubleArray")
    cmds.setAttr(w+".envelope",0)
    state(w,"locked")
    cmds.setAttr(w+".envelope",1)
    state(w,"adjusted")
    cmds.currentTime(3)
    cmds.setAttr(a+".translateY",31.96)

    cmds.connectAttr(far_shape+".outMesh",w+".obstacleMesh[0]",force=True)
    assert "replaced" in state(w,"invalid")["reason"]
    close(points(result),close0)
    cmds.undo()
    state(w,"adjusted")
    cmds.polyNormal(a,normalMode=0,constructionHistory=True)
    assert "topology" in state(w,"invalid")["reason"]
    cmds.undo()
    state(w,"adjusted")
    cmds.select(a)
    coll = cmds.pyrCreateCollider()
    assert configure()==1
    state(w,"tooClose")
    cmds.setAttr(coll+".enabled",False)
    expect_error(configure)
    state(w,"tooClose")
    cmds.setAttr(coll+".enabled",True)
    configure("correct",limitMm=3)
    a = cmds.rename(a,"MovingFloor")
    assert state(w,"adjusted")
    for ext,kind in (("ma","mayaAscii"),("mb","mayaBinary")):
        path = (project/("checked."+ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True,type=kind)
        cmds.file(new=True,force=True)
        cmds.file(path,open=True,force=True)
        cmds.currentTime(3)
        assert state(w,"adjusted")
        close(points(result),corrected)
    cmds.setAttr(only("pyrCache")+".enabled",False)
    state(w,"unchecked")
    cmds.setAttr(only("pyrCache")+".enabled",True)
    state(w,"adjusted")
    cmds.delete(a)
    state(w,"invalid")
    close(points(result),close0)
    cmds.undo()
    state(w,"adjusted")
    assert configure("off")==0
    state(w,"unchecked")
    assert not cmds.listConnections(w+".obstacleMesh",s=True,d=False)
    close(points(result),close0)
    cmds.undo()
    state(w,"adjusted")
    close(points(result),corrected)


if __name__ == "__main__":
    run(test)
