"""A moving rigid carrier, a clean fold and a known six millimetre local deviation."""
import math
from maya import cmds
from maya.api import OpenMaya as om


def keys(plug, values):
    for t, value in values:
        cmds.setKeyframe(plug, time=t, value=value)
    cmds.keyTangent(plug, edit=True, lock=False)
    cmds.keyTangent(plug, edit=True, inTangentType="linear", outTangentType="linear")


def build():
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(min=0, max=60, ast=0, aet=60)
    cmds.currentTime(0)
    group = cmds.createNode("transform", name="Carrier")
    rest, desired, bent, mask, ids = [], [], [], [], []
    for col in range(41):
        x = (col-20)*.5
        for row in range(25):
            y = row*.5
            rest.append((x, y, 0))
            r = (1.-row/24.)**2
            a = y+r*(2.2-.008*x*x)
            b = r*(.8+.65*math.sin(2.8*(y+.55*math.sin(.43*x))))
            desired.append((x,a,b))
            h = max(0., 1.-.25*(x-3)**2-((y-1)/3)**2)
            bent.append((x, a-.36*h*h, b+.48*h*h))
            mask.append(float(h>0))
            if col and row:
                i = col*25+row
                ids.extend((i-26,i-1,i,i-26,i,i-25))
    for name, data in zip(("Panel","PoseGuide","KinkGuide"), (rest,desired,bent)):
        obj = om.MFnMesh().create(om.MPointArray(data), [3]*(len(ids)//3), ids)
        mesh = cmds.rename(om.MFnDagNode(obj).fullPathName(),name)
        cmds.sets(mesh, edit=True, forceElement="initialShadingGroup")
        cmds.parent(mesh, group)
    driver = cmds.blendShape("PoseGuide","KinkGuide","Panel",origin="local")[0]
    keys(driver+".weight[0]", [(0,0),(20,1),(24,1),(40,0),(60,0)])
    keys(driver+".weight[1]", [(0,0),(20,0),(24,0),(40,1),(60,1)])
    keys(group+".tx", [(0,0),(40,0),(60,3)])
    keys(group+".ry", [(0,0),(40,0),(60,12)])
    cmds.hide("PoseGuide","KinkGuide")
    cmds.currentTime(40)
    return mask
