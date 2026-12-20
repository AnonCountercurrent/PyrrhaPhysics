"""Isolate the effect of replacing just the stored cloth positions on a test grab."""
import json
import math
import re
import struct

from maya import cmds
from maya.api import OpenMaya as om

from fixture import only, output
from pressure_solve import stamp


def plug(node):
    selection = om.MSelectionList()
    selection.add(node)
    return om.MFnDependencyNode(selection.getDependNode(0)).findPlug("bindPositions",False)


def replace_positions(project, opt, source, rig):
    stem, token, row = opt.rebind
    assert re.fullmatch("PressureLift_[a-f0-9]{12}",stem) and re.fullmatch("Free[0-9]{2}",row)
    path = project/"data"/stem/"lift.json"
    assert stamp(path)==token
    data = json.loads(path.read_bytes())
    for key in ("clothId","grip","other","hem","colliders","topologyHash","vertices","workerSha256"):
        assert source[key]==data[key]
    assert source["boundSha256"]==data["sourceBoundSha256"] and data["settings"]["bound"]==opt.bound
    for key in ("strength","substeps","segments","palm_strength","phases"):
        assert data["settings"][key]==getattr(opt,key)
    item, = (v for v in data["versions"] if v["name"]==row)
    assert item["phase"]=="complete" and item["allPoints"] and not item["grab"]
    assert opt.gaps==[item["gapMm"]] and re.fullmatch("[a-f0-9]{32}",item["job"])
    folder = project/"cache"/"pyrrha"/item["job"]
    result = folder/"result.json"
    assert stamp(result)==item["resultSha256"]
    doc = json.loads(result.read_bytes())
    assert doc["clothId"]==data["clothId"] and doc["topologyHash"]==data["topologyHash"]
    coordinates = folder/"output"/"positions.bin"
    assert stamp(coordinates)==doc["outputHash"]
    count = data["vertices"]
    with coordinates.open("rb") as stream:
        stream.seek(20*count*12)
        expected = list(struct.iter_unpack("<3f",stream.read(count*12)))
    assert len(expected)==count
    cache = only("pyrCache")
    fallback = cmds.getAttr(cache+".manifestPath")
    assert fallback=="cache/pyrrha/{}/result.json".format(source["binding"]["job"])
    left = "Left_Grab"
    weights = cmds.getAttr(left+".weights")
    old = om.MPointArray(cmds.getAttr(left+".bindPositions"))
    assert len(old)==count and cmds.getAttr(left+".bindFrame")==20
    cmds.pyrAttachCache(result.relative_to(project).as_posix(),cloth=rig["cloth"])
    cmds.currentTime(20)
    assert cmds.getAttr(cache+".outStatus")=="cache"
    # Capture the displayed positions through the same public command used at first bind.
    # Copy only this array to preserve the original UUID, weights, target and animation.
    cmds.select([output()+".vtx[{}]".format(i) for i in source["hem"]])
    temp = cmds.pyrCreateConstraint(kind="grab",cloth=rig["cloth"])
    array = om.MPointArray(cmds.getAttr(temp+".bindPositions"))
    assert len(array)==count and cmds.getAttr(temp+".bindFrame")==20
    mismatch = max(math.sqrt(sum((array[i][j]*10.-expected[i][j]*1000.)**2 for j in range(3)))
                   for i in range(count))
    assert mismatch<.001
    copy = om.MFnPointArrayData().create(array)
    cmds.delete(temp)
    plug(left).setMObject(copy)
    cmds.select(clear=True)
    cmds.pyrAttachCache(fallback,cloth=rig["cloth"])
    assert cmds.getAttr(cache+".manifestPath")==fallback
    assert cmds.getAttr(left+".weights")==weights
    assert cmds.ls(left,uuid=True)==[source["grip"]]
    delta = [(array[i]-old[i]).length()*10. for i in range(count)]
    assert stamp(path)==token and stamp(result)==item["resultSha256"]
    return dict(job=item["job"],source=stem,receipt=token,row=row,manifest=item["resultSha256"],
                frame=20,maxReadErrorMm=mismatch,shiftMm=max(delta),
                grabMm={str(i):delta[i] for i,w in enumerate(weights) if w>0})
