"""Audit the single-layer pressure study. Run with Python 3, NumPy and DrapeProbe."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys
from uuid import uuid4

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Core"))
from sleeve_drape import import_bytes, load, read_rows
from contact_records import records
from pressure_geometry import actual, pair, scan


def stamp(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path,doc):
    data = (json.dumps(doc,indent=2,allow_nan=False)+"\n").encode()
    with path.open("xb") as file:
        file.write(data)
    return sha256(data).hexdigest()


def expected(item,meta):
    sub = meta["settings"]["substeps"]
    t = np.arange(121)
    a,b,c,d = meta["settings"]["phases"]
    u = np.clip(np.minimum((t-a)/(b-a),(d-t)/(d-c)),0.,1.)
    gap = 96.+(item["gapMm"]-96.)*u*u*(3.-2.*u)
    assert np.max(np.abs(gap-item["targetMm"]))<1.e-10
    return np.interp(np.arange(120*sub+1)/sub,t,gap)


def trajectory(meta, doc, job, goal):
    raw = import_bytes(job,doc["motion"])
    faces = import_bytes(job,doc["colliderTriangles"])
    points,tri,targets = {},{},{}
    vertex = face = 0
    for c in doc["physics"]["colliders"]:
        name = meta["colliders"][c["id"]]
        n,m = c["vertexCount"],c["faceCount"]
        xyz = raw[:,vertex:vertex+n]
        idx = faces[face:face+m]
        assert sha256(struct.pack("<I",n)+idx.tobytes()).hexdigest()==c["topologyHash"]
        assert c["friction"]==.35 and c["radius"]==.0005
        assert c["strength"]==(meta["settings"]["strength"] if name=="Forearm" else 4000.)
        points[name],tri[name],targets[c["id"]] = xyz,idx,xyz
        vertex += n
        face += m
    assert len(goal)==len(raw) and len(faces)==face and vertex==raw.shape[1]
    assert set(points)=={"Body","Forearm"} and np.all(points["Body"]==points["Body"][0])
    axis = np.array(meta["axis"])
    assert np.allclose(axis,np.array([0.,1.,15.])/np.sqrt(226.))
    assert np.allclose(meta["originCm"],[0.,99.,10.6-1./3.])
    # Validate every sampled vertex on the target, including subframes.
    moved = 1000*(points["Forearm"].astype("d")-points["Forearm"][0])
    miss = np.linalg.norm(moved-(goal-96.)[:,None,None]*axis,axis=2)
    assert miss.max()<.001
    return points,tri,targets,float(miss.max())


def extreme(rows,field,sub,high=False):
    if not rows:
        return None
    data = np.array([float(r[field]) for r in rows])
    assert np.isfinite(data).all()
    i = int(data.argmax() if high else data.argmin())
    row = rows[i]
    result = dict(mm=1000*float(data[i]),step=int(row["step"]),frame=int(row["step"])/sub)
    for k in ("tracking_vertex","cloth_face","target_face","proxy_face"):
        if k in row:
            result[k] = int(row[k])
    return result


def overview(meta,job,doc,info,goal,sub):
    steps = read_rows(job/"steps.csv")
    drives = read_rows(job/"drives.csv")
    contacts = read_rows(job/"contact.csv")
    assert steps and [int(r["step"]) for r in steps]==list(range(1,len(steps)+1))
    assert all(0<int(r["iterations"]) and float(r["fixed_error_m"])==0 for r in steps)
    assert [int(r["step"]) for r in drives]==list(range(1,len(steps)+1))
    assert all(r["id"]=="follow" and float(r["strength"])==1. for r in drives)
    stats = dict(steps=len(steps),maxIterations=max(int(r["iterations"]) for r in steps),
                 advanceSeconds=sum(float(r["seconds"]) for r in steps),
                 follow=extreme(drives,"weighted_rms_m",sub,True),contacts={})
    assert all((int(r["step"]),int(r["collider"]))==(i//2+1,i%2) for i,r in enumerate(contacts))
    violation = [r for r in contacts if float(r["tracking_m"])>.0005 or
                 min(float(r["target_margin_m"]),float(r["proxy_margin_m"]))<-.000001]
    for i,c in enumerate(doc["physics"]["colliders"]):
        part = contacts[i::2]
        name = meta["colliders"][c["id"]]
        stats["contacts"][name] = dict(rows=len(part),visible=extreme(part,"target_margin_m",sub),
                                    proxy=extreme(part,"proxy_margin_m",sub),
                                    tracking=extreme(part,"tracking_m",sub,True))
    if info["phase"]=="complete":
        assert not violation and len(steps)==120*sub and len(contacts)==2*len(steps)
    else:
        assert len(steps)<120*sub
        if violation:
            assert violation==contacts[-1:] and int(violation[0]["step"])==len(steps)+1
            row = violation[0]
            assert ("step "+row["step"]+" ") in info["message"]
            stats["failure"] = dict(record=row,scheduledGapMm=float(goal[len(steps)+1]))
    return stats,contacts

def diagnostic(job, info, doc, targets, count, sub):
    completed = info["phase"]=="complete"
    ext = ".bin" if completed else ".tmp"
    positions = job/"output"/("positions"+ext)
    contact = job/"output"/("contact"+ext)
    if completed:
        assert stamp(job/"result.json")==info["resultSha256"]
        result = load(job/"result.json")
        for k in ("inputHash","physics","clothId","jobId","vertexCount","topologyHash"):
            assert result[k]==doc[k]
        assert info["allPoints"] and info["reopenedHash"]==doc["inputHash"]
        assert count==121 and records(job)==info["surfaceBytes"]
        assert stamp(positions)==result["outputHash"]
        xyz = import_bytes(job,result["positions"])
        assert all(sha256(p.tobytes()).hexdigest()==h for p,h in zip(xyz,result["frameHashes"]))
    else:
        # Only inspect complete integer samples from this local failed run.
        # These are unauthenticated diagnostics and must never be attached.
        assert not (job/"result.json").exists() and count<121
        assert positions.stat().st_size==12*count*doc["vertexCount"]
        xyz = np.memmap(positions,"<f4","r",shape=(count,doc["vertexCount"],3))
        coll = doc["physics"]["colliders"]
        assert contact.stat().st_size==8+sum(12*c["faceCount"]+24*count*c["vertexCount"] for c in coll)
        with contact.open("rb") as stream:
            assert stream.read(8)==b"PYRCNT01"
            assert stream.read(doc["colliderTriangles"]["bytes"])==(job/"input/colliderTriangles.bin").read_bytes()
    measured = actual(contact,doc["physics"]["colliders"],targets,sub,count)
    return xyz,measured,dict(positions=stamp(positions),contact=stamp(contact),published=completed)


def minimum(series,divisor):
    index = int(np.argmin(series))
    return dict(mm=float(series[index]),sample=index,frame=index/divisor)


def inspect(project,meta,info,out,probe):
    assert re.fullmatch("[0-9a-f]{32}",info["job"]) and re.fullmatch("Press[0-9]+",info["name"])
    job = project/"cache"/"pyrrha"/info["job"]
    scene = project/"scenes"/meta["id"]
    for k in ("input","scene"):
        if k in info:
            assert Path(info[k]).name==info[k] and stamp(scene/info[k])==info[k+"Sha256"]
    for name,h in info["evidence"].items():
        assert Path(name).name==name and stamp(job/name)==h
    doc = load(job/"job.json")
    assert stamp(job/"job.json")==info["captureSha256"] and doc["jobId"]==job.name
    assert doc["topologyHash"]==meta["topologyHash"] and doc["vertexCount"]==meta["vertices"]
    assert (doc["startFrame"],doc["endFrame"],doc["fps"])==(0,120,30)
    p = doc["physics"]
    sub = p["substeps"]
    assert doc["backend"]=="uipc.cuda" and p["gravityY"]==-9.81 and p["selfContact"]
    assert p["material"]["thickness"]==.001 and sub==meta["settings"]["substeps"]
    assert p["solver"]==dict(femPreconditioner="mas",integrator="bdf1",
                             linearRelativeTolerance=1.e-7,velocityTolerance=.005)
    goal = expected(info,meta)
    target,faces,raw,err = trajectory(meta,doc,job,goal)
    report,rows = overview(meta,job,doc,info,goal,sub)
    status = load(job/"status.json")
    count = status["completed"]
    assert status["phase"]==info["phase"] and count==1+report["steps"]//sub
    xyz,observed,evidence = diagnostic(job,info,doc,raw,count,sub)
    fabric = import_bytes(job,doc["triangles"])
    samples = import_bytes(job,doc["samples"])
    assert np.all(samples==samples[0]) and np.array_equal(samples[0],xyz[0])
    assert sha256(struct.pack("<I",doc["vertexCount"])+fabric.tobytes()).hexdigest()==doc["topologyHash"]
    report.update(job=job.name,name=info["name"],gapMm=info["gapMm"],phase=info["phase"],
                  frames=count,evidence=evidence,trajectoryErrorMm=err,tables={})
    inputs = {f.name:stamp(f) for f in (job/"input").glob("*.bin")}
    report["inputs"] = inputs
    folder = out/info["name"]
    folder.mkdir()

    # Include the entire target trajectory, even the portion after an aborted simulation.
    data,h = pair(folder,"scheduled",probe,(target["Body"],faces["Body"]),
                  (target["Forearm"],faces["Forearm"]))
    report["tables"]["scheduled"] = h
    curve = data["gap_mm"]
    report["targetPair"] = minimum(curve,sub)
    report["pairErrorMm"] = float(np.max(np.abs(curve-goal)))
    assert report["pairErrorMm"]<.001
    tight = np.flatnonzero(curve<2.-.002)
    report["belowRequired"] = int(tight[0])/sub if len(tight) else None
    if "failure" in report:
        report["failure"]["gapMm"] = float(curve[report["steps"]+1])
    report["speedMmPerSec"] = float(30*sub*np.max(np.abs(np.diff(goal))))
    arm = None
    minimum_self = None
    for i,c in enumerate(p["colliders"]):
        name = meta["colliders"][c["id"]]
        ref = rows[i::2]
        subset = target[name][::sub][:count]
        measured = observed[c["id"]]
        if name=="Forearm":
            arm = measured
        drift = np.linalg.norm(subset.astype("d")-measured,axis=2).max(axis=1)*1000
        assert np.max(drift)<=.500001
        error = [abs(float(ref[t*sub-1]["tracking_m"])*1000-drift[t]) for t in range(1,count)]
        assert max(error,default=0.)<1.e-7
        for side,stream in (("target",subset),("proxy",measured)):
            key = name+"-"+side
            data,h = pair(folder,key,probe,(xyz,fabric),(stream,faces[name]))
            report["tables"][key] = h
            if minimum_self is None:
                minimum_self = data["garment_mm"]
            assert np.array_equal(minimum_self,data["garment_mm"])
            error = [abs(float(ref[t*sub-1][side+"_margin_m"])*1000+1.-data["gap_mm"][t])
                     for t in range(1,count)]
            assert max(error,default=0.)<1.e-7 and min(data["gap_mm"])>=.999
            report[key] = minimum(data["gap_mm"],1)
            report[key]["maxDifferenceMm"] = max(error,default=0.)
    report["self"] = minimum(minimum_self,1)
    body = (target["Body"][::sub][:count],faces["Body"])
    front = (target["Forearm"][::sub][:count],faces["Forearm"])
    rays = scan(meta,body,front,(xyz,fabric),arm,goal[::sub])
    report["raySha256"] = save(folder/"section.json",rays)
    center = [r["rays"][0] for r in rays]
    report["centerChanges"] = [i for i,r in enumerate(center) if r["normalSigns"]!=[1]]
    report["otherChanges"] = sum(x["normalSigns"]!=[1] for r in rays for x in r["rays"][1:])
    report["centralSamples"] = {i:center[i] for i in sorted({0,36,count-1,*meta["settings"]["phases"]}) if i<count}
    return report


def run(file,digest,probe):
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert stamp(file)==digest
    meta = load(file)
    assert meta["version"]==1 and re.fullmatch("Pressure_[0-9a-f]{12}",meta["id"])
    assert file.parent.name==meta["id"] and probe.name=="DrapeProbe.exe"
    project = file.resolve().parents[2]
    assert stamp(project/"scenes"/meta["id"]/"Neutral.mb")==meta["initial"]
    assert meta["settings"]["gaps"]==[item["gapMm"] for item in meta["versions"]]
    out = project/"data"/("pressure-study-"+uuid4().hex[:8])
    out.mkdir()
    result = dict(version=1,source=meta["id"],sha256=digest,probe=stamp(probe),rows=[])
    for info in meta["versions"]:
        print(out.name,info["name"],info["gapMm"],flush=True)
        row = inspect(project,meta,info,out,probe)
        result["rows"].append(row)
        assert all(h==result["rows"][0]["inputs"][name] for name,h in row["inputs"].items()
                   if name!="motion.bin")
        print("checked",row["phase"],row["targetPair"],row["self"],flush=True)
    assert stamp(file)==digest and stamp(probe)==result["probe"]
    print(out.name,save(out/"study.json",result))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("digest")
    parser.add_argument("probe",type=Path)
    run(**vars(parser.parse_args()))
