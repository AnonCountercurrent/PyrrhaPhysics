"""Install one independently checked static fit after the skin on a fresh copy.

This is a pose experiment. Adjacent frames stay on the source skin. The keyed
weight has no claim to transition quality or validity between the samples.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from fixture import only
from sleeve_sample import capture
from wrap import shape


def read(path):
    return json.loads(path.read_bytes())


def points(obj):
    child, = cmds.listRelatives(obj,shapes=True,noIntermediate=True,fullPath=True)
    return shape(child).getPoints(om.MSpace.kWorld)


def close(a,b):
    assert len(a)==len(b)
    mm = max((p-q).length()*10 for p,q in zip(a,b))
    if mm>=.001:
        raise ValueError("Receiver mismatch {} mm".format(mm))
    return mm


def fit_receiver(obj,corrected,end):
    before = points(obj)
    assert len(before)==len(corrected)
    duplicate, = cmds.duplicate(obj,returnRootsOnly=True,name="FittedAt{}".format(end))
    child, = cmds.listRelatives(duplicate,shapes=True,noIntermediate=True,fullPath=True)
    shape(child).setPoints(corrected,om.MSpace.kWorld)
    close(points(duplicate),corrected)
    # Insert at the input of the visible shape, downstream of the skin.
    # The -after option creates a second visible shape with a new UUID.
    visible, = cmds.listRelatives(obj, shapes=True, noIntermediate=True, fullPath=True)
    identity, = cmds.ls(visible, uuid=True)
    node, = cmds.blendShape(duplicate,obj,before=True,origin="local",name="Knit_Corrective")
    actual, = cmds.listRelatives(obj, shapes=True, noIntermediate=True, fullPath=True)
    assert cmds.ls(actual, uuid=True) == [identity]
    cmds.delete(duplicate)
    close(points(obj),before)
    for t,w in ((end-1,0.),(end,1.),(end+1,0.)):
        cmds.setKeyframe(node+".weight[0]",time=t,value=w,inTangentType="flat",outTangentType="step")
    cmds.currentTime(end-1,update=True)
    cmds.currentTime(end,update=True)
    close(points(obj),corrected)
    return node


def run(project,proof):
    from pyrrha_physics import scene
    check = read(proof)
    item = check["source"]
    demo = item["take"]
    name = item["pose"]
    case = proof.parent
    assert case.parent==project/"data"/demo/name and check["snapshot"] is None
    assert check["contact"]["mm"]>=1. and check["self"]["mm"]>=1.
    assert check["skin"]["opposite"]==0
    raw = (case/(check["label"]+".f32")).read_bytes()
    assert sha256(raw).hexdigest()==check["points"]
    corrected = om.MPointArray([om.MPoint(x*100,y*100,z*100) for x,y,z in struct.iter_unpack("<fff",raw)])
    meta = read(project/"data"/demo/"solve.json")
    source = meta["versions"][name]
    assert source["verified"] and source["job"]==item["cache"]
    end = meta["end"]
    assert item["frames"]==[end]
    original = project/source["scene"]
    prior = sha256(original.read_bytes()).hexdigest()
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file(original.as_posix(),open=True,force=True,prompt=False)
    obj = meta["target"]
    assert meta["input"]!=obj
    start = scene.validate()
    assert start["clothId"]==meta["clothId"] and start["topologyHash"]==meta["topologyHash"]
    original_points = {}
    for t in (0,meta["settings"]["start"],meta["settings"]["arrival"],end-1,end):
        cmds.currentTime(t)
        original_points[t] = points(obj)
    stem = "SleeveFit_"+uuid4().hex[:12]
    for directory in ("scenes","data"):
        (project/directory/stem).mkdir()
    folder = project/"data"/stem
    (folder/name).mkdir()
    node = fit_receiver(obj,corrected,end)
    cmds.setAttr(meta["input"]+".visibility",False)
    cmds.setAttr(obj+".visibility",True)
    path = project/"scenes"/stem/(name+".mb")
    cmds.select(clear=True)
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True,prompt=False)
    assert cmds.nodeType(node)=="blendShape"
    saved, = cmds.listRelatives(obj, shapes=True, noIntermediate=True, fullPath=True)
    if "receiverId" in check:
        assert cmds.ls(saved, uuid=True) == [check["receiverId"]]
    errors = {}
    for t,x in original_points.items():
        cmds.currentTime(t)
        if t!=end:
            assert cmds.getAttr(node+".weight[0]")==0
            errors[t] = close(points(obj),x)
        else:
            assert cmds.getAttr(node+".weight[0]")==1
            errors[t] = close(points(obj),corrected)
            cmds.setAttr(node+".envelope",0)
            close(points(obj),x)
            cmds.setAttr(node+".envelope",1)
            close(points(obj),corrected)
        assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
    assert cmds.getAttr(only("pyrCache")+".boundOutputHash")==source["outputHash"]
    assert sha256(original.read_bytes()).hexdigest()==prior
    result = {k:meta[k] for k in ("cloth","clothId","target","input","source","result","vertices",
                                   "triangles","fps","settings","start","end","topologyHash")}
    result.update(id=stem,base=demo,staticOnly=True,proof=proof.relative_to(project).as_posix(),
                  versions={name:dict(scene=path.relative_to(project).as_posix(),job=source["job"],
                      phase="complete",verified=True,outputHash=source["outputHash"],
                      reopenedHash=source["reopenedHash"],corrective=node,checkedMm=errors)})
    with (folder/"solve.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print("Reopened",stem,name,max(errors.values()),"mm",flush=True)
    capture(project,stem,name,[end],1024)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checks",nargs="+",type=Path)
    cfg = parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        for proof in cfg.checks:
            run(project,(project/proof).resolve())
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
