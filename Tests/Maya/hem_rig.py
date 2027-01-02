"""Original procedural character and garment for the hem-lift scenario.
All dimensions are in Maya centimeters. The generated UV seam is at the back.
"""
import math
from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from fixture import only, output
from refine import Refinement

# (height, half width, half depth)
TORSO = [
    (66, 17, 11), (78, 17.5, 11.6), (86, 17.5, 11.6),
    (94, 16, 10.6), (103, 14.9, 10), (111, 15.1, 10.1),
    (120, 16.3, 10.9), (126, 17.7, 11.9), (132, 18.8, 12.2),
    (137, 19.6, 11.8), (140, 19.9, 10), (142, 18.4, 8.4),
    (143.8, 13, 7.5), (145.5, 7, 6.1), (148, 5.9, 5.4), (157, 5.5, 5.1)
]

JERSEY = [
    (83, 20.6, 14.4), (94, 19.8, 13.7), (103, 18.8, 13.4),
    (111, 18.7, 13.5), (122, 19.6, 14.2), (131, 21, 14.8),
    (138, 21.7, 14.2), (142, 21.9, 12.6), (144.5, 20.4, 11.4),
    (146.1, 17, 10), (147.2, 13, 9), (148, 8.4, 7.4)
]


def dag(node):
    path = om.MSelectionList().add(node).getDagPath(0)
    if path.node().hasFn(om.MFn.kTransform):
        path.extendToShape()
    return path


def shade(geometry, name, rgb):
    material = cmds.shadingNode("lambert", name=name, asShader=True)
    cmds.setAttr(material + ".color", *rgb, type="double3")
    group = cmds.sets(name=name + "_SG", renderable=True, noSurfaceShader=True, empty=True)
    cmds.connectAttr(material + ".outColor", group + ".surfaceShader")
    cmds.sets(geometry, edit=True, forceElement=group)


def profiles(keys, spacing):
    yield keys[0]
    for a, b in zip(keys, keys[1:]):
        steps = max(1, int(round(math.sqrt(sum((x-y)**2 for x,y in zip(a,b))) / spacing)))
        for i in range(1, steps+1):
            yield tuple(x+(y-x)*i/steps for x,y in zip(a,b))


def shell(name, keys, count, spacing, jersey=False, segments=1, reverse_base=False, minimum_mm=0, selected_faces=None):
    rings = list(profiles(keys, spacing))
    vertices = {}
    coords, uv_ids = {}, []
    triangles = []

    def point(j, i):
        angle = 2*math.pi*(i/count-0.5)
        y, rx, rz = rings[j]
        if jersey:
            # A slightly scalloped hem and dropped front neckline.
            y += (0.75*math.cos(2*angle) + 0.19*math.sin(5*angle)) * max(0, 1-j/4)
            y -= 2.4*max(0,math.cos(angle))**4 * max(0, 1-(len(rings)-1-j)/3)
        z = math.cos(angle)*rz
        return (math.sin(angle)*rx, y, z)

    def triangle(corners):
        ids = []
        for j,i in corners:
            key = (j, i%count)
            if key not in vertices:
                vertices[key] = len(vertices)
            ids.append(vertices[key])
            if (j,i) not in coords:
                coords[(j,i)] = len(coords)
            uv_ids.append(coords[(j,i)])
        triangles.append(tuple(ids))

    for j in range(len(rings)-1):
        h = (rings[j][0] + rings[j+1][0])*0.5
        for i in range(count):
            side = (abs((i+0.5)/count-0.5) - 0.25) * (2*math.pi)
            if jersey and ((h-132)/10.5)**2 + (side/0.61)**2 < 1:
                continue
            a,b,c,d = (j,i),(j,i+1),(j+1,i+1),(j+1,i)
            if (i+j)%2:
                triangle((a,b,c))
                triangle((a,c,d))
            else:
                triangle((a,b,d))
                triangle((b,c,d))
    if reverse_base:
        last = len(vertices)-1
        vertices = {key:last-index for key,index in reversed(list(vertices.items()))}
        triangles = [tuple(last-i for i in face) for face in triangles]
    base = [point(*key) for key in vertices]
    uv_faces = [uv_ids[i:i+3] for i in range(0,len(uv_ids),3)]
    if minimum_mm:
        from graded import refine_pair
        mesh,uvs = refine_pair(base,triangles,len(coords),uv_faces,segments,minimum_mm/10,selected_faces)
        mesh.uv = uvs
    elif selected_faces is not None:
        raise ValueError("Selected splits require a minimum triangle altitude")
    else:
        mesh = Refinement(len(vertices), triangles, segments)
        uvs = Refinement(len(coords),uv_faces,segments)
    points = mesh.vectors(base)
    uv = uvs.vectors([(0.02 + 0.96*i/count, 0.02 + 0.96*j/(len(rings)-1)) for j,i in coords])
    shape = om.MFnMesh()
    sizes = [3]*len(mesh.faces)
    shape.create([om.MPoint(*p) for p in points], sizes, [v for f in mesh.faces for v in f])
    shape.setUVs(*zip(*uv))
    shape.assignUVs(sizes, [v for f in uvs.faces for v in f])
    transform = cmds.rename(cmds.listRelatives(shape.fullPathName(), parent=True, fullPath=True)[0], name)
    return transform, points, mesh, vertices


