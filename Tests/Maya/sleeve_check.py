"""Capture independent Maya skin baselines and a static physics preflight."""
import argparse
from array import array
import hashlib
import json
import math
import os
from pathlib import Path
import struct
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from sleeve_rig import POSES, animate, character, keys, physics, read_pose, surface
from tasks import wait_for


def samples(stride):
    """Sample once per unique path and include all the held-out endpoints."""
    for name in POSES:
        times = [0] if name == "Neutral" else []
        if name in ("Flex120","Raise","Turn","Combined","Return90"):
            times.extend(range(24,72,stride))
        times.append(72)
        yield name,times


def current(obj):
    fn = surface(obj)
    return array("f",(p[k]*.01 for p in fn.getPoints(om.MSpace.kWorld) for k in range(3)))


def digest(obj):
    fn = surface(obj)
    sizes,ids = fn.getVertices()
    numbers,uv_ids = fn.getAssignedUVs()
    assert list(sizes) == [3]*fn.numPolygons == list(numbers)
    u,v = fn.getUVs()
    raw = array("I",ids).tobytes()+array("I",uv_ids).tobytes()+array("f",u).tobytes()+array("f",v).tobytes()
    return hashlib.sha256(raw).hexdigest()


def write_samples(rig, path, stride):
    layout = [rig["low"],rig["body"]]
    records = []
    plans = list(samples(stride))
    initial = {}
    samples_at_end = {}
    hashes = {part["name"]:digest(part["name"]) for part in layout}
    with path.open("xb") as f:
        f.write(struct.pack("<II",1,sum(len(items) for _,items in plans)))
        for part in layout:
            mesh = part["mesh"]
            f.write(struct.pack("<II",mesh.size,len(mesh.faces)))
            array("I",(i for face in mesh.faces for i in face)).tofile(f)
        for name,frames in plans:
            animate(keys(name))
            for part in layout:
                obj = part["name"]
                points = current(obj)
                if obj not in initial:
                    initial[obj] = points
                assert points == initial[obj]
            for t in frames:
                cmds.currentTime(t)
                pose = read_pose()
                records.append(dict(pose=name,frame=t,degrees=pose))
                for part in layout:
                    obj = part["name"]
                    points = current(obj)
                    assert all(math.isfinite(x) for x in points)
                    points.tofile(f)
                    if t == 72:
                        assert max(abs(x-y) for x,y in zip(pose,POSES[name])) < 1e-8
                        assert hashes[obj] == digest(obj)
                        samples_at_end[name,obj] = points
    for part in layout:
        obj = part["name"]
        assert samples_at_end["Flex90",obj] == samples_at_end["Return90",obj]
    return dict(samples=records,hashes=hashes)


def survey():
    return [(0,(0,0,0)),(24,(0,0,0)),(48,(45,0,0)),(78,(90,0,0)),
            (98,(120,0,0)),(118,(90,0,0)),(156,(0,0,0)),(192,(0,32,0)),(222,(0,0,0)),
            (256,(0,0,32)),(288,(0,0,0)),(336,(75,24,22)),(384,(0,0,0))]


def view_camera():
    cmds.setAttr("persp.translate", 72, 159, 337)
    cmds.setAttr("persp.rotate", -7.4, 12.05, 0)
    cmds.setAttr("persp.focalLength", 48)
    cmds.setAttr("front.translateY", 114)
    cmds.setAttr("front.orthographicWidth", 210)
    cmds.select(clear=True)


def save_rig(path):
    shots = survey()
    animate(shots)
    cmds.playbackOptions(maxTime=shots[-1][0],animationEndTime=shots[-1][0])
    view_camera()
    before = {}
    for t,_ in shots:
        cmds.currentTime(t)
        for obj in ("Knit","Body"):
            before[t,obj] = current(obj)
    cmds.currentTime(78)
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True)
    maximum = 0.
    for t,pose in reversed(shots):
        cmds.currentTime(t)
        assert max(abs(x-y) for x,y in zip(read_pose(),pose)) < 1e-7
        for obj in ("Knit","Body"):
            maximum = max(maximum,max(abs(x-y) for x,y in zip(before[t,obj],current(obj))))
    assert maximum < 1e-6
    return maximum


def preflight(project,scenes,n,args):
    from pyrrha_physics import tasks,scene
    rig = character(120,1,args.arm_span,args.cloth_span,n)
    physics(rig)
    sol = rig["solver"]
    cmds.setAttr(sol+".endFrame",1)
    info = scene.validate(physics=True)
    assert (info["start"],info["end"]) == (0,1)
    info.update(radiusMm=cmds.getAttr(rig["collider"]+".radiusMm"),
                followVertices=len(rig["anchors"]), thicknessMm=cmds.getAttr(rig["cloth"]+".thicknessMm"))
    ctl = tasks.instance()
    ctl.start(physics=True)
    print("Preflight",n,ctl.directory.name,info,flush=True)
    wait_for(ctl,360000)
    assert ctl.phase == "complete",ctl.message
    info["job"] = ctl.directory.name
    cmds.pyrAttachCache((ctl.directory/"result.json").relative_to(project).as_posix(),cloth=rig["cloth"])
    view_camera()
    scene_name = scenes/("Rest_{}.mb".format(n))
    cmds.file(rename=scene_name.as_posix())
    cmds.file(save=True,type="mayaBinary")
    info["scene"] = scene_name.relative_to(project).as_posix()
    return info

def run(args):
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    assert (project/"workspace.mel").is_file() and args.stride > 0
    cmds.workspace(project.as_posix(),openWorkspace=True)
    stem = "Sleeve_"+uuid4().hex[:12]
    data,scenes = project/"data"/stem,project/"scenes"/stem
    data.mkdir(parents=True)
    scenes.mkdir(parents=True)
    print("Demo",stem,flush=True)
    meta = dict(id=stem,config=vars(args),angles=POSES,survey=survey(),modes={},rest={})
    def checkpoint():
        (data/"rig.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    for mode,label in ((0,"Linear"),(1,"Dual")):
        rig = character(120,mode,args.arm_span,args.cloth_span)
        record = write_samples(rig,data/(label+".bin"),args.stride)
        record["reloadMaxM"] = save_rig(scenes/(label+".mb"))
        meta["modes"][label] = record
        checkpoint()
        print(label,len(record["samples"]),"samples, reopen",record["reloadMaxM"],flush=True)
    for n in args.segments:
        meta["rest"][n] = preflight(project,scenes,n,args)
        checkpoint()
    meta["verified"] = True
    checkpoint()
    print("PASS",stem,flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stride",type=int,default=3)
    p.add_argument("--arm-span",type=float,default=11.5)
    p.add_argument("--cloth-span",type=float,default=15.)
    p.add_argument("--segments",nargs="+",type=int,default=[])
    args = p.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(args)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
