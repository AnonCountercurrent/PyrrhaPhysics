"""Check native static fits in fresh copies of the independent sleeve samples."""
import json
import os
from hashlib import sha256
from pathlib import Path
import struct
import sys
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from fixture import expect_error, only
from sleeve_correct import close, points, read
from sleeve_sample import capture


def run(project,take,name,key,stamp):
    from pyrrha_physics import pose_fit
    meta = read(project/"data"/take/"solve.json")
    source = meta["versions"][name]
    path = project/source["scene"]
    original = sha256(path.read_bytes()).hexdigest()
    fit = project/"data"/"pyrrha"/"fits"/key
    assert sha256((fit/"fit.json").read_bytes()).hexdigest()==stamp
    doc = read(fit/"fit.json")
    assert source["verified"] and source["job"]==doc["source"]["jobId"]
    end = meta["end"]
    assert doc["request"]["frame"]==end
    obj = meta["target"]
    args = (meta["cloth"],obj,key,stamp)
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file(path.as_posix(),open=True,force=True,prompt=False)
    cmds.undoInfo(state=True)
    before = {}
    for t in [0,meta["settings"]["start"],meta["settings"]["arrival"],end-1,end]:
        cmds.currentTime(t)
        before[t] = points(obj)
    if not doc["accepted"]:
        expect_error(lambda:pose_fit.install(*args))
        assert not cmds.ls(type="blendShape")
        close(points(obj),before[end])
        print("Rejected",name,key,flush=True)
        return
    raw = (fit/"points.bin").read_bytes()
    assert sha256(raw).hexdigest()==doc["arrays"]["fittedSha256"]
    corrected = om.MPointArray([om.MPoint(x*100,y*100,z*100) for x,y,z in struct.iter_unpack("<fff",raw)])
    body = only("pyrCollider")
    cmds.setAttr(body+".enabled",False)
    expect_error(lambda:pose_fit.install(*args))
    cmds.setAttr(body+".enabled",True)
    cmds.select(obj+".vtx[9]",replace=True)
    selected = cmds.ls(selection=True,long=True,flatten=True)
    cmds.flushUndo()
    info = pose_fit.inspect(*args)
    assert not info["installed"] and cmds.undoInfo(q=True,undoQueueEmpty=True)
    report = pose_fit.install(*args)
    node = report["deformer"]
    assert cmds.ls(selection=True,long=True,flatten=True)==selected
    assert report["installed"] and report["maxPointErrorMm"]<.001
    assert not cmds.ls("pyrrhaReceiverTarget*")
    close(points(obj),corrected)
    cmds.undo()
    assert not cmds.objExists(node)
    close(points(obj),before[end])
    cmds.redo()
    pose_fit.installed(*args)
    close(points(obj),corrected)
    expect_error(lambda:pose_fit.install(*args))
    assert cmds.nodeType(node)=="blendShape"
    stem = "SleevePose_"+uuid4().hex[:12]
    folder = project/"data"/stem
    (folder/name).mkdir(parents=True)
    scene = project/"scenes"/stem/(name+".mb")
    scene.parent.mkdir()
    cmds.setAttr(meta["input"]+".visibility", False)
    cmds.setAttr(obj+".visibility", True)
    cmds.select(clear=True)
    cmds.file(rename=scene.as_posix())
    cmds.file(save=True,type="mayaBinary")
    cmds.file(new=True,force=True)
    cmds.file(scene.as_posix(),open=True,force=True,prompt=False)
    errors = {}
    for t,x in before.items():
        cmds.currentTime(t)
        assert cmds.getAttr(node+".weight[0]")==float(t==end)
        errors[t] = close(points(obj),corrected if t==end else x)
        assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
    cmds.setAttr(node+".envelope",0.)
    close(points(obj),before[end])
    cmds.setAttr(node+".envelope",1.)
    reopened = pose_fit.installed(*args)
    assert reopened["installed"] and reopened["receiver"]==info["receiver"]
    assert sha256(path.read_bytes()).hexdigest()==original
    result = {k:meta[k] for k in ("cloth","clothId","target","input","source","result","vertices",
                                  "triangles","fps","settings","start","end","topologyHash")}
    result.update(id=stem,base=take,staticOnly=True,receipt=stamp,fitId=key,inspection=info,
                  installation=report,reopened=reopened,versions={name:dict(
                    scene=scene.relative_to(project).as_posix(),job=source["job"],phase="complete",
                    verified=True,outputHash=source["outputHash"],reopenedHash=source["reopenedHash"],
                    corrective=node,checkedMm=errors)})
    with (folder/"solve.json").open("x",encoding="utf-8") as stream:
        json.dump(result,stream,allow_nan=False,indent=2)
    print("Installed",stem,name,max(errors.values()),reopened["selfLowerMm"],
          reopened["targetLowerMm"],flush=True)
    capture(project,stem,name,[end],1024)


if __name__=="__main__":
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        root = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        assert (len(sys.argv)-1)%4==0 and len(sys.argv)>1
        for i in range(1,len(sys.argv),4):
            run(root,*sys.argv[i:i+4])
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
