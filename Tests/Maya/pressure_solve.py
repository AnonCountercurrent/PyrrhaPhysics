"""Run calibrated pressure clips in Maya, retaining unpublished failures and evidence."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

from maya import cmds, standalone

from contact_records import records
from fixture import only
from performance import Timings
from pressure_rig import CLEAR_MM, HALF_LENGTH, NORMAL, PHASES, POINT, RADIUS, fixture, motion
from sleeve_solve import open_scene, verify
from tasks import wait_for


def stamp(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path):
    assert not path.exists()
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    return stamp(path)


def run(options):
    from pyrrha_physics import scene, tasks
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    assert (project/"workspace.mel").is_file()
    cmds.workspace(project.as_posix(),openWorkspace=True)
    stem = "Pressure_"+uuid4().hex[:12]
    folder = project/"data"/stem
    scenes = project/"scenes"/stem
    for path in (folder,scenes):
        path.mkdir()
    print("Pressure",stem,flush=True)
    rig = fixture(options.segments,options.substeps,options.strength)
    base = scenes/"Neutral.mb"
    known = scene.validate(physics=True)
    assert (known["start"],known["end"])==(0,120)
    groups = {cmds.ls(v,uuid=True)[0]:k for k,v in rig["colliders"].items()}
    meta = dict(version=1,id=stem,settings=vars(options),initial=save(base),colliders=groups,
                vertices=known["vertices"],topologyHash=known["topologyHash"],versions=[],
                originCm=POINT,axis=NORMAL,radiusCm=RADIUS,halfLengthCm=HALF_LENGTH,openMm=CLEAR_MM)
    path = folder/"pressure.json"

    def checkpoint():
        temp = folder/"writing.tmp"
        with temp.open("xb") as sink:
            sink.write((json.dumps(meta,allow_nan=False,indent=2)+"\n").encode("utf8"))
        temp.replace(path)

    checkpoint()
    controller = tasks.instance()
    for i,gap in enumerate(options.gaps):
        assert stamp(base)==meta["initial"]
        open_scene(base)
        name = "Press%02d"%i
        target = motion(gap,options.phases)
        assert scene.validate(physics=True)["topologyHash"]==meta["topologyHash"]
        cache = only("pyrCache")
        assert not cmds.getAttr(cache+".manifestPath")
        cmds.currentTime(options.phases[1])
        cmds.select(clear=True)
        initial = scenes/(name+"_Input.mb")
        info = dict(name=name,gapMm=gap,targetMm=target,input=initial.name,inputSha256=save(initial))
        meta["versions"].append(info)
        report = folder/name
        report.mkdir()
        with Timings(controller,report,info):
            controller.start(physics=True)
            job = controller.directory
            info["job"] = job.name
            print("Started",name,gap,job.name,flush=True)
            checkpoint()
            wait_for(controller,3600000)
        info.update(phase=controller.phase,message=controller.message)
        checkpoint()
        assert not cmds.getAttr(cache+".manifestPath")
        manifest = job/"result.json"
        assert (job/"job.json").is_file() and controller.phase in ("complete","failed"), info
        info["captureSha256"] = stamp(job/"job.json")
        if controller.phase=="complete":
            info["surfaceBytes"] = records(job)
            info["resultSha256"] = stamp(manifest)
            cmds.pyrAttachCache(manifest.relative_to(project).as_posix(),cloth=rig["cloth"])
            cmds.currentTime(options.phases[1])
            assert cmds.getAttr(cache+".outStatus")=="cache"
            path_out = scenes/(name+".mb")
            info.update(scene=path_out.name,sceneSha256=save(path_out))
            verify(path_out,controller,job,info,range(121),True)
            assert info["sceneSha256"]==stamp(path_out)
        else:
            assert not manifest.exists(), "Unexpected published result after failure"
            open_scene(initial)
            assert not cmds.getAttr(only("pyrCache")+".manifestPath")
            print(info["message"],flush=True)
        assert stamp(initial)==info["inputSha256"]
        info["evidence"] = {p.name:stamp(p) for p in job.iterdir() if p.is_file() and
                            (p.suffix in (".json",".csv",".log") or p.name=="contact-failure.bin")}
        print("Checked",gap,info["phase"],round(info["capture_and_solve_seconds"],3),flush=True)
        checkpoint()
    print("Finished",stem,stamp(path),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--segments",type=int,default=1,choices=(1,2,3,4,6))
    parser.add_argument("--substeps",type=int,default=6)
    parser.add_argument("--strength",type=float,default=4000.)
    parser.add_argument("--phases",type=int,nargs=4,default=PHASES)
    parser.add_argument("--gaps",type=float,nargs="+",default=[96.,6.,2.5,2.05,1.5])
    opt = parser.parse_args()
    if not all(0.1<=x<=CLEAR_MM for x in opt.gaps) or not 0<opt.phases[0]<opt.phases[1]<opt.phases[2]<opt.phases[3]<=120:
        parser.error("Invalid test trajectory")
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(opt)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