def skin(mesh, points, joints, refinement):
    cluster = cmds.skinCluster(joints, mesh, toSelectedBones=True, maximumInfluences=2,
                               normalizeWeights=1, name=mesh + "_skin")[0]
    fn = oma.MFnSkinCluster(om.MSelectionList().add(cluster).getDependNode(0))
    components = om.MFnSingleIndexedComponent()
    active = components.create(om.MFn.kMeshVertComponent)
    components.setCompleteData(len(points))
    weights = om.MDoubleArray()
    inputs = [min(1,max(0,(y-96)/32)) for _,y,_ in points[:refinement.size]]
    for w in refinement.scalars([t*t*(3-2*t) for t in inputs]):
        weights.append(1-w)
        weights.append(w)
    shape = cmds.listRelatives(mesh, shapes=True, noIntermediate=True, fullPath=True)[0]
    fn.setWeights(dag(shape), active, om.MIntArray([0,1]), weights, False)
    return cluster


def animate(node, name, keys, linear=False):
    plug = node + "." + name
    for t,v in keys:
        cmds.setKeyframe(plug, time=t, value=v)
    tangent = "linear" if linear else "auto"
    cmds.keyTangent(plug, edit=True, lock=False)
    cmds.keyTangent(plug, edit=True, inTangentType=tangent, outTangentType=tangent)
    return plug


def control():
    wrist = cmds.createNode("transform", name="Left_Wrist")
    marker = cmds.spaceLocator(name="Left_Grip")[0]
    cmds.parent(marker, wrist, relative=True)
    cmds.setAttr(marker + ".translate", 0, -2.15, -1.8)
    palm = cmds.polySphere(name="Palm", radius=1, subdivisionsX=12, subdivisionsY=8, ch=False)[0]
    cmds.polyTriangulate(palm, constructionHistory=False)
    cmds.parent(palm, wrist, relative=True)
    cmds.setAttr(palm + ".scale", 3.8, 5.2, 2.25)
    cmds.setAttr(palm + ".rotateZ", -30)
    cmds.setAttr(palm + ".translate", 1.2, -2.1, 0.3)
    shade(palm, "Palm_Surface", (0.47,0.26,0.15))
    frames = [0, 20, 25, 40, 60, 80, 85, 94, 105, 120]
    for axis, values in (
            ("X", [28,10.3,10.3,10.7,11.6,11.6,11.6,14,23,28]),
            ("Y", [81,85.5,85.5,92,103.5,103.5,103.5,103.5,93,82]),
            ("Z", [24,12.9,12.9,18.5,22.3,22.3,22.7,27,31,27])):
        animate(wrist, "translate"+axis, list(zip(frames, values)))
    animate(wrist, "rotateZ", [(0,0),(25,0),(60,9),(85,9),(108,0)])
    other = cmds.spaceLocator(name="Right_Grip")[0]
    cmds.setAttr(other + ".translate", -10.3, 83.35, 11.1)
    return palm, marker, other


