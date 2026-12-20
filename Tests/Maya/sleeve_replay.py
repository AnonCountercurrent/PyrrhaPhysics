"""A self-contained Maya scene for the projected, discretely sampled sleeve trial."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from struct import iter_unpack
from uuid import uuid4

from maya import cmds, standalone, OpenMaya as legacy, OpenMayaRender as render
from maya.api import OpenMaya as om

from lighting import material
from sleeve_basis import apply_projection, checked, duplicate, layout, load_pair, require, surfaces
from sleeve_rig import DRIVERS, character, read_pose, surface


RECEIVER = "CheckedReceiver"
FILE = "SleeveDetailRGB"
DEFORMER = "ProjectedFrames"


def images(project, doc):
    path = project/doc["textureFile"]
    require(path.resolve().parents[4] == (project/"data").resolve() and path.name == "mixed.json",
            "Expected project textures")
    meta = json.loads(checked(path, doc["mixSha256"]))
    request = meta["request"]
    require(meta["version"] == request["version"] == 2 and request["naming"] == "sequence" and
            request["atlasSha256"] == doc["atlasSha256"] and
            request["layers"] == doc["controls"][1:] and request["neutral"] == "Neutral" and
            request["regions"] == doc["regions"] and
            request["samples"] == [dict(frame=v["frame"], coefficients=v["coefficients"]) for v in doc["rows"]]
            and len(meta["outputs"]) == len(doc["rows"]), "Wrong texture stack")
    result = {}
    for k, entry in enumerate(meta["outputs"], 1):
        row = entry["normal"]
        require(entry["frame"] == entry["fileFrame"] == k and row["path"] == "normal.%04d.png" % k and
                row["bitsPerChannel"] == 16, "Wrong texture number")
        result[k] = path.parent/row["path"]
        checked(result[k], row["sha256"])
    return result


def step(plug, t, value):
    cmds.setKeyframe(plug, time=t, value=value, inTangentType="linear", outTangentType="step")


def build(rig, folder, doc, sequence):
    rows = doc["rows"]
    low = rig["low"]["name"]
    receiver = duplicate(low)
    require(receiver == RECEIVER, "Unexpected receiver name")
    targets = []
    for row in rows:
        name = cmds.duplicate(receiver, name="Pose%04d" % row["frame"], returnRootsOnly=True)[0]
        apply_projection(rig, name, folder, row)
        targets.append(name)
    node = cmds.blendShape(*(targets+[receiver]), origin="local", name=DEFORMER)[0]
    cmds.delete(targets)
    cmds.setAttr(rig["body"]["name"]+".visibility", False)
    group = material("SleeveDetail", sequence, color=(.055, .245, .315))
    cmds.sets(receiver, edit=True, forceElement=group)
    cmds.setAttr(FILE+".useFrameExtension", True)
    for k, row in enumerate(rows):
        frame = row["frame"]
        weight = "{}.weight[{}]".format(node, k)
        for offset in (-1, 0, 1):
            step(weight, frame+offset, float(not offset))
        for plug, sign, value in zip(DRIVERS, (-1, 1, 1), row["angles"]):
            step(plug, frame, sign*value)
        step(FILE+".frameExtension", frame, frame)
    cmds.playbackOptions(minTime=1, maxTime=doc["cycle"], animationStartTime=1,
                         animationEndTime=len(rows), by=1)
    cmds.addAttr(receiver, longName="previewNotes", dataType="string")
    labels = ", ".join("{} {}".format(r["frame"], r["name"]) for r in rows[doc["cycle"]:])
    cmds.setAttr(receiver+".previewNotes", "Checked integer frames 1-{} | {}".format(doc["cycle"], labels),
                 type="string", lock=True)
    cmds.currentTime(doc["apex"])
    cmds.select(clear=True)
    return sha256(layout(surface(receiver))).hexdigest()


def check_frame(root, folder, row, signature, texture):
    frame = row["frame"]
    cmds.currentTime(frame, update=True)
    require(max(abs(a-b) for a, b in zip(read_pose(), row["angles"])) < 1.e-7, "Different angles")
    require(cmds.getAttr(FILE+".frameExtension") == frame and cmds.getAttr(FILE+".useFrameExtension")
            and cmds.getAttr(FILE+".colorSpace") == "Raw", "Changed sequence or color space")
    require(cmds.isConnected(FILE+".outAlpha", "SleeveDetailTangent.bumpValue") and
            cmds.isConnected("SleeveDetailTangent.outNormal", "SleeveDetail.normalCamera") and
            cmds.getAttr("SleeveDetailTangent.bumpInterp") == 1, "Changed shader")
    first = Path(cmds.getAttr(FILE+".fileTextureName"))
    require((root/first).resolve() == texture.with_name("normal.0001.png").resolve(),
            "Texture path changed")
    items = legacy.MSelectionList()
    items.add(FILE)
    obj = legacy.MObject()
    items.getDependNode(0, obj)
    resolved = render.MRenderUtil.exactFileTextureName(obj)
    require(resolved and Path(resolved).samefile(texture), "Maya did not resolve frame "+str(frame))
    mesh = surface(RECEIVER)
    require(sha256(layout(mesh)).hexdigest() == signature, "Changed receiver ordering")
    active = cmds.getAttr(DEFORMER+".weight[*]")
    require(len(active) >= frame and active[frame-1] == 1 and sum(abs(x) for x in active) == 1,
            "Wrong blend shape weight")
    check = row["geometry"]
    path = folder/check["folder"]
    raw = checked(path/"points.bin", check["pointSha256"])
    pts = [om.MPoint(*(v*100 for v in p)) for p in iter_unpack("<3f", raw)]
    maximum = max(p.distanceTo(q) for p, q in zip(pts, mesh.getPoints(om.MSpace.kWorld)))*10
    require(maximum < .001, "Moved vertex at frame {} by {} mm".format(frame, maximum))
    rig = dict(low=dict(name="Knit"), body=dict(name="Body"))
    surfaces(checked(path/"input.bin", check["inputSha256"]), rig)
    return maximum


def project_copy(original, target, project, texture):
    # Maya 2022 expands the file node path on save. Only normalize the one
    # known reference in our own generated scene. Drop its optional cached
    # resolver entry instead of shipping a stale path and CRC.
    base, image = project.as_posix().encode(), texture.as_posix().encode()
    lines = original.read_bytes().splitlines(keepends=True)
    out = []
    count = 0
    skip_end = False
    for line in lines:
        if skip_end:
            require(line.strip() == b"-scn;", "Unexpected scene metadata")
            skip_end = False
            continue
        if b"externalContentTable" in line:
            if line.startswith(b"dataStructure "):
                continue
            require(line.startswith(b"applyMetadata ") and line.count(b"fileTextureName") == 1
                    and b"SleeveDetailRGB" in line, "Unexpected external content")
            skip_end = True
            continue
        if b'setAttr ".ftn"' in line:
            for slash in (b"//", b"/"):
                line = line.replace(base+slash+image, image)
            require(b'"'+image+b'"' in line, "Unknown file node")
            count += 1
        out.append(line)
    raw = b"".join(out)
    require(count == 1 and not skip_end and base not in raw, "Expected one relative file texture")
    with target.open("xb") as stream:
        stream.write(raw)
    return raw


def run(take, digest):
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    cmds.workspace(project.as_posix(), openWorkspace=True)
    folder, doc = load_pair(project, take, digest)
    require(doc["stage"] == "preview", "Expected a preview cycle")
    textures = images(project, doc)
    rig = character()
    sequence = textures[1].relative_to(project)
    identity = build(rig, folder, doc, sequence)
    rows = doc["rows"]
    group = "SleeveMotion_"+uuid4().hex[:12]
    target = project/"scenes"/group/"Wrinkles.ma"
    target.parent.mkdir(parents=True)
    original = project/"data"/group/"generated.ma"
    original.parent.mkdir()
    cmds.file(rename=original.as_posix())
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.file(new=True, force=True)
    source = project_copy(original, target, project, sequence)
    cmds.file(target.as_posix(), open=True, force=True, prompt=False)
    traversal = list(range(1, len(rows)+1))
    traversal += traversal[::-1]+[doc["cycle"], doc["apex"], 4, 2, len(rows), 1]
    checks = []
    for k in traversal:
        checks.append(check_frame(project, folder, rows[k-1], identity, textures[k]))
    raw = json.dumps(dict(version=1, pair=take, pairSha256=digest, scene=target.relative_to(project).as_posix(),
                          sceneSha256=sha256(source).hexdigest(), layout=identity, traversal=traversal,
                          peakMm=max(checks), images=sequence.as_posix()), indent=2).encode()
    destination = project/"data"/group
    with (destination/"replay.json").open("xb") as stream:
        stream.write(raw)
    print("REPLAY", group, sha256(raw).hexdigest(), len(traversal), max(checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("take")
    parser.add_argument("digest")
    args = parser.parse_args()
    standalone.initialize(name="python")
    try:
        run(**vars(args))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
