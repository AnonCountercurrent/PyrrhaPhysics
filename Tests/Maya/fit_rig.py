"""Small animated, skinned panel with independent vertex keys and a known normal displacement."""
import math

from maya import cmds
from maya.api import OpenMaya as om


def xyz(name):
    sel = om.MSelectionList().add(cmds.listRelatives(name,shapes=True,noIntermediate=True,fullPath=True)[0])
    return om.MFnMesh(sel.getDagPath(0)).getPoints(om.MSpace.kWorld)


def amplitude(t):
    return .8*math.sin(math.pi*max(t,0)/24.)**2


def key(attr, time, value):
    cmds.setKeyframe(attr,time=time,value=value,inTangentType="linear",outTangentType="linear")


def build(start=0):
    cmds.file(new=True,force=True)
    cmds.currentUnit(linear="cm",time="film")
    cmds.playbackOptions(minTime=start,maxTime=24,animationStartTime=-1,animationEndTime=24)
    cmds.currentTime(-1)
    panel = cmds.polyPlane(name="SkinBase",width=12,height=8,subdivisionsX=12,subdivisionsY=8,
                           axis=(0,0,1),constructionHistory=False)[0]
    cmds.polyTriangulate(panel,constructionHistory=False)
    target = cmds.duplicate(panel,name="CacheTarget")[0]
    driver = cmds.duplicate(panel,name="Driver")[0]
    rest = xyz(panel)
    mask = [(max(0,1-(p.x/4.)**2)*max(0,1-(p.y/3.)**2))**2 for p in rest]
    assert len(mask)==117 and sum(x>0 for x in mask)==35
    cmds.select(clear=True)
    pivot = cmds.joint(name="PanelRoot",position=(-4,0,0))
    tip = cmds.joint(name="PanelTip",position=(2,0,0))
    group = cmds.group(driver,target,pivot,name="AnimatedParent")
    skin = cmds.skinCluster(pivot,tip,panel,toSelectedBones=True,maximumInfluences=2,skinMethod=0)[0]
    for i,p in enumerate(rest):
        influence = min(1.,max(0.,(p.x+2.)/4.))
        cmds.skinPercent(skin,"{}.vtx[{}]".format(panel,i),transformValue=[(pivot,1.-influence),(tip,influence)])
    for t,dx,angle in [(-1,0,0),(0,.5,5),(12,3,18),(24,1,-8)]:
        key(pivot+".tx",t,-4.+dx)
        key(tip+".rz",t,angle)
    # Sample only the skin. The keyed panel has no deformer or wrap at this point.
    shape = cmds.listRelatives(target,shapes=True)[0]
    for t in range(-1,25):
        cmds.currentTime(t)
        for i,p in enumerate(xyz(panel)):
            v = p-rest[i]
            v.z += amplitude(t)*mask[i]
            for axis,d in zip("xyz", (v.x,v.y,v.z)):
                key("{}.pnts[{}].pnt{}".format(shape,i,axis),t,d)
    # Rigid motion about Z preserves the analytic displacement in the independent check.
    for t,dy,rz in [(-1,5,31),(0,5,31),(24,11,-13)]:
        key(group+".ty",t,dy)
        key(group+".rz",t,rz)
    expected = {}
    for t in range(-1,25):
        cmds.currentTime(t)
        actual = xyz(target)
        reference = xyz(panel)
        for i,p in enumerate(reference):
            p.z += amplitude(t)*mask[i]
            reference[i] = p
            assert p.distanceTo(actual[i])*10 < .0001,(t,i,p,actual[i])
        expected[t] = [coord*.01 for p in reference for coord in (p.x,p.y,p.z)]
    center = mask.index(max(mask))*3+2
    for t,mm in [(6,4),(12,8),(18,4)]:
        assert abs(1000*(expected[t][center]-expected[-1][center])-mm)<.0001
    assert max(abs(a-b) for a,b in zip(expected[-1],expected[0]))>.004
    cmds.currentTime(start)
    cmds.select(driver)
    return dict(panel=panel,skin=skin,tip=tip,target=target,driver=driver,expected=expected,mask=mask,group=group)
