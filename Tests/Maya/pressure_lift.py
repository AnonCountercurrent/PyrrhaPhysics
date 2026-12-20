"""Same-mesh pressure x hem-lift pairs, including a fresh binding and an attached fallback."""
import argparse
import json
import math
import os
import re
from pathlib import Path
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from contact_records import records
from fixture import only
from hem_rig import bind, dag
from performance import Timings
from pressure_rig import CLEAR_MM, HALF_LENGTH, NORMAL, PHASES, POINT, RADIUS, fixture, motion
from pressure_solve import save, stamp
from sleeve_solve import open_scene, verify
from tasks import wait_for

OFFSET_CM = -8.


def setup(opt):
    rig = fixture(opt.segments, opt.substeps, opt.strength)
    cmds.setAttr("Forearm.translateX", OFFSET_CM)
    cmds.setAttr("Left_Wrist.visibility", True)
    cmds.select("Palm")
    rig["colliders"]["Palm"] = cmds.rename(cmds.pyrCreateCollider(), "Palm_Contact")
    cmds.setAttr("Palm_Contact.driveStrength", opt.palm_strength)
    cmds.select(clear=True)
    return rig


def horizontal_gap(sub):
    # The arm translates only in the YZ plane. A strict X separation proves
    # non-intersection for all design gaps at the sampled times.
    palm, arm = (om.MFnMesh(dag(node)) for node in ("Palm", "Forearm"))
    right = max(v.x for v in arm.getPoints(om.MSpace.kWorld))
    samples = []
    for step in range(120*sub+1):
        cmds.currentTime(step/sub)
        left = min(v.x for v in palm.getPoints(om.MSpace.kWorld))
        samples.append((10*(left-right),step))
    cmds.currentTime(0)
    gap, step = min(samples)
    assert gap > 10
    return dict(mm=gap, frame=step/sub, axis="X", samples=len(samples))


def restore(project, opt, solver):
    stem, digest = opt.bound
    assert re.fullmatch("PressureLift_[a-f0-9]{12}", stem) and re.fullmatch("[a-f0-9]{64}", digest)
    path = project/"data"/stem/"lift.json"
    assert stamp(path)==digest
    source = json.loads(path.read_bytes())
    assert source["id"] == stem and source["workerSha256"] == stamp(solver)
    for key in ("segments", "palm_strength"):
        assert source["settings"][key] == getattr(opt,key)
    if not getattr(opt, "retime", False):
        assert source["settings"]["substeps"] == opt.substeps
        assert source["settings"]["phases"] == list(opt.phases)
    base = project/"scenes"/stem/"Bound.mb"
    assert stamp(base) == source["boundSha256"]
    open_scene(base)
    rig = dict(hem=source["hem"], opposite=source["opposite"], cloth=only("pyrCloth"),
               colliders={name:cmds.ls(uid, long=True)[0] for uid,name in source["colliders"].items()})
    assert cmds.ls(rig["cloth"],uuid=True) == [source["clothId"]]
    assert cmds.ls("Left_Grab",uuid=True) == [source["grip"]]
    assert cmds.ls("Right_Grab",uuid=True) == [source["other"]]
    old = cmds.getAttr(only("pyrCache")+".manifestPath")
    assert old == "cache/pyrrha/{}/result.json".format(source["binding"]["job"])
    assert stamp(project/old) == source["binding"]["resultSha256"]
    assert cmds.getAttr(only("pyrCache")+".outStatus") == "cache"
    strength = rig["colliders"]["Forearm"]+".driveStrength"
    assert cmds.getAttr(strength) == source["settings"]["strength"]
    cmds.setAttr(strength,opt.strength)
    assert cmds.getAttr(strength) == opt.strength
    samples = only("pyrSolver")+".substeps"
    assert cmds.getAttr(samples) == source["settings"]["substeps"]
    if getattr(opt, "retime", False):
        cmds.setAttr(samples, opt.substeps)
        assert cmds.getAttr(samples) == opt.substeps
    return rig, source


