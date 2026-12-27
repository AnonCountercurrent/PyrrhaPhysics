"""Import the original standing figure package in Maya 2022. No NumPy in Maya."""
from array import array
import json
from pathlib import Path
import struct
import zipfile

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma


def path_to(name):
    return om.MSelectionList().add(name).getDagPath(0)


def shape_of(name):
    return cmds.listRelatives(name,shapes=True,noIntermediate=True,fullPath=True)[0]


def mesh(name):
    return om.MFnMesh(path_to(shape_of(name)))


def shade(name,properties):
    color,roughness,metal = properties
    shader = cmds.shadingNode("standardSurface",asShader=True,name="M_"+name)
    for plug,value in (("base",1.),("specularRoughness",roughness),("metalness",metal)):
        cmds.setAttr(shader+"."+plug,value)
    cmds.setAttr(shader+".baseColor",*color,type="double3")
    if name in ("Knit","Wool","SilverHair","PearlHair","SteelHair"):
        cmds.setAttr(shader+".sheen",.088 if name in ("Knit","Wool") else .06)
        cmds.setAttr(shader+".sheenColor",.16,.17,.19,type="double3")
        cmds.setAttr(shader+".sheenRoughness",.62)
    if name in ("Knit","Wool"):
        cmds.setAttr(shader+".specular",.37)
    if name in ("Skin","Complexion","Arm","Lip","Lid","Nails"):
        cmds.setAttr(shader+".subsurface",.106)
        cmds.setAttr(shader+".subsurfaceColor",*color,type="double3")
        cmds.setAttr(shader+".subsurfaceRadius",1.,.43,.23,type="double3")
        cmds.setAttr(shader+".subsurfaceScale",.22)
    if name in ("Iris","Pupil","Eyes"):
        cmds.setAttr(shader+".coat",.28)
        cmds.setAttr(shader+".coatRoughness",.065)
    sg = cmds.sets(name=shader+"SG",empty=True,renderable=True,noSurfaceShader=True)
    cmds.connectAttr(shader+".outColor",sg+".surfaceShader")
    return sg


def texture(name,filename=None):
    node = cmds.shadingNode("file",asTexture=True,isColorManaged=True,name=name)
    place = cmds.shadingNode("place2dTexture",asUtility=True,name=name+"_Repeat")
    for source,target in (("outUV","uvCoord"),("outUvFilterSize","uvFilterSize"),
                          ("wrapU","wrapU"),("wrapV","wrapV"),("repeatUV","repeatUV"),
                          ("coverage","coverage"),("offset","offset")):
        cmds.connectAttr(place+"."+source,node+"."+target)
    relative = "sourceimages/Meridian/"+(filename or name+".png")
    if not Path(cmds.workspace(query=True,rootDirectory=True),relative).is_file():
        raise ValueError("Missing character texture "+relative)
    om.MSelectionList().add(node+".fileTextureName").getPlug(0).setString(relative)
    cmds.setAttr(node+".ignoreColorSpaceFileRules",True)
    cmds.setAttr(node+".colorSpace","Raw",type="string")
    cmds.setAttr(node+".filter",.65)
    return node


def relative_textures():
    """Maya resolves file attributes on open. Store project-relative strings on save."""
    root = Path(cmds.workspace(query=True,rootDirectory=True)).resolve()
    for node in cmds.ls(type="file"):
        plug = om.MSelectionList().add(node+".fileTextureName").getPlug(0)
        path = (root/plug.asString()).resolve()
        if not path.is_file():
            raise ValueError("Missing file on "+node)
        relative = path.relative_to(root)
        if relative.parts[:2]!=("sourceimages","Meridian"):
            raise ValueError("Unrecognized Meridian texture on "+node)
        plug.setString(relative.as_posix())


def textile():
    normal = texture("Jersey_normal")
    roughness = texture("Jersey_roughness")
    # Only the explicitly scaled test texture needs compensation. The node
    # name and the original linear map stay compatible with older projects.
    scaled = Path(cmds.workspace(query=True,rootDirectory=True),"sourceimages/Meridian/Jersey_dye_x32.png")
    if scaled.is_file():
        dye = texture("Jersey_dye",scaled.name)
        cmds.setAttr(dye+".colorGain",1./32,1./32,1./32,type="float3")
    else:
        dye = texture("Jersey_dye")
    for component in "RGB":
        cmds.connectAttr(dye+".outColorR","M_Knit.baseColor"+component)
    bump = cmds.shadingNode("bump2d",asUtility=True,name="Jersey_Tangent")
    cmds.setAttr(bump+".bumpInterp",1)
    cmds.setAttr(bump+".bumpDepth",.76)
    cmds.connectAttr(normal+".outAlpha",bump+".bumpValue")
    cmds.connectAttr(bump+".outNormal","M_Knit.normalCamera")
    cmds.connectAttr(roughness+".outColorR","M_Knit.specularRoughness")


