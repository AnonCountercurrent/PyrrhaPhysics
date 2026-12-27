"""Snapshot evaluated world-space meshes for independent gap and shading tests."""
import argparse
from array import array
import hashlib
import json
import math
import os
from pathlib import Path
import zipfile

from maya import cmds,standalone
from maya.api import OpenMaya as om

from meridian_model import mesh


def verify_axes(fn):
    """Sample face-corner bases, including both sides of UV seams."""
    normals = fn.getNormals(om.MSpace.kWorld)
    tangent = fn.getTangents(om.MSpace.kWorld,"map1")
    bitangent = fn.getBinormals(om.MSpace.kWorld,"map1")
    ids = fn.getNormalIds()[1]
    count = len(ids)
    if len(normals)!=fn.numVertices or len(tangent)!=count or len(bitangent)!=count:
        raise RuntimeError("Missing or split axes on Jersey")
    vertices = fn.getVertices()[1]
    uv = fn.getAssignedUVs("map1")[1]
    if len(uv)!=count or len(vertices)!=count:
        raise RuntimeError("Incomplete garment UVs")
    checked = set(range(0,count,max(1,count//18000)))
    first = {}
    seams = 0
    for corner in range(count):
        other = first.setdefault(vertices[corner],corner)
        if uv[corner]!=uv[other]:
            checked.update((corner,other))
            seams += 1
    minimum,maximum,reverse = 1.,0.,0
    values = array("f")
    for i in sorted(checked):
        n,t,b = normals[ids[i]],tangent[i],bitangent[i]
        lengths = [v.length() for v in (n,t,b)]
        if not all(math.isfinite(x) and x>0 for x in lengths):
            raise ValueError("Invalid direction on face "+str(i//3))
        n,t,b = n.normal(),t.normal(),b.normal()
        err = max(abs(n*t),abs(t*b),abs(b*n))
        sign = (n^t)*b
        maximum = max(maximum,err)
        minimum = min(minimum,abs(sign))
        reverse += sign<0
        values.extend((n.x,n.y,n.z,t.x,t.y,t.z,b.x,b.y,b.z))
    if minimum<.99 or reverse:
        raise RuntimeError("Invalid tangent basis: {} min determinant, {} reversed".format(minimum,reverse))
    return dict(normals=len(normals),tangents=len(tangent),seamCorners=seams,samples=len(checked),
                maxBasisDot=maximum,minDeterminant=minimum,negativeHandedness=reverse,
                axesHash=hashlib.sha256(values.tobytes()).hexdigest())


def coordinates(fn):
    xyz = array("f")
    for p in fn.getPoints(om.MSpace.kWorld):
        xyz.extend((.01*p.x,.01*p.y,.01*p.z))
    return xyz.tobytes()


def nail_frame(fn,name):
    """Compare nails in distal-joint space so whole-hand motion is irrelevant."""
    digits = ("Index", "Middle", "Ring", "Little", "Thumb")
    points = fn.getPoints(om.MSpace.kWorld)
    if len(points) % len(digits):
        raise ValueError("Unexpected nail count on " + name)
    count = len(points) // len(digits)
    result = []
    for i, digit in enumerate(digits):
        joint = name[:2] + digit + "3"
        inverse = om.MSelectionList().add(joint).getDagPath(0).inclusiveMatrixInverse()
        result.extend(points[v] * inverse for v in range(i*count, (i+1)*count))
    return result


def verify_nails(fn,name,bind):
    current = nail_frame(fn,name)
    reference = bind.setdefault(name,current)
    if len(current) != len(reference):
        raise RuntimeError("Changed nail count on " + name)
    delta = 10.*max(a.distanceTo(b) for a,b in zip(current,reference))
    if not math.isfinite(delta) or delta > .001:
        raise RuntimeError("Non-rigid nail on {} ({} mm)".format(name,delta))
    return delta


def snapshot(scene,package,folder,frames,axes,only):
    with zipfile.ZipFile(str(package)) as z:
        parts = json.loads(z.read("character.json"))["parts"]
        if only:
            parts = [p for p in parts if p["name"] in only]
            if len(parts)!=len(only):
                raise ValueError("Check part names")
        else:
            parts = [p for p in parts if p["group"] not in ("Underlay","Fitting") or p["name"]=="BeltProxy"]
        folder.mkdir(parents=True)
        info = dict(scene=scene.name,frames=[],parts=[p["name"] for p in parts])
        bind = {}
        for frame in frames:
            dest = folder/str(frame)
            dest.mkdir()
            cmds.currentTime(frame)
            item = dict(frame=frame)
            for p in parts:
                name = p["name"]
                obj = name+"Mesh" if cmds.objExists(name+"Mesh") else name
                fn = mesh(obj)
                if fn.numVertices!=p["points"] or fn.numPolygons!=p["triangles"]:
                    raise ValueError("Unexpected topology on "+name)
                faces = z.read(name+".tri")
                if frame==frames[0] and array("I",fn.getVertices()[1]).tobytes()!=faces:
                    raise ValueError("Changed indexing on "+name)
                if name in ("L_Nails","R_Nails"):
                    item.setdefault("nailDriftMm",{})[name] = verify_nails(fn,name,bind)
                points = coordinates(fn)
                (dest/(name+".xyz")).write_bytes(points)
                (dest/(name+".tri")).write_bytes(faces)
                if name=="Jersey":
                    item["positionsHash"] = hashlib.sha256(points).hexdigest()
                    if axes:
                        item["shading"] = verify_axes(fn)
            info["frames"].append(item)
            print(json.dumps(item),flush=True)
        (folder/"frames.json").write_text(json.dumps(info,indent=2),encoding="utf-8")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scene")
    parser.add_argument("package",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("frames",nargs="+",type=int)
    parser.add_argument("--axes",action="store_true")
    parser.add_argument("--only",nargs="+")
    parser.add_argument("--model",action="store_true")
    args = parser.parse_args()
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    scene = project/"scenes"/args.scene
    package = args.package.resolve()
    folder = args.folder.resolve()
    standalone.initialize(name="python")
    try:
        if not args.model:
            import pyrrha_physics
            pyrrha_physics.load_plugin()
        cmds.workspace(project.as_posix(),openWorkspace=True)
        cmds.file(scene.as_posix(),open=True,force=True)
        snapshot(scene,package,folder,args.frames,args.axes,args.only)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
