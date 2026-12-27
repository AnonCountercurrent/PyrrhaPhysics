"""Capture, solve, attach and re-open a Meridian scene in an isolated Maya project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
from uuid import uuid4

from maya import cmds,standalone
from maya.api import OpenMaya as om

from contact_records import records
from fixture import only,output
from meridian_model import mesh
from meridian_scene import save_scene
from performance import Timings
from tasks import wait_for


def opened(path):
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True)
    cmds.currentTime(0)


def playback(job,frames):
    data = json.loads((job/"result.json").read_bytes())
    cache = only("pyrCache")
    count = data["vertexCount"]
    delta = 0.
    with (job/data["positions"]["path"]).open("rb") as stream:
        for frame in sorted(set(frames),reverse=True):
            cmds.currentTime(frame)
            fn = mesh("Jersey")
            points = fn.getPoints(om.MSpace.kWorld)
            assert len(points)==count and cmds.getAttr(cache+".outStatus")=="cache"
            assert fn.numNormals==count
            stream.seek(frame*count*12)
            values = stream.read(count*12)
            for p,(x,y,z) in zip(points,struct.iter_unpack("<fff",values)):
                delta = max(delta,abs(p.x*.01-x),abs(p.y*.01-y),abs(p.z*.01-z))
    if delta>1e-6:
        raise RuntimeError("Maya playback disagrees with the published positions")
    return delta*1000


def check(job,controller,frames):
    doc = json.loads((job/"result.json").read_bytes())
    controller.start(compare=True,physics=True)
    wait_for(controller,1800000)
    if controller.phase!="checked" or controller.fingerprint!=doc["inputHash"]:
        raise RuntimeError("Reopened capture mismatch: "+controller.message)
    result = dict(hash=controller.fingerprint,contactBytes=records(job))
    result["maximumComponentErrorMm"] = playback(job,frames)
    return result


def lift_hem(action):
    """Use a keyed grab already in the file, or build the hold/release comparison."""
    cmds.currentTime(0)
    points = mesh("Jersey").getPoints(om.MSpace.kWorld)
    if action in ("authored","passive"):
        channel = only("pyrConstraint")
        if cmds.getAttr(channel+".constraintType")!=2 or cmds.getAttr(channel+".strength")!=0:
            raise ValueError("Expect one grab with no force at frame zero")
        # Preserve the author's keys and all collision and target motion.
        # Only the effective strengths in the captured stream change.
        if action=="passive":
            cmds.setAttr(channel+".muteStrength",True)
        weights = cmds.getAttr(channel+".weights")
        if not weights or len(weights)!=len(points) or sum(weights)<=0:
            raise ValueError("Invalid grip weights")
        ids = [i for i,value in enumerate(weights) if value>0]
        mass = sum(weights)
        center = [sum(points[i][d]*weights[i] for i in ids)/mass for d in range(3)]
        return dict(action=action,vertices=ids,centerCm=center)
    ids = [i for i,p in enumerate(points) if abs(p.x)<2.5 and p.y<107.2 and p.z>7.]
    if len(ids)<3:
        raise ValueError("No free front hem")
    cmds.select([output()+".vtx[{}]".format(i) for i in ids],replace=True)
    constraint = cmds.rename(cmds.pyrCreateConstraint(kind="grab"),"Hem_Grab")
    target = cmds.spaceLocator(name="Hem_Goal")[0]
    center = [sum(points[i][d] for i in ids)/len(ids) for d in range(3)]
    cmds.setAttr(target+".translate",*center)
    cmds.pyrPickTarget(constraint=constraint,target=target)
    cmds.setAttr(target+".visibility",False)
    for axis,distance in (("Y",5.),("Z",1.25)):
        origin = center[1 if axis=="Y" else 2]
        for frame,amount in ((0,0),(12,0),(36,distance),(48,distance)):
            cmds.setKeyframe(target+".translate"+axis,time=frame,value=origin+amount,
                             inTangentType="flat",outTangentType="flat")
    plug = constraint+".strength"
    for frame,value in ((0,0),(8,0),(12,1),(46,1),(47,0 if action=="release" else 1)):
        cmds.setKeyframe(plug,time=frame,value=value)
    cmds.keyTangent(plug,edit=True,inTangentType="linear",outTangentType="linear")
    cmds.currentTime(0)
    return dict(action=action,vertices=ids,centerCm=center)


def solve(project,args):
    from pyrrha_physics import tasks,scene
    controller = tasks.instance()
    cmds.workspace(project.as_posix(),openWorkspace=True)
    src = project/"scenes"/args.source
    dst = project/"scenes"/args.output
    if dst.exists():
        raise FileExistsError(str(dst))
    opened(src)
    cloth = only("pyrCloth")
    cmds.setAttr(cloth+".initialization",args.mode)
    if args.no_belt:
        if cmds.objExists("Belt_Contact"):
            cmds.setAttr("Belt_Contact.enabled",False)
        if cmds.objExists("Waist"):
            cmds.setAttr("Waist.visibility",False)
    if args.strength is not None:
        cmds.setAttr("Body_Contact.driveStrength",args.strength)
    if args.substeps:
        cmds.setAttr(only("pyrSolver")+".substeps",args.substeps)
    if args.end:
        cmds.setAttr(only("pyrSolver")+".endFrame",args.end)
        cmds.playbackOptions(maxTime=args.end,animationEndTime=args.end)
    if args.collar:
        pts = mesh("Jersey").getPoints(om.MSpace.kWorld)
        cmds.select([output()+".vtx[{}]".format(i) for i,p in enumerate(pts) if p.y>161.82])
        cmds.pyrSetFixedVertices(cloth=cloth)
    grip = lift_hem(args.hem) if args.hem else None
    cmds.select("Jersey")
    info = scene.validate(physics=True)
    directory = project/"data"/"Meridian"/(dst.stem+"-"+uuid4().hex[:12])
    directory.mkdir(parents=True)
    print("Summary",directory,flush=True)
    info.update(source=args.source,scene=args.output,mode=args.mode,grip=grip)
    def record():
        path = directory/"solve.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(info,indent=2),encoding="utf-8")
        temporary.replace(path)
    with Timings(controller,directory,info):
        controller.start(physics=True)
        job = controller.directory
        info["job"] = job.name
        print("Job",job,flush=True)
        record()
        wait_for(controller,12*3600000)
    info.update(phase=controller.phase,message=controller.message)
    record()
    if controller.phase!="complete":
        raise RuntimeError(controller.message)
    doc = scene.read_json(job/"result.json")
    assert doc["topologyHash"]==info["topologyHash"] and doc["physics"]["selfContact"]
    assert doc["physics"]["gravityY"]==-9.81 and doc["physics"]["initialVelocity"]=="zero"
    if args.collar:
        assert doc["physics"]["fixedWorldVertices"]
    else:
        assert not doc["physics"]["fixedWorldVertices"]
    if args.hem:
        assert [d["kind"] for d in doc["physics"]["drives"]]==["grab"]
    else:
        assert not doc["physics"].get("drives")
    count = doc["vertexCount"]*12
    with (job/doc["positions"]["path"]).open("rb") as stream,(job/"input/samples.bin").open("rb") as source:
        first = stream.read(count)
        if len(first)!=count or first!=source.read(count):
            raise RuntimeError("F0 is not byte-identical to the captured garment")
    info["restHash"] = hashlib.sha256(first).hexdigest()
    info["inputHash"] = doc["inputHash"]
    info["outputHash"] = doc["outputHash"]
    cmds.pyrAttachCache((job/"result.json").relative_to(project).as_posix(),cloth=cloth)
    save_scene(dst)
    record()
    print("Attached",dst,flush=True)
    opened(dst)
    end = info["end"]
    info["verification"] = check(job,controller,[0,1,end//2,end])
    record()
    print("PASS",job.name,info["verification"],flush=True)


if __name__=="__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("output")
    ap.add_argument("--mode",type=int,choices=[0,1,2],default=2)
    ap.add_argument("--no-belt",action="store_true")
    ap.add_argument("--collar",action="store_true")
    ap.add_argument("--hem",choices=["hold","release","authored","passive"])
    ap.add_argument("--strength",type=float)
    ap.add_argument("--substeps",type=int)
    ap.add_argument("--end",type=int)
    args = ap.parse_args()
    if args.hem and (args.collar or args.mode!=2):
        ap.error("The lift tests use sag-free mode and no collar pins")
    if args.hem in ("hold","release") and not args.no_belt:
        ap.error("Use --no-belt to free the tucked hem for the hold/release pair")
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        solve(project,args)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
