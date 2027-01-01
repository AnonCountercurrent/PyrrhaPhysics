"""Undoable removal of private wrap structures on Maya DAG meshes."""
from maya import cmds

from fixture import expect_error, only, run, swatch
from playback import diagnostic
from wrap import close, make_target, points, properties, wrapped
from wrap_contacts import body, state


def inventory():
    return set(cmds.ls(uuid=True))


def mesh_names(model):
    return cmds.listRelatives(model,shapes=True,noIntermediate=True,fullPath=True) or []


def selected():
    return sorted(cmds.ls(sl=True,long=True,flatten=True) or [])


def wiring(nodes):
    result = []
    for node in nodes:
        plugs = cmds.listConnections(node,c=True,p=True,shapes=True) or []
        result.extend(zip(plugs[::2],plugs[1::2]))
    return sorted(result)


def cycle(project,multiple):
    tr,base = swatch()
    cmds.setAttr(tr+".scale",1.4,1,1.4)
    cloth = cmds.pyrCreateCloth()
    cmds.pyrAttachCache(diagnostic("multi" if multiple else "single"))
    _,model,mesh = make_target()
    if not multiple:
        cmds.sets(mesh,e=True,forceElement="initialShadingGroup")
    floor,_ = body("Floor",31.96)
    raw = cmds.ls(mesh,long=True)[0]
    props = properties(mesh)
    poses = {}
    for t in range(1,4):
        cmds.currentTime(t)
        poses[t]=points(mesh)
    initial = inventory()
    names = set(cmds.ls(long=True))
    for i in range(3):
        cmds.select(model)
        w = cmds.rename(cmds.pyrBindWrap(cloth=cloth),"WrappedDress")
        result = cmds.rename(wrapped(w),"RenderDress")
        private = list(set(cmds.ls(long=True))-names)
        assert len(private)==(6 if multiple else 2),private
        cmds.pyrSetWrapContacts(node=w,surface=floor,mode="correct",limitMm=5)
        report = state(w,"adjusted")
        info = cmds.pyrUnbindWrap(node=w,checkOnly=True)
        assert info==[raw,cmds.ls(result,long=True)[0],"bound"],info
        assert state(w)==report and properties(result)==props
        cmds.select([result+".vtx[2:4]",tr])
        sel = selected()
        bound = inventory()
        links = wiring(private)
        displayed = points(result)
        assert cmds.pyrUnbindWrap(node=w,resultShape=result)==raw
        assert mesh_names(model)==[raw] and not cmds.objExists(w)
        assert selected()==sorted([raw,cmds.ls(tr,long=True)[0]]),selected()
        assert inventory()==initial,(inventory()-initial,initial-inventory())
        assert properties(raw)==props
        close(points(raw),poses[3])
        assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
        for _ in range(2):
            cmds.undo()
            assert inventory()==bound
            assert selected()==sel,(selected(),sel)
            assert wiring(private)==links,(wiring(private),links)
            assert state(w)==report
            close(points(result),displayed)
            cmds.redo()
            assert inventory()==initial and mesh_names(model)==[raw]
        assert properties(raw)==props
    for t in (1,3,2):
        cmds.currentTime(t)
        close(points(raw),poses[t])
    cmds.select(model)
    w=cmds.pyrBindWrap(cloth=cloth)
    result=wrapped(w)
    for t,v in ((1,0.5),(3,1)):
        cmds.setKeyframe(w+".envelope",time=t,value=v)
    curve = cmds.listConnections(w+".envelope",s=True,d=False)[0]
    assert cmds.pyrUnbindWrap(node=w,checkOnly=True)[3:]==[curve+".output"]
    animated = cmds.keyframe(curve,q=True,vc=True)
    for suffix,kind in (("ma","mayaAscii"),("mb","mayaBinary")):
        saved = (project/("bound"+str(int(multiple))+"."+suffix)).as_posix()
        cmds.file(rename=saved)
        cmds.file(save=True,type=kind)
        cmds.file(saved,open=True,force=True)
        cmds.select(tr)
        before = selected()
        assert cmds.pyrUnbindWrap(node=w)==raw
        assert before==selected() and cmds.keyframe(curve,q=True,vc=True)==animated
        cmds.undo()
        assert cmds.isConnected(curve+".output",w+".envelope")
        assert properties(result)==props
        cmds.redo()
        assert properties(raw)==props
        path = (project/("removed"+str(int(multiple))+"."+suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True,type=kind)
        cmds.file(path,open=True,force=True)
        assert not cmds.ls(type="pyrWrap") and mesh_names(model)==[raw]
        assert properties(raw)==props
        assert cmds.keyframe(curve,q=True,vc=True)==animated
        cmds.file(saved,open=True,force=True)


def protected():
    driver,_ = swatch()
    cmds.setAttr(driver+".scale",1.4,1,1.4)
    cloth = cmds.pyrCreateCloth()
    _,model,raw = make_target("KeepThis")
    cmds.select(model)
    w = cmds.pyrBindWrap(cloth=cloth)
    result = wrapped(w)
    _,other,_ = make_target("Other")
    cmds.select(other)
    keep = cmds.pyrBindWrap(cloth=cloth)
    expect_error(lambda:cmds.pyrUnbindWrap(node=cloth))
    expect_error(lambda:cmds.pyrUnbindWrap(node=w,resultShape=wrapped(keep)))
    expect_error(lambda:cmds.pyrUnbindWrap())
    original_props = properties(raw)

    def blocked():
        snapshot = inventory(),wiring([w,result,raw]),selected()
        expect_error(lambda:cmds.pyrUnbindWrap(node=w,checkOnly=True))
        expect_error(lambda:cmds.pyrUnbindWrap(node=w))
        assert cmds.objExists(keep) and cmds.objExists(w)
        assert snapshot==(inventory(),wiring([w,result,raw]),selected())

    # A shading ID with another consumer is no longer private to this wrap.
    part, = cmds.listConnections(result+".inMesh",s=True,d=False,type="groupParts")
    source, = cmds.listConnections(part+".groupId",s=True,d=False,p=True,type="groupId")
    other_input = cmds.createNode("groupParts")+".groupId"
    cmds.connectAttr(source,other_input)
    blocked()
    assert cmds.isConnected(source,other_input)
    cmds.undo()
    assert not cmds.isConnected(source,other_input)

    for n in (model,w,result,raw):
        cmds.lockNode(n,lock=True)
        blocked()
        cmds.lockNode(n,lock=False)
    for field in (raw+".intermediateObject",w+".driverMesh",result+".inMesh",w+".weights",w+".envelope"):
        cmds.setAttr(field,lock=True)
        blocked()
        cmds.setAttr(field,lock=False)
    for field in ("boundTargetId","boundResultId","targetParentId"):
        cmds.setAttr(w+"."+field,"wrong",type="string")
        blocked()
        cmds.undo()
    cmds.disconnectAttr(only("pyrCache")+".outStatus",w+".driverStatus")
    blocked()
    cmds.undo()
    for n in (w,result):
        cmds.addAttr(n,ln="authored",attributeType="float")
        blocked()
        cmds.undo()
    extra = cmds.createNode("mesh",name="Receiver")
    for source in (w+".outMesh",result+".outMesh"):
        cmds.connectAttr(source,extra+".inMesh")
        blocked()
        cmds.undo()
    cmds.connectAttr(w+".enabled",result+".visibility")
    blocked()
    cmds.undo()
    control = cmds.createNode("transform",name="DoNotDelete")
    cmds.connectAttr(control+".scaleX",w+".envelope")
    blocked()
    cmds.undo()
    cmds.setKeyframe(result+".visibility",time=1,value=1)
    blocked()
    cmds.undo()
    cmds.move(1,0,0,result+".vtx[2]",relative=True)
    blocked()
    cmds.undo()
    new_sg = cmds.sets(name="Special",renderable=True,noSurfaceShader=True,empty=True)
    cmds.sets(result+".f[1]",e=True,forceElement=new_sg)
    blocked()
    cmds.undo()
    cmds.polyTriangulate(result,ch=True)
    blocked()
    cmds.undo()
    assert properties(raw)==properties(result)==original_props
    cmds.setAttr(w+".boundResultId","",type="string")
    assert cmds.pyrUnbindWrap(node=w,checkOnly=True)[2]=="legacy"
    expect_error(lambda:cmds.pyrUnbindWrap(node=w))
    cmds.pyrUnbindWrap(node=w,resultShape=result)
    assert not cmds.objExists(w)
    cmds.undo()
    cmds.undo()
    assert cmds.pyrUnbindWrap(node=w,checkOnly=True)[2]=="bound"
    # A damaged original invalidates painting but can be safely restored.
    cmds.polyNormal(raw,normalMode=0,ch=True)
    expect_error(lambda:cmds.pyrSetWeights(node=w,value=0,allVertices=True))
    props = properties(raw)
    assert props[0]!=original_props[0]
    old = wiring([keep,wrapped(keep)])
    restored = cmds.pyrUnbindWrap(node=w)
    assert old==wiring([keep,wrapped(keep)])
    assert properties(restored)==props and mesh_names(model)==[restored]
    assert cmds.objExists(control) and cmds.objExists(new_sg)
    cmds.undo()
    assert cmds.objExists(w) and properties(raw)==props and properties(result)==props


def test(project):
    for multiple in (False,True):
        cycle(project,multiple)
    protected()


if __name__=="__main__":
    run(test)
