"""Independent target geometry on a diagnostic three-frame Maya swatch."""
from maya import cmds
from maya.api import OpenMaya as om
from fixture import expect_error, only, output, run, swatch
from playback import diagnostic


def shape(geometry):
    return om.MFnMesh(om.MSelectionList().add(geometry).getDagPath(0))


def points(geometry):
    return shape(geometry).getPoints(om.MSpace.kWorld)


def wrapped(node):
    return cmds.listConnections(node+".resultShape", source=True, destination=False, shapes=True)[0]


def close(actual, expected, epsilon=0.00008):
    assert len(actual) == len(expected)
    errors = [(a.distanceTo(b),i) for i,(a,b) in enumerate(zip(actual,expected))]
    assert max(errors)[0] < epsilon, max(errors)


def properties(geometry):
    fn = shape(geometry)
    groups, ids = fn.getConnectedShaders(0)
    return (tuple(map(tuple, fn.getVertices())), tuple(map(tuple, fn.getUVs())),
            tuple(map(tuple, fn.getAssignedUVs())),
            tuple(om.MFnDependencyNode(groups[i]).name() if i >= 0 else "" for i in ids))


def make_target(name="Outer"):
    root = cmds.group(empty=True,name="TargetRoot")
    model = cmds.polyPlane(name=name, width=10, height=10, sx=3, sy=2)[0]
    model = cmds.parent(model,root)[0]
    mesh = cmds.listRelatives(model,shapes=True)[0]
    cmds.setAttr(model+".scale",0.87,1.5,0.75)
    for time,y,angle in [(1,10,15),(2,16,35),(3,19,85)]:
        cmds.setKeyframe(root+".translateY",time=time,value=y)
        cmds.setKeyframe(root+".rotateY",time=time,value=angle)
    for i,indices in enumerate(("0:1","2:5")):
        group = cmds.sets(name="Group"+str(i),renderable=True,noSurfaceShader=True,empty=True)
        cmds.sets(mesh+".f["+indices+"]",edit=True,forceElement=group)
    return root,model,mesh


def reference(source, target):
    cmds.currentTime(1)
    fn = shape(source)
    positions = fn.getPoints(om.MSpace.kWorld)
    # Solve barycentric coordinates directly in the horizontal rest plane.
    supports = []
    for q in points(target):
        assert abs(q.y-10)<1e-5, q
        for f in range(fn.numPolygons):
            ids = list(fn.getPolygonVertices(f))
            a,b,c = (positions[j] for j in ids)
            def area(x,y,z):
                return (y.x-x.x)*(z.z-x.z)-(y.z-x.z)*(z.x-x.x)
            bary = [area(q,b,c),area(a,q,c),area(a,b,q)]
            weights = [v/area(a,b,c) for v in bary]
            if min(weights) >= -1e-7:
                weights = [max(0.,x) for x in weights]
                supports.append((f,ids,[x/sum(weights) for x in weights]))
                break
        else:
            raise AssertionError("Target outside swatch")
    return supports


def sample(vertices,supports):
    return [om.MPoint(*(sum(w*vertices[i][k] for i,w in zip(ids,weights)) for k in range(3)))
            for _,ids,weights in supports]


def original(node):
    return cmds.listConnections(node+".inMesh",source=True,destination=False,shapes=True)[0]


def verify(w,supports,props):
    result = wrapped(w)
    for frame in (3,1,2,3,2):
        cmds.currentTime(frame)
        value = cmds.getAttr(w+".outStatus")
        assert value=="wrap",value
        close(points(result),sample(points(output()),supports))
        assert properties(result)==props
    cmds.currentTime(4)
    assert cmds.getAttr(w+".outStatus").startswith("input:")
    close(points(result),points(original(w)))
    cmds.currentTime(2)

