"""Controlled forearm pressure on the skinned jersey. Maya coordinates in cm."""
import math
from maya import cmds
from maya.api import OpenMaya as om

from hem_demo import stage_camera
from hem_rig import animate, build, shade


# Midway along the front meridian from (y,z)=(94,10.6) to (103,10).
POINT = (0.,99.,10.6-5./15)
NORMAL = (0.,1./math.sqrt(226),15./math.sqrt(226))
TANGENT = (0.,NORMAL[2],-NORMAL[1])
RADIUS = 3.2
HALF_LENGTH = 9.
CLEAR_MM = 96.
PHASES = (36,66,80,100)


def capsule():
    """Closed proxy with an axial edge on the supporting plane at the belly."""
    sides = 24
    points = []
    faces = []

    def ring(x, radius):
        base = len(points)
        for i in range(sides):
            a = 2*math.pi*i/sides
            points.append(om.MPoint(x,*(radius*(math.sin(a)*TANGENT[k]-math.cos(a)*NORMAL[k])
                                        for k in (1,2))))
        if base:
            for i in range(sides):
                a,b = base+i,base+(i+1)%sides
                faces.extend(((a-sides,b-sides,b),(a-sides,b,a)))

    for i in (-3,-2,-1):
        ring(-HALF_LENGTH+RADIUS*math.sin(i*math.pi/8),RADIUS*math.cos(i*math.pi/8))
    for i in range(-9,10):
        ring(i*HALF_LENGTH/9,RADIUS)
    for i in (1,2,3):
        ring(HALF_LENGTH+RADIUS*math.sin(i*math.pi/8),RADIUS*math.cos(i*math.pi/8))
    for sign,base in ((-1,0),(1,len(points)-sides)):
        tip = len(points)
        points.append(om.MPoint(sign*(HALF_LENGTH+RADIUS),0.,0.))
        for i in range(sides):
            a,b = base+i,base+(i+1)%sides
            faces.append((a,b,tip) if sign==1 else (b,a,tip))
    mesh = om.MFnMesh()
    mesh.create(points,[3]*len(faces),[v for face in faces for v in face])
    assert mesh.numVertices==602 and mesh.numPolygons==1200
    assert mesh.numVertices-mesh.numEdges+mesh.numPolygons==2
    for f in range(mesh.numPolygons):
        p = mesh.getPoint(faces[f][0])
        axis = om.MPoint(max(-HALF_LENGTH,min(HALF_LENGTH,p.x)),0.,0.)
        assert (p-axis)*mesh.getPolygonNormal(f)>0.
    node = cmds.rename(cmds.listRelatives(mesh.fullPathName(),parent=True,fullPath=True)[0],"Forearm")
    shade(node,"ArmSurface",(0.58,0.31,0.18))
    return node


def location(gap_mm):
    return tuple(x+(RADIUS+gap_mm/10.)*n for x,n in zip(POINT,NORMAL))


def schedule(gap_mm, phases=PHASES):
    start,press,hold,away = phases
    for frame in range(121):
        u = min(1.,max(0.,(frame-start)/(press-start)),max(0.,(away-frame)/(away-hold)))
        yield CLEAR_MM+(gap_mm-CLEAR_MM)*u*u*(3.-2.*u)


def motion(gap_mm, phases=PHASES):
    values = list(schedule(gap_mm,phases))
    for k,channel in ((1,"translateY"),(2,"translateZ")):
        animate("Forearm",channel,[(t,location(d)[k]) for t,d in enumerate(values)],linear=True)
    cmds.currentTime(0)
    return values


def fixture(segments,substeps,strength):
    rig = build(palm_collision=False,segments=segments,substeps=substeps)
    # Only the newly generated test character has animation on these plugs.
    for plug in ("Pelvis.translateX","Spine.rotateZ","Spine.rotateY"):
        cmds.cutKey(plug,clear=True)
        cmds.setAttr(plug,0.)
    cmds.setAttr("Left_Wrist.visibility",False)
    stage_camera()
    cmds.setAttr("persp.translate",87,119,246)
    cmds.setAttr("persp.rotate",-4.,20.,0.)
    node = capsule()
    cmds.setAttr(node+".translate",*location(CLEAR_MM))
    cmds.select(node)
    arm = cmds.rename(cmds.pyrCreateCollider(),"Forearm_Contact")
    cmds.setAttr(arm+".driveStrength",strength)
    rig["colliders"][node] = arm
    cmds.setAttr(rig["solver"]+".femPreconditioner",1)
    cmds.select(rig["shirt"])
    return rig
