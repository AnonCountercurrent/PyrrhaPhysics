"""Inspect the same shoulder cuts on one fitted preview, one light and one camera."""
from hashlib import sha256
import json
from array import array
import os
from pathlib import Path

from maya import cmds, OpenMaya as legacy
from maya.api import OpenMaya as om
from pyrrha_physics._qt import QtGui

from clip_preview_test import error_mm, expected, read_samples, status
from lighting import material, panel
from mapped_ui import opened, sample
from motion_filter_ui import digest
from motion_view_ui import transform
from redraw import stable
from sleeve_basis import checked, require
from sleeve_comparison_ui import checked_shader
from sleeve_preview import aim
from wrap import shape


TIMES = (24, 30, 31, 32, 33, 34, 35, 36, 37, 55, 72, 143)
WITNESSES = dict(arm=(592,622,3./56.), corner=(622,652,55./56.))
LIGHTS = dict(east=(-12,60,0), west=(-12,-60,0))
WIDTH = 5.5


def position(values, a, b, amount):
    return [(1.-amount)*values[a][k]+amount*values[b][k] for k in range(3)]


def projected(view, p):
    world, projection = legacy.MMatrix(), legacy.MMatrix()
    view.modelViewMatrix(world)
    view.projectionMatrix(projection)
    q = legacy.MPoint(*p)*world*projection
    return [(1.+q.x/q.w)*view.portWidth()*.5,(1.-q.y/q.w)*view.portHeight()*.5]


def hit(mesh, p):
    # Cast toward the front of the cloth at the projected fit location.
    start = om.MFloatPoint(p[0],p[1],p[2]+100)
    value = shape(mesh).closestIntersection(start, om.MFloatVector(0,0,-1),
                                           om.MSpace.kWorld, 200., False, tolerance=.0001)
    if not value:
        return None
    return dict(face=int(value[2]), depthMm=10.*(value[0].z-p[2]))


def surface(obj):
    mesh = shape(obj)
    values = sha256()
    raw = array("d")
    for v in mesh.getPoints(om.MSpace.kWorld):
        raw.extend((v.x,v.y,v.z))
    values.update(raw.tobytes())
    for group in (mesh.getVertices(), mesh.getNormalIds()):
        for indices in group:
            values.update(array("i",indices).tobytes())
    return values.hexdigest()


