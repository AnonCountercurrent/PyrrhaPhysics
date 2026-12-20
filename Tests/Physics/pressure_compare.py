"""Compare pressure tests at common physical times, retaining early exits."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from pressure_study import diagnostic, expected, import_bytes, load, overview, save, stamp, trajectory
from pressure_geometry import cast


def fixed(doc,meta,job):
    p = doc["physics"]
    sample = import_bytes(job,doc["samples"])
    assert np.all(sample==sample[0])
    sub = p["substeps"]
    hashes = {k:stamp(job/"input"/(k+".bin")) for k in
              ("triangles","samples","driveVertices","driveWeights")}
    for k in ("targets","strengths"):
        values = import_bytes(job,doc["driveStreams"][k])
        assert len(values)==120*sub+1 and np.all(values==values[0])
        hashes[k] = sha256(values[0].tobytes()).hexdigest()
    assert (p["gravityY"],p["selfContact"],p["material"]["thickness"])==(-9.81,True,.001)
    assert p["solver"]==dict(femPreconditioner="mas",integrator="bdf1",
                             linearRelativeTolerance=1.e-7,velocityTolerance=.005)
    assert doc["vertexCount"]==meta["vertices"] and doc["topologyHash"]==meta["topologyHash"]
    return dict(hashes=hashes,physics={k:v for k,v in p.items() if k not in ("substeps","colliders")},
                faces={meta["colliders"][c["id"]]:c["topologyHash"] for c in p["colliders"]},
                topology=doc["topologyHash"])


def check_clip(project,meta,info,streams,baselines):
    cfg = meta["settings"]
    key = (cfg["segments"],tuple(cfg["phases"]),info["gapMm"])
    sub = cfg["substeps"]
    scenes = project/"scenes"/meta["id"]
    assert re.fullmatch("[0-9a-f]{32}",info["job"])
    job = project/"cache"/"pyrrha"/info["job"]
    for k in ("input","scene"):
        if k in info:
            assert Path(info[k]).name==info[k] and stamp(scenes/info[k])==info[k+"Sha256"]
    for name,h in info["evidence"].items():
        assert Path(name).name==name and stamp(job/name)==h
    assert stamp(job/"job.json")==info["captureSha256"]
    doc = load(job/"job.json")
    assert doc["jobId"]==info["job"] and (doc["startFrame"],doc["endFrame"],doc["fps"])==(0,120,30.)
    assert doc["physics"]["substeps"]==sub and doc["backend"]=="uipc.cuda"
    fixed_inputs = fixed(doc,meta,job)
    assert fixed_inputs==baselines.setdefault(cfg["segments"],fixed_inputs)
    goal = expected(info,meta)
    points,faces,targets,miss = trajectory(meta,doc,job,goal)
    # Independent builds can have different Maya UUIDs and collider order.
    common = []
    for old_sub,old in streams.get(key,[]):
        step = math.gcd(old_sub,sub)
        assert all(np.array_equal(old[name][::old_sub//step],points[name][::sub//step]) for name in old)
        common.append(120*step+1)
    streams.setdefault(key,[]).append((sub,points))
    stats,rows = overview(meta,job,doc,info,goal,sub)
    status = load(job/"status.json")
    count = status["completed"]
    assert status["phase"]==info["phase"] and count==1+stats["steps"]//sub
    assert info["phase"]=="failed" or info["phase"]=="complete" and info["playbackComponentMm"]<.001
    xyz,actual,evidence = diagnostic(job,info,doc,targets,count,sub)
    assert np.isfinite(xyz).all() and np.array_equal(xyz[0],import_bytes(job,doc["samples"])[0])
    for i,c in enumerate(doc["physics"]["colliders"]):
        reference = rows[i::2]
        drift = np.linalg.norm(targets[c["id"]][::sub][:count].astype("d")-actual[c["id"]],axis=2)
        assert np.isfinite(drift).all() and drift[0].max()==0.
        for t in range(1,count):
            recorded = reference[t*sub-1]
            assert abs(drift[t].max()-float(recorded["tracking_m"]))<1.e-10
    origin = np.array(meta["originCm"])*10.
    axis = np.array(meta["axis"])
    tri = import_bytes(job,doc["triangles"])
    body = cast(points["Body"][0],faces["Body"],origin,axis)[-1]["mm"]
    changed = []
    center = []
    for t,f in enumerate(xyz):
        arm = cast(points["Forearm"][t*sub],faces["Forearm"],origin,axis)[0]["mm"]
        assert abs(arm-body-goal[t*sub])<.001
        crossings = [hit for hit in cast(f,tri,origin,axis) if body<=hit["mm"]<=arm]
        if [hit["sign"] for hit in crossings]!=[1]:
            changed.append(t)
        if t in (cfg["phases"][1],cfg["phases"][2],count-1):
            center.append(dict(frame=t,crossings=crossings,bodyMm=body,frontMm=arm))
    failure = None
    if status["phase"]=="failed":
        step = stats["steps"]+1
        arm = cast(points["Forearm"][step],faces["Forearm"],origin,axis)[0]["mm"]
        assert abs(arm-body-goal[step])<.001
        why = info["message"]
        code = ("tracking" if "tracking error" in why else "spacing" if "insufficient clearance" in why
                else "solver")
        if code!="solver":
            assert stats["failure"]["record"]["step"]==str(step)
        failure = dict(step=step,frame=step/sub,gapMm=arm-body,reason=code,message=why)
    return dict(source=meta["id"],scene=info.get("scene"),job=info["job"],vertices=meta["vertices"],
                substeps=sub,strength=cfg["strength"],segments=cfg["segments"],phases=cfg["phases"],
                gapMm=info["gapMm"],verified=info["phase"]=="complete",failure=failure,stats=stats,
                captureAndRunSeconds=info["capture_and_solve_seconds"],goalErrorMm=miss,
                frames=count,centerChanges=changed,center=center,commonSamples=common,
                playbackMm=info.get("playbackComponentMm"),evidence=evidence)

def run(clips):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    sources,streams,baselines,rows = {},{},{},[]
    project = Path(clips[0][0]).resolve().parents[2]
    for file,digest in clips:
        f = Path(file).resolve()
        assert stamp(f)==digest and f.parents[1]==project/"data"
        meta = load(f)
        stem = meta["id"]
        assert re.fullmatch("Pressure_[0-9a-f]{12}",stem) and f.parent.name==stem and stem not in sources
        assert stamp(project/"scenes"/stem/"Neutral.mb")==meta["initial"]
        assert [item["gapMm"] for item in meta["versions"]]==meta["settings"]["gaps"]
        sources[stem] = digest
        for item in meta["versions"]:
            print(stem,item["gapMm"],item["phase"],flush=True)
            rows.append(check_clip(project,meta,item,streams,baselines))
    assert all(stamp(project/"data"/k/"pressure.json")==v for k,v in sources.items())
    result = dict(version=1,sources=sources,baselines=baselines,rows=rows)
    out = project/"data"/("pressure-grid-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name,save(out/"grid.json",result))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--clip",action="append",required=True,nargs=2,metavar=("PRESSURE","SHA256"))
    run(parser.parse_args().clip)
