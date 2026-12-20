"""Verify that a binding's editable map always uses target vertex IDs."""
from maya import cmds
from fixture import expect_error, output, run, swatch
from playback import diagnostic
from wrap import close, make_target, original, points, properties, shape, wrapped
from wrap_contacts import body, state


def setup():
    tr,_ = swatch()
    cmds.setAttr(tr+".scale",1.4,1,1.4)
    cloth = cmds.pyrCreateCloth()
    cmds.pyrAttachCache(diagnostic("wrap_paint"))
    _,model,_ = make_target("Outer")
    cmds.select(model)
    wrap = cmds.pyrBindWrap(cloth=cloth)
    cmds.currentTime(3)
    return tr,cloth,wrap


def values(w):
    return list(cmds.getAttr(w+".weights"))


def test(project):
    tr,cloth,w = setup()
    result = wrapped(w)
    raw = original(w)
    assert cmds.getAttr(w+".boundResultId")==cmds.ls(result,uuid=True)[0]
    props = properties(result)
    signature = cmds.getAttr(w+".bindingHash")
    binding = cmds.getAttr(w+".bindingData")
    old = points(raw)
    mapped = points(result)
    assert all(abs(p.y-32)<0.0001 for p in mapped)
    assert len(mapped)==12 and len(points(output()))==4
    cmds.select(output()+".vtx[3]")
    c = cmds.pyrCreateConstraint(kind="pin",cloth=cloth)
    saved = cmds.getAttr(c+".weights")
    cmds.pyrSetWeights(node=cloth,value=0.2,allVertices=True)
    initial = cmds.getAttr(cloth+".followWeights")

    def fill(value=0):
        return cmds.pyrSetWeights(node=w,value=value,allVertices=True)

    def stroke(face=0,u=0,v=0,**kw):
        return cmds.pyrBrushStroke(node=w,dabHit=[(face,u,v)],mode="replace",
                                   radiusCm=0.25,value=0.25,hardness=1,**kw)

    def invalid():
        before = values(w)
        expect_error(fill)
        expect_error(stroke)
        assert values(w)==before

    expect_error(lambda:cmds.pyrSetWeights(node=w,allVertices=True,value=0,resetTopology=True))
    assert fill()==12
    close(points(result),old)
    cmds.undo()
    close(points(result),mapped)
    cmds.redo()
    close(points(result),old)
    for selection in ([],[output()+".vtx[3]"],[result+".e[0]"],
                      [output()+".vtx[1]",result+".vtx[0]"]):
        cmds.select(selection,replace=True) if selection else cmds.select(clear=True)
        expect_error(lambda:cmds.pyrSetWeights(node=w,selectedVertices=True,value=1))
        expect_error(lambda:stroke(selectedOnly=True))

    # ID 11 is outside the simulation mesh. Use it on the target.
    cmds.select(result+".vtx[11]")
    assert cmds.pyrSetWeights(node=w,selectedVertices=True,value=1)==1
    close(points(result),list(old)[:11]+[mapped[11]])
    fill()
    counts,ids = shape(result).getTriangles()
    assert list(counts)==[2]*6
    for i in range(12):
        for local,(u,v) in enumerate(((0,0),(1,0),(0,1))):
            expected = [0.0]*12
            expected[ids[i*3+local]] = 0.25
            assert stroke(i,u,v)==1
            assert values(w)==expected,(values(w),expected)
            cmds.undo()
            assert not any(values(w))
    expect_error(lambda:stroke(12))
    expect_error(lambda:stroke(-1))
    assert stroke(selectedOnly=True)==0
    last = list(ids).index(11)
    assert stroke(last//3,int(last%3==1),int(last%3==2),selectedOnly=True)==1
    assert values(w)==[0.0]*11+[0.25]
    cmds.setAttr(w+".envelope",0.5)
    pos = points(result)[11]
    assert (pos-(old[11]+(mapped[11]-old[11])*0.125)).length()<0.0001
    cmds.setAttr(w+".envelope",1)
    cmds.currentTime(2)
    close(points(result)[:-1],points(raw)[:-1])
    assert cmds.getAttr(w+".bindingHash")==signature
    assert cmds.getAttr(w+".bindingData")==binding
    assert cmds.getAttr(cloth+".followWeights")==initial and cmds.getAttr(c+".weights")==saved

    _,other,_ = make_target("Tri")
    cmds.polyTriangulate(other,ch=True)
    cmds.select(other)
    second = cmds.pyrBindWrap(cloth=cloth)
    assert cmds.pyrBrushStroke(node=second,dabHit=[(11,1,0)],value=0,radiusCm=0.1)==1
    assert sum(values(second))==11
    assert values(w)==[0.0]*11+[0.25]
    cmds.select(wrapped(second)+".vtx[11]")
    expect_error(lambda:cmds.pyrSetWeights(node=w,selectedVertices=True,value=1))
    for attr in ("weights","targetTopology"):
        cmds.setAttr(w+"."+attr,lock=True)
        invalid()
        cmds.setAttr(w+"."+attr,lock=False)
    for attr in ("driverMesh","driverStatus","driverMatrix","targetMatrix","resultShape","cloth"):
        incoming = cmds.connectionInfo(w+"."+attr,sourceFromDestination=True)
        cmds.disconnectAttr(incoming,w+"."+attr)
        invalid()
        cmds.undo()
    for attr in ("boundTargetId","boundResultId","bindingHash","driverParentId"):
        cmds.setAttr(w+"."+attr,"bad",type="string")
        invalid()
        cmds.undo()
    assert fill(1)==12
    cmds.currentTime(3)
    floor,_ = body("Floor",31.96)
    cmds.pyrSetWrapContacts(node=w,surface=floor,mode="correct",gapMm=1,limitMm=3)
    state(w,"adjusted")
    fill()
    state(w,"clear")
    close(points(result),old)
    cmds.undo()
    state(w,"adjusted")
    cmds.redo()
    state(w,"clear")
    cmds.pyrSetWrapContacts(node=w,mode="off")
    fill(0.5)
    cmds.pyrBindWrap(rebind=w)
    assert values(w)==[0.5]*12
    assert properties(result)==props
    for kind,suffix in (("mayaAscii","ma"),("mayaBinary","mb")):
        path = (project/("weight."+suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True,type=kind)
        cmds.file(path,open=True,force=True)
        assert values(w)==[0.5]*12
        assert stroke()==1
        cmds.undo()
        assert values(w)==[0.5]*12
    raw = original(w)
    cmds.polyNormal(raw,normalMode=0,constructionHistory=True)
    invalid()
    cmds.undo()
    # A replacement with the old name and identical input cannot take over.
    result = wrapped(w)
    parent = cmds.listRelatives(result,p=True,fullPath=True)[0]
    previous = cmds.rename(result,"Archived")
    new = cmds.createNode("mesh",name=result,parent=parent)
    cmds.connectAttr(new+".message",w+".resultShape",force=True)
    cmds.connectAttr(w+".outMesh",new+".inMesh",force=True)
    assert cmds.objExists(previous)
    invalid()
    expect_error(lambda:cmds.pyrBindWrap(rebind=w))


if __name__=="__main__":
    run(test)