def check_gray(file):
    img = QtGui.QImage(file.as_posix())
    require(not img.isNull(), "Missing draw")
    color = img.pixel(img.width()//2, img.height()//2)
    channels = (QtGui.qRed(color),QtGui.qGreen(color),QtGui.qBlue(color))
    require(max(channels)-min(channels)<=1, "Unexpected shader "+file.name)


def sources(project, proof, package):
    task = json.loads(checked(project/proof["task"],proof["taskSha256"]))
    old = json.loads(checked(project/task["baseline"],task["baselineSha256"]))["result"]
    current = task["result"]
    require(old["verified"] and current["verified"] and current["id"] == package["id"] and
            current["report"] == package["review"] and "seamPadding" not in old["report"] and
            current["report"]["seamPadding"] == dict(algorithm="cutLinear",version=1,pixels=10048)
            and current["report"]["receiverSha256"] == old["report"]["receiverSha256"],
            "Wrong control or source")
    files = {}
    for mode, doc in (("old",old),("new",current)):
        base = project/"data"/"pyrrha"/"clipMaps"/doc["id"]
        delivery = json.loads(checked(base/"motion.json",doc["batchSha256"]))
        require(delivery["review"] == doc["report"], "Changed clip")
        frames = {}
        for t in TIMES:
            entry = delivery["frames"][t-24]
            channel = entry["normal"]
            require(entry["frame"] == t and channel["path"]=="normal.%04d.png"%(t-23),
                    "Unexpected image numbering")
            path = base/channel["path"]
            checked(path,channel["sha256"])
            frames[t] = path
        files[mode] = frames
    return files, old


def checks(root, log):
    from pyrrha_physics import map_material
    project, proof, ref, package = opened(root)
    files, old = sources(project, proof, package)
    doc = package["review"]
    mat = proof["material"]
    low, high = mat["shape"], proof["proof"]["source"]
    clip = project/"data"/"pyrrha"/"fitClips"/doc["clipId"]
    samples = read_samples(clip)
    cache, = cmds.ls(doc["source"]["cacheId"])
    cmds.setAttr("Body.visibility",False)
    cmds.setAttr(mat["shader"]+".color",.8,.8,.8)
    view, cam, light = panel("CutReview",WIDTH,(18,139,5))
    out = project/"images"/root.name
    out.mkdir()
    info = dict(version=1, stem=os.environ["PYRRHA_GUI_DEMO"], receipt=os.environ["PYRRHA_GUI_RECEIPT"],
                old=old["id"], before=old["batchSha256"], new=ref.id, after=ref.stamp,
                lights=LIGHTS, witnesses=WITNESSES, times=TIMES, width=view.portWidth(),
                height=view.portHeight(), cm=WIDTH, samples={}, files={},
                view=cmds.colorManagementPrefs(query=True,viewTransformName=True))
    log("Camera {} x {} {}".format(info["width"],info["height"],info["view"]))
    yield 450
    cmds.setAttr(transform(low)+".visibility",False)
    yield 130
    yield from stable(view,out,info,"empty",log)
    cmds.setAttr(transform(low)+".visibility",True)
    manual = checked_shader(project,"CutManual",files["old"][24])
    node = "CutManualRGB"
    neutral = material("HighGray")
    # Present the same evaluated object on a separate display shape with
    # a dedicated Lambert. Avoid duplicating/recomputing smooth normals.
    reference = cmds.createNode("transform", name="HighControl#")
    cmds.xform(reference,worldSpace=True,matrix=cmds.xform(transform(high),q=True,worldSpace=True,matrix=True))
    gray, = cmds.ls(cmds.createNode("mesh",parent=reference),long=True)
    cmds.connectAttr(high+".outMesh",gray+".inMesh")
    cmds.sets(gray,edit=True,forceElement=neutral)
    cmds.setAttr(reference+".visibility",False)
    cmds.select(clear=True)
    yield 300

    def capture(t, sample_info, mode, obj, group):
        require(cmds.ls(visible=True, type="mesh", long=True, noIntermediate=True) == [obj] and
                cmds.sets(obj,isMember=group) and cmds.getAttr(cache+".outStatus")=="cache" and
                cmds.currentTime(q=True)==t,"View state changed")
        if mode!="high":
            sample_info["poses"][mode]=digest(obj)
        for name, target in sample_info["cameras"].items():
            aim(cam,target["point"],(0,0,0),WIDTH)
            for side,angles in LIGHTS.items():
                cmds.setAttr(light+".rotate",*angles)
                yield 55
                label = "{}-{}-{}-{}".format(t,name,side,mode)
                yield from stable(view,out,info,label,log)
                check_gray(out/(label+".png"))
                locations = [projected(view,p) for p in target["track"]]
                mid = locations[1]
                require(abs(mid[0]-info["width"]*.5)<.2 and abs(mid[1]-info["height"]*.5)<.2,
                        "Off-center camera "+str(mid))
                if "pixels" not in target:
                    target["pixels"] = locations
                require(all(abs(a-b)<.02 for p,q in zip(locations,target["pixels"]) for a,b in zip(p,q)),
                        "View registration drift")

    def assign(obj, group):
        if not cmds.sets(obj,isMember=group):
            cmds.sets(obj,edit=True,forceElement=group)
        cmds.select(clear=True)

    for t in TIMES:
        image = sample(proof, ref, package, t)
        require(image == files["new"][t].name and
                Path(map_material.resolved(mat["file"])).samefile(files["new"][t]), "Sequence not resolved")
        status(proof["preview"],"clip")
        mm = error_mm(low,expected(samples,t))
        require(mm<.001 and cmds.polyEvaluate(high,vertex=True)==80806 and
                cmds.polyEvaluate(high,face=True)==160720, "Wrong pose")
        points = shape(low).getPoints(om.MSpace.kWorld)
        data = dict(errorMm=mm, image=image, poses={}, cameras={})
        for key, (a,b,r) in WITNESSES.items():
            p = position(points,a,b,r)
            path = [position(points,a,b,value) for value in (0., r, 1.)]
            data["cameras"][key] = dict(point=p,track=path,lowHit=hit(low,p),highHit=hit(high,p))
        info["samples"][t] = data

        yield from capture(t,data,"sequence",low,mat["group"])
        # Reassigning the live mesh can recompute its tangents. Freeze just
        # this frame and change only the texture path across both trials.
        copy = cmds.duplicate(transform(low),returnRootsOnly=True,name="CutControl#")[0]
        cmds.delete(copy,constructionHistory=True)
        fixed, = cmds.listRelatives(copy,shapes=True,noIntermediate=True,fullPath=True)
        cmds.setAttr(transform(low)+".visibility",False)
        cmds.setAttr(copy+".visibility",True)
        cmds.setAttr(fixed+".visibility",True)
        assign(fixed,manual)
        for mode in ("new","old","repeat"):
            path = files["old" if mode=="old" else "new"][t]
            cmds.setAttr(node+".fileTextureName",path.as_posix(),type="string")
            require(cmds.getAttr(node+".colorSpace")=="Raw" and
                    not cmds.getAttr(node+".useFrameExtension") and
                    Path(map_material.resolved(node)).samefile(path),"Manual path not resolved")
            yield from capture(t,data,mode,fixed,manual)
        poses = data["poses"]
        require(poses["new"] == poses["old"] == poses["repeat"],"Fixed mesh changed at "+str(t))
        data["liveDifferences"] = [k for k,v in poses["new"].items() if v!=poses["sequence"][k]]
        require(set(data["liveDifferences"]) <= {"tangent","bitangent"},
                "Changed pose at "+str(t)+str(data["liveDifferences"]))
        cmds.setAttr(copy+".visibility",False)
        cmds.setAttr(reference+".visibility",True)
        cmds.select(clear=True)
        data["reference"] = surface(high)
        require(surface(gray)==data["reference"], "Changed reference mesh")
        normals = [shape(obj).getNormals(om.MSpace.kWorld) for obj in (gray,high)]
        require(len(normals[0])==len(normals[1])==80806,"Unexpected normal count")
        data["maxNormalDifference"] = max((a-b).length() for a,b in zip(*normals))
        require(data["maxNormalDifference"]<1.e-6,"Changed smooth normal")
        yield from capture(t,data,"high",gray,neutral)
        cmds.setAttr(reference+".visibility",False)
        cmds.setAttr(transform(low)+".visibility",True)
        log("Frame {} . {} captures".format(t,len(info["files"])))
    cmds.setAttr(transform(low)+".visibility",False)
    yield 150
    yield from stable(view,out,info,"last",log)
    ref.check()
    checked(project/proof["scene"],proof["sceneSha256"])
    sources(project,proof,package)
    raw = (json.dumps(info,indent=2,allow_nan=False)+"\n").encode()
    with (root/"measure.json").open("xb") as stream:
        stream.write(raw)
    log("Captured {} images {}".format(len(info["files"]),sha256(raw).hexdigest()))