def test(project):
    tr,base = swatch()
    cmds.setAttr(tr+".scale",1.4,1.2,1.3)
    cmds.setAttr(tr+".rotateY",17)
    cloth = cmds.pyrCreateCloth()
    cache = only("pyrCache")
    first = diagnostic("one")
    root,model,mesh = make_target()
    supports = reference(base,mesh)
    props = properties(mesh)
    assert len(set(props[-1]))==2
    cmds.currentTime(2)
    cmds.select(output())
    expect_error(cmds.pyrBindWrap)
    cmds.select(model)
    initial = set(cmds.ls())
    expect_error(lambda: cmds.pyrBindWrap(cloth=cloth,side="both"))
    expect_error(lambda: cmds.pyrBindWrap(maxDistanceMm=-1))
    expect_error(lambda: cmds.pyrBindWrap(materialPoint=[(0,1,0,0)]))
    issues = cmds.pyrBindWrap(side="opposed",checkOnly=True)
    assert len(issues)==len(supports) and "direction" in issues[0],issues
    expect_error(lambda: cmds.pyrBindWrap(side="opposed"))
    assert not cmds.pyrBindWrap(cloth=cloth,checkOnly=True,side="aligned")
    assert set(cmds.ls())==initial
    cmds.setAttr(mesh+".intermediateObject",lock=True)
    expect_error(cmds.pyrBindWrap)
    cmds.setAttr(mesh+".intermediateObject",lock=False)
    w = cmds.pyrBindWrap(cloth=cloth,side="aligned")
    assert w==only("pyrWrap")
    assert cmds.currentTime(q=True)==2 and cmds.ls(sl=True,long=True)==cmds.ls(model,long=True)
    assert cmds.getAttr(w+".outStatus").startswith("input:")
    close(points(wrapped(w)),points(mesh))
    cmds.undo()
    assert not cmds.ls(type="pyrWrap") and not cmds.getAttr(mesh+".intermediateObject")
    assert properties(mesh)==props
    cmds.redo()
    assert cmds.getAttr(mesh+".intermediateObject") and properties(mesh)==props
    cmds.pyrAttachCache(first)
    for mode in ("off","parallel"):
        cmds.evaluationManager(mode=mode)
        verify(w,supports,props)
    cmds.select(model)
    for command in (cmds.pyrBindWrap,cmds.pyrCreateCloth,cmds.pyrCreateCollider):
        expect_error(command)
    assert not cmds.pyrClothForSelection()
    cmds.select(wrapped(w)+".vtx[0]")
    expect_error(lambda: cmds.pyrSetWeights(node=cloth,selectedVertices=True,value=1))
    assert not cmds.pyrClothForSelection()
    driver = sample(points(output()),supports)
    current = points(mesh)
    result = wrapped(w)
    for node in (w,cache):
        cmds.setAttr(node+".enabled",False)
        assert cmds.getAttr(w+".outStatus").startswith("input")
        close(points(result),current)
        cmds.setAttr(node+".enabled",True)
        close(points(result),driver)
    values = [0,0.25,0.75,1]*3
    cmds.setAttr(w+".weights",values,type="doubleArray")
    cmds.setAttr(w+".envelope",0.5)
    close(points(result),[a+0.5*weight*(b-a) for a,b,weight in zip(current,driver,values)])
    assert all(points(result)[i].distanceTo(current[i])==0 for i in (0,4,8))
    cmds.setAttr(w+".envelope",0.0)
    close(points(result),current,1e-12)
    cmds.setAttr(w+".envelope",0.5)
    cmds.pyrBindWrap(rebind=w,maxDistanceMm=12)
    assert cmds.getAttr(w+".maxDistanceMm")==12
    assert cmds.getAttr(w+".weights")==values
    cmds.undo()
    assert cmds.getAttr(w+".maxDistanceMm")==30
    cmds.redo()
    assert cmds.getAttr(w+".maxDistanceMm")==12
    cmds.setAttr(w+".weights",[1]*12,type="doubleArray")
    cmds.setAttr(w+".envelope",1.0)
    assert not cmds.getAttr(cloth+".followWeights")
    expected_hash = cmds.getAttr(w+".bindingHash")
    for attr,kind,data in [("weights","doubleArray",[0.5]),("bindingData","Int32Array",[1,1]),
                            ("bindingHash","string","0"*64),("boundTargetId","string","other")]:
        cmds.setAttr(w+"."+attr,data,type=kind)
        assert cmds.getAttr(w+".outStatus").startswith("input:"),attr
        close(points(result),current)
        cmds.undo()
        close(points(result),driver)
    cmds.setAttr(model+".scaleX",0)
    assert "singular" in cmds.getAttr(w+".outStatus")
    cmds.undo()
    close(points(result),driver)
    cmds.disconnectAttr(cache+".outStatus",w+".driverStatus")
    assert cmds.getAttr(w+".outStatus").startswith("input:")
    cmds.undo()
    close(points(result),driver)
    duplicate = cmds.polyPlane(n="Other",sx=3,sy=2)[0]
    other = cmds.listRelatives(duplicate,shapes=True)[0]
    cmds.connectAttr(other+".outMesh",w+".inMesh",force=True)
    assert "replaced" in cmds.getAttr(w+".outStatus")
    expect_error(lambda: cmds.pyrBindWrap(rebind=w))
    cmds.connectAttr(mesh+".outMesh",w+".inMesh",force=True)
    close(points(result),driver)
    cmds.setKeyframe(tr+".translateY",time=2,value=46)
    second = diagnostic("two")
    cmds.pyrAttachCache(second)
    assert points(result)[0].y>45
    cmds.pyrAttachCache(first)
    close(points(result),driver)
    cmds.rename(model,"DressDisplay")
    cmds.rename(cloth,"SolverInput")
    w = cmds.rename(w,"DressBinding")
    for suffix,kind in [("ma","mayaAscii"),("mb","mayaBinary")]:
        path = (project/("binding."+suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True,type=kind)
        cmds.file(new=True,force=True)
        cmds.file(path,open=True,force=True)
        assert cmds.getAttr(w+".bindingHash")==expected_hash
        verify(w,supports,props)
    cmds.polyNormal(original(w),normalMode=0,constructionHistory=True)
    assert "topology" in cmds.getAttr(w+".outStatus")
    expect_error(lambda: cmds.pyrBindWrap(rebind=w))

    # A second wrap can use the known material map and disjoint regions.
    root2,model2,mesh2 = make_target()
    cmds.select(mesh2)
    options = dict(sourceRegion=[10,11],targetRegion=[10+f for f,_,_ in supports],
                   materialPoint=[(f,*bary) for f,_,bary in supports])
    assert not cmds.pyrBindWrap(checkOnly=True,**options)
    another = cmds.pyrBindWrap(**options)
    assert cmds.getAttr(another+".bindMethod")=="material+regions"
    expect_error(lambda: cmds.pyrBindWrap(rebind=another))
    assert cmds.pyrBindWrap(rebind=another,**options)==another
    close(points(wrapped(another)),sample(points(output()),supports))
    assert len(cmds.ls(type="pyrWrap"))==2


if __name__ == "__main__":
    run(test)
