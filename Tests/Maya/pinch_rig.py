"""Two round pads closing around a freely hanging, top-pinned sheet."""
from maya import cmds
from maya.api import OpenMaya as om
from fixture import only, output


def sheet(name, scale=1):
    cols, rows = 24*scale, 22*scale
    positions = om.MPointArray([(i/scale-12., j/scale, 0.) for i in range(cols+1) for j in range(rows+1)])
    corners = []
    for i in range(cols):
        for j in range(rows):
            a = i*(rows+1)+j
            b = a+rows+1
            corners.extend((a,b,b+1,a+1) if scale > 1 else (a,b,b+1,a,b+1,a+1))
    stride = 4 if scale > 1 else 3
    mesh = om.MFnMesh().create(positions, [stride]*(len(corners)//stride), corners)
    transform = cmds.rename(om.MFnDagNode(mesh).fullPathName(), name)
    cmds.sets(transform, edit=True, forceElement="initialShadingGroup")
    return transform


def keys(plug, values):
    for f, value in zip((0, 12, 16, 32, 38, 44, 52, 60), values):
        cmds.setKeyframe(plug, time=f, value=value)
    cmds.keyTangent(plug, edit=True, lock=False)
    cmds.keyTangent(plug, edit=True, inTangentType="linear", outTangentType="linear")


def build(substeps=4):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(minTime=0, maxTime=60, animationStartTime=0, animationEndTime=60)
    cmds.currentTime(0)
    source = sheet("Sheet")
    display = sheet("Display", 2)
    cmds.hide(display)
    grip = cmds.spaceLocator(name="Grip")[0]
    keys(grip+".ty", [1.2]*3 + [4.2]*5)
    keys(grip+".tz", [0.]*3 + [1.5]*5)
    pads = []
    for name, sign in (("FrontPad", 1), ("BackPad", -1)):
        pad = cmds.polySphere(name=name, radius=.8, sx=12, sy=8, ch=False)[0]
        cmds.polyTriangulate(pad, ch=False)
        cmds.parent(pad, grip, relative=True)
        keys(pad+".tz", [sign*x for x in (2.8, .96, .96, .96, .96, 1.3, 4, 4)])
        pads.append(pad)
    cmds.currentTime(0)
    cmds.select(source)
    cloth = cmds.pyrCreateCloth()
    cmds.setAttr(only("pyrSolver")+".substeps", substeps)
    cmds.setAttr(cloth+".thicknessMm", 1.)
    shape = output()
    cmds.select([shape+".vtx[{}]".format(23*i+22) for i in range(25)])
    assert cmds.pyrBindRest(cloth=cloth) == 25
    for pad in pads:
        cmds.select(pad)
        node = cmds.pyrCreateCollider()
        cmds.setAttr(node+".radiusMm", .5)
    assert sum(cmds.polyEvaluate(n, triangle=True) for n in cmds.ls(type="mesh", allPaths=True, long=True)) < 100000
    return cloth, shape, display, pads, grip


def bind(cloth, shape, target, small=False):
    cmds.currentTime(12)
    region = [i*23+j for i in range(11 if small else 10, 14 if small else 15) for j in ([1] if small else range(3))]
    cmds.select([shape+".vtx[{}]".format(v) for v in region])
    grab = cmds.pyrCreateConstraint(kind="grab", cloth=cloth)
    cmds.pyrPickTarget(constraint=grab, target=target)
    return grab
