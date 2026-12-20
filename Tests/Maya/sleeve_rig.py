"""Procedural test character with a continuous, skinned shirt and armholes."""
import math

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from fixture import only, output
from hem_rig import dag, shade
from sleeve_pattern import (Pattern, ARM, DROP, ELBOW, WRIST,
                            SHOULDER_X, SHOULDER_Y, smooth)


from sleeve_angles import DRIVERS, SAMPLES, HOLDOUT, POSES, keys


def animate(samples):
    for j,plug in enumerate(DRIVERS):
        if cmds.keyframe(plug, query=True, keyframeCount=True):
            cmds.cutKey(plug, clear=True)
        for frame, angles in samples:
            cmds.setKeyframe(plug, time=frame, value=(-1 if j == 0 else 1)*angles[j],
                             inTangentType="flat", outTangentType="flat")
    cmds.currentTime(0, update=True)


def read_pose():
    return tuple(cmds.getAttr(p)*(-1 if i == 0 else 1) for i,p in enumerate(DRIVERS))


def joint(name, xyz, parent=None):
    args = dict(parent=parent) if parent else {}
    node = cmds.createNode("joint", name=name, **args)
    cmds.setAttr(node+".translate",*xyz)
    return node


def skeleton():
    hips = joint("Pelvis", (0,83,0))
    spine = joint("Spine", (0,26,0), hips)
    nodes = [hips,spine]
    for sign,side in ((1,"Left"),(-1,"Right")):
        upper = joint(side+"_Shoulder", (sign*SHOULDER_X,SHOULDER_Y-109,0),spine)
        cmds.setAttr(upper+".jointOrientZ", -sign*DROP)
        elbow = joint(side+"_Elbow", (sign*ELBOW,0,0),upper)
        wrist = joint(side+"_Wrist", (sign*(WRIST-ELBOW),0,0),elbow)
        grip = cmds.createNode("transform", name=side+"_Grip", parent=wrist)
        cmds.setAttr(grip+".translate",sign*8,-1.65,2.25)
        nodes.extend([upper,elbow,wrist])
    cmds.setAttr(hips+".visibility",False)
    return nodes


def sleeve_joint(travel_mm):
    if not 0 < travel_mm <= 60:
        raise ValueError("Expected a positive test slide up to 60 mm")
    node = joint("Left_SleeveSlide",(WRIST-ELBOW,0,0),"Left_Elbow")
    cmds.setAttr(node+".radius",1.35)
    for angle in (0.,120.):
        position = WRIST-ELBOW-.1*travel_mm*angle/120.
        cmds.setDrivenKeyframe(node+".translateX",currentDriver=DRIVERS[0],
                               driverValue=-angle,value=position,
                               inTangentType="linear",outTangentType="linear")
    return node


def weights(pattern, span, slide=False):
    """Continuous weights over shared vertices, independent of indexed UV seams."""
    data = []
    for (x,y,z), (side,s,i) in zip(pattern.points,pattern.tags):
        row = [0.]*8
        if not side:
            upper = smooth(y,95,124)
            shoulder = smooth(abs(x), 12,24)*smooth(y,121,136)
            row[0],row[1] = 1-upper,upper-shoulder
            row[2 if x>0 else 5] = shoulder
        else:
            offset = 2 if side>0 else 5
            shoulder = smooth(s,-3,10)
            flex = smooth(s, ELBOW-span, ELBOW+span)
            palm = smooth(s, WRIST-4,WRIST+4)
            row[1] = 1-shoulder
            row[offset:offset+3] = [shoulder-flex,flex-palm,palm]
        if slide:
            if side == 1:
                w = smooth(s,35.,55.)
                total = (row[3]+row[4])*w
                row[3] *= 1-w
                row[4] *= 1-w
                row.append(total)
            else:
                row.append(0.)
        assert min(row)>=0 and abs(sum(row)-1) < 1e-12
        data.append(row)
    return data


def visible_shape(transform):
    return cmds.listRelatives(transform, shapes=True, noIntermediate=True, fullPath=True)[0]


def surface(transform):
    return om.MFnMesh(dag(visible_shape(transform)))


