"""Validate, compare and replace displayed constraint positions without rebinding the target."""
import json
import math

from maya import cmds
from colliders import capture
from constraints import key, uid
from fixture import expect_error, only, output, run, swatch
from playback import diagnostic


def preview(node, **options):
    return json.loads(cmds.pyrRebindConstraint(constraint=node, **options))


def replace(node, initial):
    return preview(node,confirm=initial["token"])


def fixture():
    root, shape = swatch()
    cloth = cmds.pyrCreateCloth()
    cmds.currentTime(1)
    cmds.pyrBindRest(noFixed=True)
    cmds.currentTime(2)
    cmds.select(output()+".vtx[0:1]")
    grab = cmds.pyrCreateConstraint(kind="grab")
    hand = cmds.spaceLocator(name="controller")[0]
    key(hand+".rotateZ",[(1,0),(2,45),(3,-15)])
    key(grab+".strength",[(1,0),(2,1),(3,0)])
    cmds.pyrPickTarget(constraint=grab,target=hand)
    cmds.select(output()+".vtx[1]")
    cmds.pyrSetWeights(node=grab,selectedVertices=True,value=.25)
    pin = cmds.pyrCreateConstraint(kind="pin")
    cmds.select(grab)
    return root,shape,cloth,grab,hand,pin


def inputs(project):
    root,source,cloth,grab,hand,pin = fixture()
    attr = grab+".bindPositions"
    old = cmds.getAttr(attr)
    def fixed():
        return (uid(grab), cmds.getAttr(grab+".weights"),cmds.getAttr(grab+".bindFrame"),
                cmds.getAttr(grab+".bindInverse"),cmds.listConnections(grab+".targetMatrix"),
                cmds.keyframe(grab+".strength",q=True,valueChange=True),
                cmds.keyframe(grab+".strength",q=True,timeChange=True),cmds.getAttr(pin+".bindPositions"))
    immutable = fixed()
    cmds.flushUndo()
    before = preview(grab)
    assert before["kind"]=="grab" and before["source"]=="input" and before["bindFrame"]==2
    assert before["target"]==uid(hand) and before["cloth"]==uid(cloth)
    assert before["editable"] and not before["changed"]
    assert before["currentTargets"]["maxMm"]<.001
    assert replace(grab,before)==before and cmds.undoInfo(q=True,undoQueueEmpty=True)
    expect_error(lambda:preview(cloth))
    expect_error(lambda:preview(grab,confirm=""))
    cmds.currentTime(1.75)
    expect_error(lambda:preview(grab))
    cmds.currentTime(2)
    cmds.setAttr(root+".translateX",.3)
    cmds.setKeyframe(source+".pnts[0].pnty",time=2,value=3.4)
    cmds.setAttr(hand+".translateZ",.6)
    digest = capture()
    cmds.flushUndo()
    plan = preview(grab)
    assert plan["changed"] and plan["all"]["count"]==4
    assert plan["weighted"]["count"]==2 and plan["full"]["count"]==1
    assert plan["weighted"]["vertex"]==0 and abs(plan["weighted"]["maxMm"]-5)<.001
    assert abs(plan["weighted"]["rmsMm"]-math.sqrt((25+9*.25)/1.25))<.001
    assert abs(plan["currentTargets"]["maxMm"]-math.sqrt(61))<.001
    assert abs(plan["proposedTargets"]["maxMm"]-6)<.001
    assert cmds.getAttr(attr)==old and cmds.undoInfo(q=True,undoQueueEmpty=True)
    assert replace(grab,plan)==plan
    new = cmds.getAttr(attr)
    assert new!=old and immutable==fixed() and cmds.ls(sl=True)==[grab] and cmds.currentTime(q=True)==2
    assert not preview(grab)["changed"] and preview(grab)["currentTargets"]==plan["proposedTargets"]
    expect_error(lambda:replace(grab,plan))
    cmds.undo()
    assert cmds.getAttr(attr)==old and preview(grab)==plan
    cmds.redo()
    assert cmds.getAttr(attr)==new and fixed()==immutable
    changed = capture()
    assert digest!=changed
    for suffix,kind in (("ma","mayaAscii"),("mb","mayaBinary")):
        file = (project/("rebound."+suffix)).as_posix()
        cmds.file(rename=file)
        cmds.file(save=True,type=kind)
        cmds.file(new=True,force=True)
        cmds.file(file,open=True,force=True)
        cmds.currentTime(2)
        assert uid(grab)==plan["constraint"] and capture()==changed
        assert preview(grab)["all"]["maxMm"]<.001
    check = preview(pin)
    assert check["kind"]=="pin" and check["target"]=="" and check["changed"]
    assert replace(pin,check)==check
    assert not preview(pin)["changed"]
    cmds.undo()
    assert preview(pin)==check


