"""Build independent pose jobs from one verified long-sleeved rest scene.

Run with mayapy in a disposable project, using a staged local module.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import time
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from contact_records import records
from fixture import only, output
from hem_rig import dag
from performance import Timings
from sleeve_check import view_camera
from sleeve_rig import POSES, animate, character, keys, physics, read_pose
from tasks import wait_for


def rest(directory, options):
    from pyrrha_physics import scene
    rig = character(options.end,1,options.arm_span,options.cloth_span,
                    options.segments,options.minimum_mm,options.travel_mm)
    physics(rig,options.substeps,options.method=="mas",not options.free_wrists)
    cmds.setAttr(rig["collider"]+".driveStrength",options.body_strength)
    if options.follow != 1:
        cmds.setAttr(rig["cloth"]+".followStrength",options.follow)
    view_camera()
    info = scene.validate(physics=True)
    assert info["start"] == 0 and info["end"] == options.end
    path = directory/"Initial.mb"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    info.update(initial=path.name,anchors=rig["anchors"],hem=rig["hem"],
                target=rig["low"]["name"],input=rig["high"]["name"])
    return info


def open_scene(path):
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True)


def verify(path,ctl,job,summary,frames,all_points):
    open_scene(path)
    doc = json.loads((job/"result.json").read_bytes())
    ctl.start(compare=True,physics=True)
    wait_for(ctl,600000)
    assert ctl.phase=="checked" and ctl.fingerprint==doc["inputHash"],(ctl.phase,ctl.message)
    cache = only("pyrCache")
    mesh = dag(output())
    count = doc["vertexCount"]
    samples = sorted(set(frames),reverse=True)
    peak = 0.
    with (job/doc["positions"]["path"]).open("rb") as f:
        for frame in samples:
            cmds.currentTime(frame)
            values = om.MFnMesh(mesh).getPoints(om.MSpace.kWorld)
            assert len(values) == count and cmds.getAttr(cache+".outStatus")=="cache"
            f.seek(frame*count*12)
            data = f.read(count*12)
            stride = 1 if all_points or frame in (0,samples[0]) else max(1,count//1024)
            for i in range(0,count,stride):
                x,y,z = struct.unpack_from("<fff",data,12*i)
                p = values[i]
                peak = max(peak,abs(p.x*.01-x),abs(p.y*.01-y),abs(p.z*.01-z))
    assert peak < 1e-6
    summary.update(reopenedHash=ctl.fingerprint,playbackComponentMm=1000*peak,
                   checkedFrames=samples,allPoints=all_points)


def run(options):
    from pyrrha_physics import tasks,scene
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    assert (project/"workspace.mel").is_file()
    cmds.workspace(project.as_posix(),openWorkspace=True)
    stem = "SleeveSolve_"+uuid4().hex[:12]
    print("Demo",stem,flush=True)
    data = project/"data"/stem
    scenes = project/"scenes"/stem
    for directory in (data,scenes):
        directory.mkdir(parents=True)
    started = time.perf_counter()
    meta = rest(scenes,options)
    meta.update(id=stem,settings=vars(options),versions={},setupSeconds=time.perf_counter()-started)
    def checkpoint():
        path = data/"solve.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(meta,indent=2),encoding="utf-8")
        temp.replace(path)
    checkpoint()
    ctl = tasks.instance()
    for pose in options.poses:
        open_scene(scenes/meta["initial"])
        curve = keys(pose,options.start,options.arrival,options.end)
        animate(curve)
        cmds.currentTime(options.end)
        assert max(abs(a-b) for a,b in zip(read_pose(),POSES[pose])) < 1e-7
        cmds.currentTime(0)
        assert not cmds.getAttr(only("pyrCache")+".manifestPath")
        assert scene.validate(physics=True)["topologyHash"] == meta["topologyHash"]
        folder = data/pose
        folder.mkdir()
        path = scenes/(pose+".mb")
        info = dict(curve=curve,scene=path.relative_to(project).as_posix())
        meta["versions"][pose] = info
        with Timings(ctl,folder,info):
            ctl.start(physics=True)
            job = ctl.directory
            info["job"] = job.name
            print("Started",pose,job.name,flush=True)
            checkpoint()
            wait_for(ctl,7200000)
        info.update(phase=ctl.phase,message=ctl.message)
        checkpoint()
        if ctl.phase != "complete":
            raise RuntimeError(ctl.message)
        info["contactBytes"] = records(job)
        spec = scene.read_json(job/"result.json")
        assert spec["physics"]["selfContact"] and spec["topologyHash"] == meta["topologyHash"]
        assert spec["vertexCount"] == meta["vertices"]
        info["outputHash"] = spec["outputHash"]
        with (job/spec["positions"]["path"]).open("rb") as f:
            info["restHash"] = hashlib.sha256(f.read(spec["vertexCount"]*12)).hexdigest()
        assert len({item["restHash"] for item in meta["versions"].values()}) == 1
        cmds.pyrAttachCache((job/"result.json").relative_to(project).as_posix(),cloth=meta["cloth"])
        cmds.currentTime(options.end)
        cmds.select(clear=True)
        cmds.file(rename=path.as_posix())
        cmds.file(save=True,type="mayaBinary")
        checkpoint()
        print("Saved",pose,round(info["capture_and_solve_seconds"],2),"s",flush=True)
        frames = list(range(0,options.end+1,options.verify_stride))+[options.start,options.arrival,options.end]
        verify(path,ctl,job,info,frames,options.verify_stride==1)
        info["verified"] = True
        checkpoint()
        print("Verified",pose,info["playbackComponentMm"],"mm",flush=True)
    meta["verified"] = True
    checkpoint()
    print("PASS",stem,flush=True)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("poses",nargs="+",choices=list(POSES))
    p.add_argument("--segments",type=int,default=2)
    p.add_argument("--minimum-mm",type=float,default=0.)
    p.add_argument("--arm-span",type=float,default=11.5)
    p.add_argument("--cloth-span",type=float,default=15.)
    p.add_argument("--start",type=int,default=24)
    p.add_argument("--arrival",type=int,default=72)
    p.add_argument("--end",type=int,default=120)
    p.add_argument("--substeps",type=int,default=6)
    p.add_argument("--method",choices=("mas","diag"),default="mas")
    p.add_argument("--body-strength",type=float,default=4000.)
    p.add_argument("--follow",type=float,default=1.)
    p.add_argument("--free-wrists",action="store_true")
    p.add_argument("--travel-mm",type=float,default=0.)
    p.add_argument("--verify-stride",type=int,default=1)
    options = p.parse_args()
    if options.free_wrists and options.travel_mm:
        p.error("Do not slide a free cuff")
    if len(set(options.poses)) != len(options.poses) or options.verify_stride < 1:
        p.error("Choose distinct poses and a positive playback stride")
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(options)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
