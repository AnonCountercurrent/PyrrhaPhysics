"""Mount an existing hem take and wrap a second, reverse-indexed skinned mesh."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import time
from uuid import uuid4

from maya import cmds, standalone

from fixture import only, output
from hem_rig import JERSEY, shade, shell, skin
from hem_metrics import xyz, separation_mm
from wrap import wrapped, original, properties, points
from tasks import wait_for


def target(meta):
    cmds.currentTime(0)
    model, vertices, refinement, _ = shell("Display",JERSEY,meta["count"],meta["spacing_cm"],
                                            jersey=True,reverse_base=True)
    shade(model,"Display_Surface",(0.06,0.26,0.48))
    cluster = skin(model,vertices,["Pelvis","Spine"],refinement)
    return model,cluster,cmds.listRelatives(model,shapes=True,noIntermediate=True)[0]


def write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")


def verify(project,meta,props,summary):
    from pyrrha_physics import tasks
    node = only("pyrWrap")
    result = wrapped(node)
    raw = original(node)
    assert properties(result)==props==properties(raw)
    assert summary["skin"] in cmds.listHistory(raw)
    assert cmds.getAttr(node+".bindingHash")==summary["binding"]
    n = meta["vertices"]
    count = summary["target_count"]
    order = list(range(meta["start"],meta["end"]+1))
    random.Random(3601).shuffle(order)
    timings = []
    for version in ["lift","rest","lift"]:
        job = meta["versions"][version]["job"]
        relative = "cache/pyrrha/"+job+"/result.json"
        if cmds.getAttr(only("pyrCache")+".manifestPath")!=relative:
            cmds.pyrAttachCache(relative)
        folder = (project/relative).parent
        doc = json.loads((folder/"result.json").read_bytes())
        poses = (folder/"output/positions.bin").read_bytes()
        raw_poses = (folder/"input/samples.bin").read_bytes()
        peak = skin_peak = 0
        frames = order if version=="lift" and "lift" not in summary else [0,60,85,90,120]
        for t in frames:
            start = t*12*n
            assert hashlib.sha256(poses[start:start+12*n]).hexdigest()==doc["frameHashes"][t]
            tick = time.perf_counter()
            cmds.currentTime(t)
            current = points(result)
            timings.append(1000*(time.perf_counter()-tick))
            state = cmds.getAttr(node+".outStatus")
            assert state=="wrap" and len(current)==count,(t,state,len(current))
            reference = points(raw)
            for i,p in enumerate(current):
                index = t*n+(count-i-1)
                def world(q):
                    return q.x*0.01,q.y*0.01,q.z*0.01
                peak = max(peak,separation_mm(world(p),xyz(poses,index)))
                skin_peak = max(skin_peak,separation_mm(world(reference[i]),xyz(raw_poses,index)))
        print(version,len(frames),"frames, peak mm",peak,skin_peak,flush=True)
        assert peak < 0.001 and skin_peak < 0.001
        if version not in summary:
            summary[version] = dict(frames=len(frames),job=job,error_mm=peak,skin_mm=skin_peak)
        assert properties(result)==props==properties(raw)
    cmds.select(only("pyrCloth"))
    ctl = tasks.instance()
    ctl.start(compare=True,physics=True)
    wait_for(ctl,180000)
    assert ctl.phase=="checked" and ctl.fingerprint==meta["versions"]["lift"]["reopened_hash"],ctl.message
    summary["unchanged_input_hash"] = ctl.fingerprint
    summary["median_seek_ms"] = statistics.median(timings)
    summary["p95_seek_ms"] = sorted(timings)[int(len(timings)*0.95)]

def run(project,demo):
    meta = json.loads((project/"data"/demo/"demo.json").read_bytes())
    assert meta["verified"] and meta["segments"]>1
    cmds.workspace(project.as_posix(),openWorkspace=True)
    identifier = "Wrap_"+uuid4().hex[:12]
    data = project/"data"/identifier
    scenes = project/"scenes"/identifier
    for directory in (scenes,data):
        directory.mkdir()
    print("Report",data,flush=True)
    path = scenes/"Display.mb"
    cmds.file((project/meta["versions"]["lift"]["scene"]).as_posix(),open=True,force=True)
    source = output()
    source_props = properties(source)
    model,cluster,mesh = target(meta)
    props = properties(mesh)
    count = cmds.polyEvaluate(mesh,vertex=True)
    cmds.currentTime(60)
    cmds.select(model)
    assert not cmds.pyrBindWrap(cloth=only("pyrCloth"),checkOnly=True)
    started = time.perf_counter()
    node = cmds.pyrBindWrap(cloth=only("pyrCloth"))
    bound = time.perf_counter()-started
    assert properties(source)==source_props and cmds.currentTime(query=True)==60
    assert cmds.getAttr(node+".bindFrame")==0
    cmds.setAttr(source+".visibility",False)
    cmds.select(model)
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    summary = dict(id=identifier,demo=demo,scene=path.relative_to(project).as_posix(),
                   binding=cmds.getAttr(node+".bindingHash"),bind_seconds=bound,skin=cluster,
                   target_count=count,driver_count=meta["vertices"],verified=False)
    write(data/"wrap.json",summary)
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True)
    verify(project,meta,props,summary)
    summary["verified"] = True
    write(data/"wrap.json",summary)
    print("PASS",data,flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo")
    parser.add_argument("--project",default=os.environ.get("PYRRHA_TEST_PROJECT"))
    args = parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(Path(args.project).resolve(),args.demo)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
