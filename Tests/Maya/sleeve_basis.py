"""Rebuild a procedural rig and measure tangents on the accepted output vertices in Maya."""
import argparse
from array import array
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
from struct import iter_unpack, unpack_from
import sys
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from sleeve_rig import DRIVERS, character, read_pose, surface


def require(value, message):
    if not value:
        raise ValueError(message)


def checked(path, digest):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == digest, "Changed "+path.name)
    return raw


def packed(data, code="f"):
    return array(code, data).tobytes()


def layout(mesh, uv_set="map1"):
    counts, ids = mesh.getVertices()
    uvc, index = mesh.getAssignedUVs(uv_set)
    require(list(counts) == list(uvc) == [3]*3280 and mesh.numVertices == 1702,
            "Unexpected sleeve receiver")
    coords = mesh.getUVs(uv_set)
    return packed(ids, "I")+packed(index, "I")+packed(
        v for pair in zip(*coords) for v in pair)


def duplicate(low):
    # Copy the bind shape only. Its history must not override the projected points.
    name = cmds.duplicate(low, name="CheckedReceiver", returnRootsOnly=True)[0]
    cmds.delete(name, constructionHistory=True)
    cmds.setAttr(low+".visibility", False)
    require(layout(surface(low)) == layout(surface(name)), "Duplicate changed face/UV order")
    return name


def sample(mesh):
    space = om.MSpace.kWorld
    xyz = packed((.01*p[i] for p in mesh.getPoints(space) for i in range(3)), "d")
    normals = mesh.getNormals(space)
    counts, ids = mesh.getNormalIds()
    require(list(counts) == [3]*3280, "Invalid corner counts")
    normal = packed(normals[k][i] for k in ids for i in range(3))
    tangent = packed(v[i] for v in mesh.getTangents(space, "map1") for i in range(3))
    bitangent = packed(v[i] for v in mesh.getBinormals(space, "map1") for i in range(3))
    require(len(xyz) == 1702*24 and len(normal) == len(tangent) == len(bitangent) == 3280*36,
            "Missing world space axes")
    return xyz+normal+tangent+bitangent


def set_pose(rig, row):
    for plug, sign, angle in zip(DRIVERS, (-1, 1, 1), row["angles"]):
        require(type(angle) in (int, float) and isfinite(angle), "Invalid driver")
        cmds.setAttr(plug, sign*angle)
    require(len(row["angles"]) == 3 and max(abs(x-y) for x, y in zip(
        read_pose(), row["angles"])) < 1.e-8, "Maya drive mismatch")


def surfaces(buf, rig):
    offset = 0
    errors = {}
    for name in ("low", "body"):
        mesh = surface(rig[name]["name"])
        count, size = unpack_from("<2I", buf, offset)
        require(count == mesh.numVertices and size == mesh.numPolygons, "Different input size")
        offset += 8
        points = [om.MPoint(*(v*100 for v in p))
                  for p in iter_unpack("<3f", buf[offset:offset+count*12])]
        offset += count*12
        require(packed(mesh.getVertices()[1], "I") == buf[offset:offset+size*12],
                "Different input triangle order")
        offset += size*12
        errors[name] = max(p.distanceTo(q) for p, q in zip(points, mesh.getPoints(om.MSpace.kWorld)))*10
        require(errors[name] < .001, "Different driver points")
    require(offset+2*1702*12 == len(buf), "Invalid bind or goal size")
    return errors


def apply_projection(rig, name, folder, row):
    doc = row["geometry"]
    require(doc["folder"] == "frame-%04d" % row["frame"] and doc["final"]["ok"], "Invalid frame")
    path = folder/doc["folder"]
    set_pose(rig, row)
    errors = surfaces(checked(path/"input.bin", doc["inputSha256"]), rig)
    raw = checked(path/"points.bin", doc["pointSha256"])
    pts = [om.MPoint(*(v*100 for v in p)) for p in iter_unpack("<3f", raw)]
    require(len(pts) == 1702 and all(isfinite(p[i]) for p in pts for i in range(3)), "Invalid output")
    mesh = surface(name)
    mesh.setPoints(pts, om.MSpace.kWorld)
    mesh.updateSurface()
    mesh = surface(name)
    errors["projected"] = max(p.distanceTo(q) for p, q in zip(
        pts, mesh.getPoints(om.MSpace.kWorld)))*10
    require(errors["projected"] < .001, "Projected geometry was overridden")
    return errors


def load_pair(project, take, digest):
    require(re.fullmatch("sleeve-pair-[0-9a-f]{8}", take), "Expected a sleeve sample")
    folder = project/"data"/take
    doc = json.loads(checked(folder/"pair.json", digest))
    require(doc["version"] == 1 and doc["stage"] in ("training", "blind", "preview")
            and [v["frame"] for v in doc["rows"]] == list(range(1, len(doc["rows"])+1)),
            "Unexpected sleeve sample order")
    return folder, doc


def run(take, digest):
    require(sys.byteorder == "little" and array("I").itemsize == 4, "Expected Windows x64")
    project = Path(os.environ["PYRRHA_TEST_PROJECT"])
    cmds.workspace(project.as_posix(), openWorkspace=True)
    folder, doc = load_pair(project, take, digest)
    target = folder/("basis-"+uuid4().hex[:8])
    target.mkdir()
    rig = character()
    low = rig["low"]["name"]
    receiver = duplicate(low)
    identity = layout(surface(receiver))
    records = []
    for row in doc["rows"]:
        errors = apply_projection(rig, receiver, folder, row)
        mesh = surface(receiver)
        require(layout(mesh) == identity, "Receiver layout changed")
        data = sample(mesh)+sample(surface(low))
        filename = "basis-%04d.bin" % row["frame"]
        with (target/filename).open("xb") as stream:
            stream.write(data)
        records.append(dict(frame=row["frame"], name=row["name"], file=filename,
                            pointSha256=row["geometry"]["pointSha256"], errorMm=errors,
                            bytes=len(data), sha256=sha256(data).hexdigest()))
        print(row["name"], errors, flush=True)
    report = dict(version=1, pairSha256=digest, space="world-m", stack=["projected", "skin"],
                  order=["points-f64", "normal-f32", "tangent-f32", "bitangent-f32"],
                  layout=sha256(identity).hexdigest(), records=records)
    raw = json.dumps(report, indent=2, allow_nan=False).encode("utf8")
    with (target/"basis.json").open("xb") as stream:
        stream.write(raw)
    print("BASIS", target.name, sha256(raw).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("take")
    parser.add_argument("digest")
    args = parser.parse_args()
    standalone.initialize(name="python")
    try:
        run(**vars(args))
    finally:
        standalone.uninitialize()