def stale():
    root,source,cloth,grab,hand,pin = fixture()
    cmds.setAttr(root+".translateX",.5)
    other = cmds.spaceLocator()[0]
    plan = preview(grab)
    original = cmds.getAttr(grab+".bindPositions")
    for change in (lambda:cmds.setAttr(root+".translateZ",1),
                   lambda:cmds.setAttr(hand+".translateY",1),
                   lambda:cmds.setAttr(hand+".scaleZ",0),
                   lambda:cmds.pyrSetWeights(node=grab,value=.8,allVertices=True),
                   lambda:cmds.setAttr(grab+".boundTopology","broken",type="string"),
                   lambda:cmds.disconnectAttr(cloth+".message",grab+".cloth"),
                   lambda:cmds.connectAttr(other+".worldMatrix[0]",grab+".targetMatrix",force=True),
                   lambda:cmds.delete(hand)):
        change()
        expect_error(lambda:replace(grab,plan))
        assert cmds.getAttr(grab+".bindPositions")==original
        cmds.undo()
        assert preview(grab)==plan
    for locked in (grab,grab+".bindPositions"):
        fn = cmds.lockNode if locked==grab else cmds.setAttr
        fn(locked,lock=True)
        frozen = preview(grab)
        assert not frozen["editable"]
        expect_error(lambda:replace(grab,frozen))
        fn(locked,lock=False)
    cmds.pyrSetWeights(node=grab,allVertices=True,value=0)
    empty = preview(grab)
    assert empty["weighted"]=={"count":0}
    expect_error(lambda:replace(grab,empty))
    cmds.undo()
    cmds.select(output()+".vtx[2]")
    link = cmds.pyrCreateConstraint(kind="attach")
    expect_error(lambda:preview(link))
    cmds.pyrPickTarget(constraint=link,target=other)
    cmds.setAttr(root+".translateZ",1)
    initial = preview(link)
    expect_error(lambda:replace(link,plan))
    assert initial["kind"]=="attach" and replace(link,initial)==initial
    generator = cmds.ls(cmds.listHistory(source),type="polyPlane")[0]
    cmds.polyPlane(generator,edit=True,subdivisionsX=2)
    expect_error(lambda:preview(link))


def cached(project):
    _,_,cloth,grab,_,_ = fixture()
    cmds.currentTime(2.5)
    cmds.select(output()+".vtx[2]")
    pin = cmds.pyrCreateConstraint(kind="pin")
    file = diagnostic("bindingCheck")
    cmds.pyrAttachCache(file,cloth=cloth)
    cache = only("pyrCache")
    assert cmds.currentTime(q=True)==2.5
    plan = preview(pin)
    assert plan["source"]=="cache" and plan["sampleFrame"]==2 and plan["job"]=="bindingCheck"
    assert plan["cacheSubsteps"]==0 and plan["sceneSubsteps"]==4
    assert replace(pin,plan)==plan and not preview(pin)["changed"]
    cmds.undo()
    assert preview(pin)==plan
    cmds.currentTime(2)
    first = preview(grab)
    assert abs(first["weighted"]["rmsMm"]-10)<.001
    old = cmds.getAttr(grab+".bindPositions")
    cmds.setAttr(cache+".enabled",False)
    expect_error(lambda:replace(grab,first))
    cmds.setAttr(cache+".enabled",True)
    assert first==preview(grab)
    output_file = (project/file).parent/"output/positions.bin"
    saved = output_file.read_bytes()
    output_file.write_bytes(saved[:-1]+bytes([saved[-1]^1]))
    expect_error(lambda:replace(grab,first))
    assert old==cmds.getAttr(grab+".bindPositions")
    output_file.write_bytes(saved)
    assert first==preview(grab)
    assert replace(grab,first)==first and cmds.getAttr(cache+".manifestPath")==file
    assert cmds.getAttr(cache+".outStatus")=="cache"
    assert not preview(grab)["changed"] and saved==output_file.read_bytes()


def test(project):
    inputs(project)
    stale()
    cached(project)


if __name__=="__main__":
    run(test)
