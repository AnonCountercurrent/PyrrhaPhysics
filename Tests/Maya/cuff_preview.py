"""Show matching animated targets from verified poses in isolated Maya VP2."""
from hashlib import sha256
import json
import os

from maya import cmds
from maya.api import OpenMaya as om

from fixture import only,output
from hem_preview import render
from hem_rig import shade
from sleeve_pattern import Pattern
from sleeve_preview import studio,aim
from sleeve_rig import surface


def section(fn,pattern,segments):
    # Keep the whole left sleeve including the original armhole and the cut ends.
    # Numbering and winding are required to match before filtering by region.
    data = pattern.refine(segments)[0]
    sizes,indices = fn.getVertices()
    assert list(indices) == [v for t in data.faces for v in t]
    keep = [i for i,f in enumerate(data.faces) if pattern.regions[i//(segments*segments)]==1]
    points = fn.getPoints(om.MSpace.kWorld)
    order = sorted({v for i in keep for v in data.faces[i]})
    table = {v:j for j,v in enumerate(order)}
    xyz = [points[v] for v in order]
    faces = [table[v] for i in keep for v in data.faces[i]]
    ids = fn.getNormalIds()[1]
    normals = fn.getNormals(om.MSpace.kWorld)
    directions = [om.MVector(*normals[ids[3*i+k]]) for i in keep for k in range(3)]
    return xyz,faces,directions


def patch(label,inputs,x,color):
    xyz,faces,normals = inputs
    shape = om.MFnMesh()
    shape.create([p+om.MVector(x,0,0) for p in xyz],[3]*(len(faces)//3),faces)
    shape.setFaceVertexNormals(normals,[j//3 for j in range(len(faces))],faces)
    obj = cmds.rename(cmds.listRelatives(shape.fullPathName(),parent=True,fullPath=True)[0],label)
    shade(obj,label+"_Surface",color)
    placed = surface(obj).getPoints(om.MSpace.kWorld)
    assert max((q-p-om.MVector(x,0,0)).length() for p,q in zip(xyz,placed))<1e-5


def checks(root,log):
    project = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    file = project/"data"/name/"Flex120"/(os.environ["PYRRHA_GUI_REVIEW"]+".json")
    report = json.loads(file.read_bytes())
    cmds.workspace(project.as_posix(),openWorkspace=True)
    out = project/"images"/root.name
    out.mkdir(parents=True)
    data = []
    garments = Pattern(True)
    torso = Pattern(False)
    for stem,study in sorted(report.items(),key=lambda pair:pair[1]["travelMm"]):
        meta = json.loads((project/"data"/stem/"solve.json").read_bytes())
        job = meta["versions"]["Flex120"]
        assert job["verified"] and job["phase"]=="complete"
        assert study["travelMm"] == meta["settings"].get("travel_mm",0.)
        path = project/job["scene"]
        old = sha256(path.read_bytes()).hexdigest()
        cmds.file(path.as_posix(),open=True,force=True)
        cmds.currentTime(meta["end"])
        yield 250
        cache = only("pyrCache")
        assert cmds.getAttr(cache+".outStatus")=="cache"
        assert cmds.getAttr(cache+".manifestPath").endswith(job["job"]+"/result.json")
        high = om.MFnMesh(om.MSelectionList().add(output()).getDagPath(0))
        n = meta["settings"]["segments"]
        assert not meta["settings"]["minimum_mm"]
        cloth = section(high,garments,n)
        body = section(surface("Body"),torso,1)
        if data:
            assert max(p.distanceTo(q) for p,q in zip(data[0][2][0],body[0]))<1e-6
        data.append((int(study["travelMm"]),cloth,body))
        assert sha256(path.read_bytes()).hexdigest()==old
        log("Verified sleeve "+stem)
    cmds.file(new=True,force=True)
    cmds.currentUnit(linear="cm")
    assert 2<=len(data)<=3
    spacing = 53.
    for slot,(mm,cloth,body) in enumerate(data):
        x = spacing*(slot-(len(data)-1)*.5)
        patch("Sleeve_{}mm".format(mm),cloth,x,(.074,.244,.31))
        patch("Arm_{}mm".format(mm),body,x,(.52,.29,.18))
    yield 300
    view,cam = studio()
    yield 550
    for angle in (-63,-82,-42):
        scale = max(spacing*len(data),60.*view.portWidth()/view.portHeight())
        aim(cam,(33,131,14),(angle,0,0),scale)
        yield 250
        render(view,out/("sleeves-{}.png".format(-angle)),850)
    log("Sleeve travel from left to right "+str([d[0] for d in data]))