def complexion():
    face = texture("Complexion_dye")
    rough = texture("Complexion_roughness")
    eye = texture("Iris_dye")
    arm = texture("Arm_dye")
    for attr in ("baseColor","subsurfaceColor"):
        cmds.connectAttr(face+".outColor","M_Complexion."+attr)
        cmds.connectAttr(arm+".outColor","M_Arm."+attr)
    cmds.connectAttr(rough+".outColorR","M_Complexion.specularRoughness")
    cmds.connectAttr(eye+".outColor","M_Iris.baseColor")


def skeleton(entries):
    locations = {}
    group = cmds.createNode("transform",name="Skeleton",parent="Meridian")
    for name,parent,xyz in entries:
        locations[name] = xyz
        joint = cmds.createNode("joint",name=name,parent=parent or group)
        origin = locations[parent] if parent else (0,0,0)
        cmds.setAttr(joint+".translate",*[(b-a)*.1 for a,b in zip(origin,xyz)])
        cmds.setAttr(joint+".radius",1.8 if "_" not in name else .66)
    cmds.setAttr(group+".visibility",False)


def skin(obj,influences,weights):
    if not influences:
        return
    if len(influences)==1:
        cmds.parentConstraint(influences[0],obj,maintainOffset=True,name=obj+"_Rigid")
        return
    cluster = cmds.skinCluster(influences,obj,toSelectedBones=True,normalizeWeights=0,
                               maximumInfluences=len(influences),skinMethod=1,
                               name=obj+"_DQ")[0]
    fn = oma.MFnSkinCluster(om.MSelectionList().add(cluster).getDependNode(0))
    order = [influences.index(j.partialPathName()) for j in fn.influenceObjects()]
    indices = om.MIntArray([order.index(i) for i in range(len(influences))])
    component = om.MFnSingleIndexedComponent()
    all_vertices = component.create(om.MFn.kMeshVertComponent)
    component.setCompleteData(len(weights)//len(influences))
    dag = path_to(shape_of(obj))
    fn.setWeights(dag,all_vertices,indices,om.MDoubleArray(list(weights)),False)
    cmds.setAttr(cluster+".normalizeWeights",1)
    readback = fn.getWeights(dag,all_vertices,indices)
    if len(readback)!=len(weights) or max(abs(a-b) for a,b in zip(readback,weights))>1e-6:
        raise RuntimeError("Incorrect skin weights on "+obj)
    if cmds.getAttr(cluster+".skinningMethod")!=1:
        raise RuntimeError("Dual quaternion skinning was not enabled")


def nail_weights(name, influences, indices):
    """Rigidly bind the five 12 by 9 grids from hands.nails, including older packages."""
    digits = [name[:2] + d + "3" for d in ("Index", "Middle", "Ring", "Little", "Thumb")]
    if name not in ("L_Nails", "R_Nails") or sorted(influences) != sorted(digits):
        raise ValueError("Unexpected fingertip joints on " + name)
    rows, cols = 12, 9
    size = rows * cols
    corners = 6 * (rows - 1) * (cols - 1)
    if len(indices) != len(digits) * corners:
        raise ValueError("Unexpected nail topology on " + name)
    weights = array("f")
    for i, joint in enumerate(digits):
        plate = indices[i * corners:(i + 1) * corners]
        if set(plate) != set(range(i * size, (i + 1) * size)):
            raise ValueError("Unexpected digit ordering on " + name)
        weights.extend([float(j == joint) for j in influences] * size)
    return weights


def geometry(z,part,shading):
    name = part["name"]
    n = part["triangles"]
    obj = name+"Mesh" if cmds.objExists(name) else name
    parent = cmds.createNode("transform",name=obj,parent=part["group"])
    fn = om.MFnMesh()
    points = [om.MPoint(*v) for v in struct.iter_unpack("<3f",z.read(name+".cm"))]
    indices = array("i",z.read(name+".tri"))
    counts = [3]*n
    fn.create(points,counts,list(indices),parent=path_to(parent).node())
    fn.setName(obj+"Shape")
    if name in ("PlainPattern","Jersey"):
        uv = array("f",z.read("map1.uv"))
        fn.setUVs(list(uv[::2]),list(uv[1::2]))
        fn.assignUVs(counts,list(array("i",z.read("map1.tri"))))
    elif part.get("uv"):
        uv = array("f",z.read(part["uv"]))
        fn.setUVs(list(uv[::2]),list(uv[1::2]))
        fn.assignUVs(counts,list(indices))
    fn.setEdgeSmoothings(list(range(fn.numEdges)),[True]*fn.numEdges)
    fn.cleanupEdgeSmoothing()
    if part.get("skinNormals") and part["influences"]:
        ids, directions = [], []
        for i,nx,ny,nz in struct.iter_unpack("<I3f",z.read(part["skinNormals"])):
            if i>=len(points) or not .9999 < nx*nx+ny*ny+nz*nz < 1.0001:
                raise ValueError("Invalid skin normal on "+name)
            ids.append(i)
            directions.append(om.MVector(nx,ny,nz))
        # Maya 2022 captures the geometric values on lock. Assign the
        # authored directions afterwards, before the skinCluster is bound.
        fn.lockVertexNormals(ids)
        fn.setVertexNormals(directions,ids)
    fn.updateSurface()
    cmds.sets(parent,edit=True,forceElement=shading)
    influences = part["influences"]
    weights = array("f",z.read(name+".dq")) if len(influences)>1 else None
    if name in ("L_Nails","R_Nails"):
        # A spatial hand-weight field can cross from the index to the thumb.
        # The generator already specifies each plate's anatomical identity.
        weights = nail_weights(name,influences,indices)
        if len(weights) != len(influences)*len(points):
            raise ValueError("Unexpected nail vertex count on "+name)
    skin(parent,influences,weights)
    actual = mesh(parent)
    if actual.numVertices!=part["points"] or actual.numPolygons!=n:
        raise RuntimeError("Unexpected topology change at "+name)
    if name in ("UpperBody","BeltProxy","Jersey"):
        if list(actual.getVertices()[1])!=list(indices):
            raise RuntimeError("Unexpected ordering at "+name)
        if max(a.distanceTo(b) for a,b in zip(points,actual.getPoints(om.MSpace.kWorld)))>1e-4:
            raise RuntimeError("Skin bind offset at "+name)
    return parent


def camera(name,position,angles,focal,aspect=1.5):
    gate = 33. if aspect<1. else 36.
    transform,shape = cmds.camera(name=name,focalLength=focal,nearClipPlane=1,farClipPlane=2600,
                                  horizontalFilmAperture=gate*aspect/25.4,verticalFilmAperture=gate/25.4)
    if transform!=name:
        transform = cmds.rename(transform,name)
        shape = shape_of(transform)
    cmds.setAttr(transform+".translate",*position)
    cmds.setAttr(transform+".rotate",*angles)
    cmds.setAttr(shape+".filmFit",2)
    cmds.setAttr(shape+".overscan",1.025)
    cmds.setAttr(shape+".renderable",name=="PortraitCam")
    cmds.setAttr(transform+".visibility",False)
    cmds.parent(transform,"Cameras")
    for key in ("tx","ty","tz","rx","ry","rz","sx","sy","sz"):
        cmds.setAttr(transform+"."+key,lock=True)
    return transform


def cameras():
    cmds.createNode("transform",name="Cameras",parent="Meridian")
    cmds.setAttr("perspShape.renderable",False)
    cmds.setAttr("defaultResolution.width",1200)
    cmds.setAttr("defaultResolution.height",1600)
    cmds.setAttr("defaultResolution.deviceAspectRatio",.75)
    camera("PortraitCam",(19,135.5,336),(-1.,3.25,0),83,.75)
    camera("KnitCam",(-8,137.6,219),(-.93,-2.2,0),125,1.)
    camera("FullCam",(36,111,525),(-1.62,3.95,0),86,.75)
    camera("SideCam",(378,133.1,6),(0,89,0),93,.75)
    camera("BackCam",(-21,134,-365),(-1.,-176.7,0),90,.75)
    camera("ElbowCam",(82,123.5,78),(-4.,38.,0),89,1.)
    cmds.setAttr("persp.translate",65,142,282)
    cmds.setAttr("persp.rotate",-3.8,13,0)
    cmds.setAttr("perspShape.focalLength",52)
    cmds.setAttr("perspShape.centerOfInterest",292)


def build(package,end,pattern=True,study=False):
    cmds.file(new=True,force=True)
    cmds.currentUnit(linear="cm",time="ntsc")
    cmds.playbackOptions(minTime=0,maxTime=end,animationStartTime=0,animationEndTime=end)
    cmds.currentTime(0)
    with zipfile.ZipFile(str(package)) as z:
        doc = json.loads(z.read("character.json"))
        cmds.createNode("transform",name="Meridian")
        if study:
            # A portable, static dress form with no texture or rig dependencies.
            materials = {"UpperBody":("Form",((.52,.45,.36),.62,0.)),
                         "Jersey":("Knit",((.064,.103,.135),.59,0.))}
            for part in doc["parts"]:
                if part["name"] not in materials:
                    continue
                name,props = materials[part["name"]]
                parent = cmds.createNode("transform",name=part["group"],parent="Meridian")
                geometry(z,dict(part,group=parent,influences=[]),shade(name,props))
            cmds.setAttr("persp.translate",21,135,133)
            cmds.setAttr("persp.rotate",-1.,9.,0)
            cmds.setAttr("perspShape.focalLength",39)
            cmds.setAttr("perspShape.centerOfInterest",134)
            cmds.select(clear=True)
            return
        skeleton(doc["joints"])
        materials = {part["material"] for part in doc["parts"]}
        groups = {part["group"] for part in doc["parts"]}
        for name in sorted(groups):
            grp = cmds.createNode("transform",name=name,parent="Meridian")
            if name in ("Fitting","Underlay"):
                cmds.setAttr(grp+".visibility",False)
        shading = {name:shade(name,doc["materials"][name]) for name in sorted(materials)}
        textile()
        if "Complexion" in materials:
            complexion()
        for part in doc["parts"]:
            if not pattern and part["name"]=="PlainPattern":
                continue
            if part["points"]>10000:
                print("Build",part["name"],part["points"],flush=True)
            geometry(z,part,shading[part["material"]])
    cameras()
    cmds.select(clear=True)