def build(count=36, spacing=3.2, end=120, palm_collision=True, substeps=6, segments=1, minimum_mm=0,
          selected_faces=None, profile=JERSEY):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=0, maxTime=end, animationStartTime=0, animationEndTime=end)
    cmds.currentTime(0)
    body, body_pts, torso, _ = shell("Body", TORSO, 24, 6)
    shirt, points, mesh, ids = shell("Jersey", profile, count, spacing, True, segments,
                                    minimum_mm=minimum_mm, selected_faces=selected_faces)
    shade(body, "Mannequin", (0.51,0.34,0.24))
    shade(shirt, "Jersey_Surface", (0.023,0.27,0.32))
    cmds.select(clear=True)
    root = cmds.joint(name="Pelvis", position=(0,83,0))
    upper = cmds.joint(name="Spine", position=(0,109,0))
    skin(body, body_pts, [root,upper], torso)
    skin(shirt, points, [root,upper], mesh)
    animate(root, "translateX", [(0,0),(23,0),(61,1.3),(86,1.3),(120,-0.4)])
    animate(upper, "rotateZ", [(0,0),(25,0),(58,-2.2),(86,-2.2),(120,0)])
    animate(upper, "rotateY", [(0,0),(25,0),(62,3),(84,3),(120,-1)])
    palm, left, right = control()
    cmds.currentTime(0)
    cmds.select(shirt)
    cloth = cmds.rename(cmds.pyrCreateCloth(), "Jersey_Cloth")
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".substeps", substeps)
    material = cmds.rename(only("pyrMaterial"), "Jersey_Physics")
    assert cmds.pyrBindRest(cloth=cloth, noFixed=True) == 0
    shape = output()
    n = count//2 + round(count/12)
    hem = [ids[(j,n)] for j in [0,1]]
    opposite = [ids[(j,count-n)] for j in [0,1]]
    top = max(k for k,_ in ids)
    follow = mesh.scalars([float(j >= top-1) for j, i in ids])
    collar = [v for v,w in enumerate(follow) if w>0]
    for value in sorted(set(follow)-{0}):
        cmds.select([shape + ".vtx[{}]".format(v) for v in collar if follow[v]==value])
        cmds.pyrSetWeights(node=cloth, selectedVertices=True, value=value)
    assert cmds.getAttr(cloth+".followWeights") == follow
    cmds.setAttr(cloth + ".followStrength", 1)
    colliders = {}
    for item in [body] + ([palm] if palm_collision else []):
        cmds.select(item)
        colliders[item] = cmds.rename(cmds.pyrCreateCollider(), item + "_Contact")
    # Test-specific tracking stiffness for a deforming skin under tension.
    cmds.setAttr(colliders[body] + ".driveStrength", 4000)
    cmds.select(shirt)
    return dict(shirt=shirt, cloth=cloth, shape=shape, solver=solver, material=material,
                body=body, colliders=colliders, points=points, faces=mesh.faces, collar=collar, refinement=mesh,
                hem=hem, opposite=opposite, left=left, right=right)


def brush_hits(faces, vertices):
    hits = []
    for v in vertices:
        i, face = next((i, f) for i,f in enumerate(faces) if v in f)
        hits.append((i, float(face[1] == v), float(face[2] == v)))
    return hits


def bind_grab(rig, side, indices, radius):
    target = rig[side.lower()]
    cmds.select([rig["shape"]+".vtx[{}]".format(v) for v in indices])
    node = cmds.rename(cmds.pyrCreateConstraint(kind="grab", cloth=rig["cloth"]), side+"_Grab")
    cmds.pyrPickTarget(constraint=node, target=target)
    assert cmds.getAttr(node+".bindFrame") == 20
    cmds.pyrBrushStroke(node=node, mode="replace", radiusCm=radius, value=1.0,
                        hardness=0.36, dabHit=brush_hits(rig["faces"], indices))
    return node


def bind(rig, radius=6.5):
    cmds.currentTime(20)
    assert cmds.getAttr(only("pyrCache") + ".outStatus") == "cache"
    left = bind_grab(rig, "Left", rig["hem"], radius)
    right = bind_grab(rig, "Right", rig["opposite"], radius)
    animate(left, "strength", [(0,0),(20,0),(25,1),(60,1),(80,1),(85,0),(120,0)], True)
    cmds.select(rig["shirt"])
    return left, right