def skin(name, pattern, joints, mesh, mode, span):
    bone_weights = mesh.vectors(weights(pattern,span,len(joints)==9))
    cluster = cmds.skinCluster(joints, name, toSelectedBones=True, maximumInfluences=4,
                               normalizeWeights=1, skinMethod=mode, name=name+"_Skin")[0]
    fn = oma.MFnSkinCluster(om.MSelectionList().add(cluster).getDependNode(0))
    order = [joints.index(path.partialPathName()) for path in fn.influenceObjects()]
    assert sorted(order) == list(range(len(joints)))
    components = om.MFnSingleIndexedComponent()
    active = components.create(om.MFn.kMeshVertComponent)
    components.setCompleteData(len(bone_weights))
    values = om.MDoubleArray([row[j] for row in bone_weights for j in order])
    path = dag(visible_shape(name))
    fn.setWeights(path, active, om.MIntArray(list(range(len(joints)))), values, False)
    assert cmds.getAttr(cluster+".skinningMethod") == mode
    return cluster


def make(name, pattern, joints, rgb, mode, span, n=1, minimum_mm=0.):
    mesh, uvs = pattern.refine(n,minimum_mm)
    points = mesh.vectors(pattern.points)
    coords = uvs.vectors(pattern.uv)
    shape = om.MFnMesh()
    counts = [3]*len(mesh.faces)
    shape.create([om.MPoint(*p) for p in points], counts, [i for f in mesh.faces for i in f])
    shape.setUVs(*zip(*coords))
    shape.assignUVs(counts, [i for f in uvs.faces for i in f])
    obj = cmds.rename(cmds.listRelatives(shape.fullPathName(),parent=True,fullPath=True)[0],name)
    shade(obj, name+"_Color",rgb)
    cluster = skin(obj,pattern,joints,mesh,mode,span)
    fn = surface(obj)
    assert fn.numVertices == len(points) and fn.numPolygons == len(mesh.faces)
    assert list(fn.getVertices()[1]) == [i for f in mesh.faces for i in f]
    assert list(fn.getAssignedUVs()[1]) == [i for f in uvs.faces for i in f]
    assert max(p.distanceTo(om.MPoint(*q)) for p,q in zip(fn.getPoints(om.MSpace.kWorld), points)) < .0001
    return dict(name=obj, skin=cluster, mesh=mesh, pattern=pattern, points=points)


def character(end=120, mode=1, arm_span=11.5, cloth_span=15., n=1, minimum_mm=0., travel_mm=0.):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm",time="ntsc")
    cmds.playbackOptions(minTime=0,maxTime=end,animationStartTime=0,animationEndTime=end)
    cmds.currentTime(0)
    joints = skeleton()
    body = make("Body",Pattern(False),joints,(.47,.28,.18),mode,arm_span)
    cloth = Pattern(True)
    low = make("Knit",cloth,joints,(.06,.24,.32),mode,cloth_span)
    high = low
    if travel_mm and n == 1:
        raise ValueError("Use a separate simulation driver for moving cuffs")
    if n > 1:
        drivers = joints+[sleeve_joint(travel_mm)] if travel_mm else joints
        high = make("Knit_Physical",cloth,drivers,(.045,.26,.32),mode,cloth_span,n,minimum_mm)
        cmds.setAttr("Knit.visibility",False)
    return dict(joints=joints,low=low,high=high,body=body)

def physics(rig, substeps=6, mas=True, wrists=True):
    source = rig["high"]
    mesh = source["mesh"]
    pattern = source["pattern"]
    cmds.currentTime(0)
    cmds.select(source["name"])
    cloth = cmds.rename(cmds.pyrCreateCloth(), "Knit_Cloth")
    solver = only("pyrSolver")
    cmds.setAttr(solver+".substeps", substeps)
    cmds.setAttr(solver+".femPreconditioner", int(mas))
    material = cmds.rename(only("pyrMaterial"), "Cotton")
    assert cmds.pyrBindRest(cloth=cloth,noFixed=True) == 0
    shape = output()
    anchors = set(pattern.collar)
    if wrists:
        for sign in (-1,1):
            anchors.update(pattern.rings[sign][-1])
    follow = mesh.scalars([float(i in anchors) for i in range(mesh.size)])
    for value in sorted(set(follow)-{0}):
        cmds.select([shape+".vtx[{}]".format(v) for v,w in enumerate(follow) if w==value])
        cmds.pyrSetWeights(node=cloth,selectedVertices=True,value=value)
    assert cmds.getAttr(cloth+".followWeights") == follow
    cmds.setAttr(cloth+".followStrength",1)
    cmds.select(rig["body"]["name"])
    body = cmds.rename(cmds.pyrCreateCollider(),"Body_Contact")
    cmds.setAttr(body+".driveStrength",4000)
    cmds.select(source["name"])
    rig.update(solver=solver,cloth=cloth,material=material,shape=shape,collider=body,
               anchors=sorted(anchors),hem=pattern.hem)
    return rig