def run(opt):
    from pyrrha_physics import scene, tasks, runtime
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    assert (project/"workspace.mel").is_file()
    cmds.workspace(project.as_posix(),openWorkspace=True)
    stem = "PressureLift_"+uuid4().hex[:12]
    folder = project/"data"/stem
    scenes = project/"scenes"/stem
    for path in (folder,scenes):
        path.mkdir()
    print("PressureLift",stem,flush=True)
    solver = runtime.location() / "PyrrhaCudaWorker.exe"
    rig, source = restore(project, opt, solver) if opt.bound else (setup(opt), None)
    x = horizontal_gap(opt.substeps)
    known = scene.validate(physics=True)
    assert (known["start"],known["end"],known["fps"]) == (0,120,30)
    bodies = {cmds.ls(node, uuid=True)[0]:name for name,node in rig["colliders"].items()}
    report = dict(version=1, id=stem, settings=vars(opt), colliders=bodies, vertices=known["vertices"],
                  topologyHash=known["topologyHash"], clothId=known["clothId"], versions=[], originCm=POINT,
                  axis=NORMAL, radiusCm=RADIUS, halfLengthCm=HALF_LENGTH, openMm=CLEAR_MM, armXCm=OFFSET_CM,
                  palmClearance=x, hem=rig["hem"], opposite=rig["opposite"], workerSha256=stamp(solver))
    path = folder/"lift.json"
    ctl = tasks.instance()

    def checkpoint():
        temp = folder/"saving.tmp"
        with temp.open("xb") as sink:
            sink.write((json.dumps(report, allow_nan=False, indent=2)+"\n").encode("utf8"))
        temp.replace(path)

    def solve(item):
        name = item["name"]
        directory = folder/name
        directory.mkdir()
        current = scene.validate(physics=True)
        assert current["clothId"] == report["clothId"] and current["topologyHash"] == report["topologyHash"]
        cache = only("pyrCache")
        item["prior"] = cmds.getAttr(cache+".manifestPath") or ""
        cmds.currentTime(opt.phases[1])
        cmds.select(clear=True)
        original = scenes/(name+"_Input.mb")
        item.update(input=original.name, inputSha256=save(original))
        with Timings(ctl,directory,item):
            ctl.start(physics=True)
            job = ctl.directory
            item["job"] = job.name
            print("Started",name,item["gapMm"],job.name,flush=True)
            checkpoint()
            wait_for(ctl,3600000)
        item.update(phase=ctl.phase, message=ctl.message)
        checkpoint()
        assert (cmds.getAttr(cache+".manifestPath") or "") == item["prior"]
        assert ctl.phase in ("complete","failed") and (job/"job.json").is_file(),item
        item["captureSha256"] = stamp(job/"job.json")
        manifest = job/"result.json"
        if ctl.phase == "complete":
            item.update(surfaceBytes=records(job),resultSha256=stamp(manifest))
            cmds.pyrAttachCache(manifest.relative_to(project).as_posix(),cloth=rig["cloth"])
            cmds.currentTime(opt.phases[1])
            assert cmds.getAttr(cache+".outStatus") == "cache"
            finished = scenes/(name+".mb")
            item.update(scene=finished.name,sceneSha256=save(finished))
            verify(finished,ctl,job,item,range(121),True)
            assert stamp(finished) == item["sceneSha256"]
        else:
            assert not manifest.exists() and item["prior"]
            open_scene(original)
            assert cmds.getAttr(only("pyrCache")+".manifestPath") == item["prior"]
            assert cmds.getAttr(only("pyrCache")+".outStatus") == "cache"
            print(item["message"],flush=True)
        assert stamp(original)==item["inputSha256"]
        item["evidence"] = {p.name:stamp(p) for p in job.iterdir() if p.is_file() and
                            (p.suffix in (".json",".csv",".log") or p.name=="contact-failure.bin")}
        print("Checked", name, item["phase"], round(item["capture_and_solve_seconds"],3), flush=True)
        checkpoint()

    # Bind on a separate natural fall. Both control arms of the experiment
    # retain precisely the same two constraint nodes, weights and targets.
    if source:
        report["binding"] = source["binding"]
        report["sourceBoundSha256"] = source["boundSha256"]
        left, right = "Left_Grab", "Right_Grab"
        report.update(grip=source["grip"], other=source["other"])
        if getattr(opt, "rebind", None):
            from lift_rebind import replace_positions
            report["rebound"] = replace_positions(project, opt, source, rig)
    else:
        report["binding"] = dict(name="Bind",gapMm=CLEAR_MM,grab=False,
                                 targetMm=motion(CLEAR_MM,opt.phases))
        solve(report["binding"])
        assert report["binding"]["phase"] == "complete"
        left, right = bind(rig)
        report.update(grip=cmds.ls(left,uuid=True)[0], other=cmds.ls(right,uuid=True)[0])
        assert cmds.getAttr(right+".strength") == 0
    cmds.select(clear=True)
    base = scenes/"Bound.mb"
    report["boundSha256"] = save(base)
    checkpoint()

    for i,gap in enumerate(opt.gaps):
        for grab in (False,True):
            assert stamp(base) == report["boundSha256"]
            open_scene(base)
            assert scene.target_for(left).endswith("|Left_Grip")
            if not grab:
                cmds.keyframe(left+".strength", edit=True, absolute=True, valueChange=0.)
            assert cmds.getAttr(left+".strength",time=60)==int(grab)
            assert cmds.getAttr(left+".strength",time=85)==0
            name = ("Lift" if grab else "Free") + "%02d"%i
            item = dict(name=name,grab=grab,gapMm=gap,targetMm=motion(gap,opt.phases))
            report["versions"].append(item)
            solve(item)
    if source:
        assert stamp(project/"data"/source["id"]/"lift.json") == opt.bound[1]
        assert stamp(project/"scenes"/source["id"]/"Bound.mb") == source["boundSha256"]
    assert stamp(solver)==report["workerSha256"]
    print("Finished",stem,stamp(path),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bound",nargs=2,metavar=("STEM","SHA256"),help="Reuse one verified lift binding")
    parser.add_argument("--retime",action="store_true",default=argparse.SUPPRESS,
                        help="Explicitly allow new forearm timing or temporal sampling on an existing binding")
    parser.add_argument("--rebind",nargs=3,metavar=("SOURCE","SHA256","CONTROL"),
                        default=argparse.SUPPRESS,help="Recapture grab positions at frame 20 of a verified control")
    parser.add_argument("--segments",type=int,default=1,choices=(1,2,3,4,6))
    parser.add_argument("--substeps",type=int,default=6)
    parser.add_argument("--strength",type=float,default=4000.)
    parser.add_argument("--palm-strength",type=float,default=1000.)
    parser.add_argument("--phases",type=int,nargs=4,default=PHASES)
    parser.add_argument("--gaps",type=float,nargs="+",default=[96.,24.,6.,2.5,2.05,1.5])
    opt = parser.parse_args()
    if getattr(opt, "rebind", None) and not opt.bound:
        parser.error("--rebind requires a verified source binding")
    if getattr(opt, "retime", False) and not opt.bound:
        parser.error("--retime requires a verified source binding")
    if (not all(.1<=n<=CLEAR_MM for n in opt.gaps) or not 1<=opt.substeps<=128 or
            not all(math.isfinite(k) and k>0 for k in (opt.strength,opt.palm_strength)) or
            not 20<opt.phases[0]<opt.phases[1]<opt.phases[2]<opt.phases[3]<=120):
        parser.error("Invalid paired test")
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(opt)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
