"""Recompute the pressure section and distances from a rejected CUDA substep."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
from uuid import uuid4

import numpy as np

from pressure_study import expected, import_bytes, load, read_rows, save, stamp, trajectory
from pressure_geometry import pair, scan


def inspect(project,meta,item,review,probe,out):
    assert re.fullmatch("[0-9a-f]{32}",item["job"])
    job = project/"cache"/"pyrrha"/item["job"]
    path = job/"contact-failure.bin"
    assert not (job/"contact-failure.part").exists()
    assert stamp(job/"job.json")==item["captureSha256"]
    doc = load(job/"job.json")
    assert doc["jobId"]==job.name and item["evidence"]["status.json"]==stamp(job/"status.json")
    if item["phase"]=="complete":
        assert not path.exists() and stamp(job/"result.json")==item["resultSha256"]
        return dict(accepted=True,job=job.name,gapMm=item["gapMm"])
    assert item["phase"]=="failed" and not (job/"result.json").exists()
    assert item["evidence"][path.name]==stamp(path)
    folder = out/job.name
    folder.mkdir()
    p = subprocess.run([str(review),"contact-failure","--input",str(job/"job.json")],
                       capture_output=True,timeout=90)
    assert p.returncode==0,(p.stdout,p.stderr)
    event = json.loads(p.stdout.splitlines()[-1])
    assert event["phase"]=="complete"
    summary = event["failure"]
    raw = path.read_bytes()
    magic,step,size = struct.unpack_from("<8sII",raw)
    assert magic==b"PYRFAIL1" and step==summary["step"]
    assert event["recordSha256"]==sha256(raw[:-64]).hexdigest()==raw[-64:].decode("ascii")
    assert json.loads(raw[16:16+size])==summary
    assert summary["jobId"]==job.name and summary["inputHash"]==doc["inputHash"]
    assert summary["message"]==item["message"]
    stream = np.frombuffer(raw[16+size:-64],dtype="<f4").reshape(-1,3)
    assert np.isfinite(stream).all()
    axis = summary["failedIndex"]
    collider = summary["colliders"][axis]
    assert collider["failed"] and not any(c["failed"] for c in summary["colliders"][:axis])
    assert meta["colliders"][collider["id"]]=="Forearm"
    assert stamp(job/"contact.csv")==item["evidence"]["contact.csv"]
    record = read_rows(job/"contact.csv")[-1]
    assert int(record["step"])==step and int(record["collider"])==axis
    assert int(record["tracking_vertex"])==collider["trackingVertex"]
    assert abs(1000*float(record["tracking_m"])-collider["trackingMm"])<1.e-8
    for key in ("target","proxy"):
        assert abs(1000*float(record[key+"_margin_m"])-collider[key]["marginMm"])<1.e-8
        assert int(record[key+"_face"])==collider[key]["colliderFace"]
    assert int(record["cloth_face"])==collider["target"]["clothFace"]
    n = doc["vertexCount"]
    fabric = (stream[:n][None],import_bytes(job,doc["triangles"]))
    goal = expected(item,meta)
    target,tri,_,_ = trajectory(meta,doc,job,goal)
    shapes = {}
    errors = []
    checks = {}
    for i,c in enumerate(summary["colliders"]):
        key = meta["colliders"][c["id"]]
        assert c["id"]==doc["physics"]["colliders"][i]["id"]
        count = c["vertices"]
        observed = stream[n+count:n+2*count]
        animated = stream[n:n+count]
        assert np.array_equal(animated,target[key][step])
        n+=2*count
        drift = np.linalg.norm(animated.astype(float)-observed,axis=1)*1000
        assert abs(drift.max()-c["trackingMm"])<1.e-9
        assert abs(drift[c["trackingVertex"]]-c["trackingMm"])<1.e-9
        shapes[key] = ((animated[None],tri[key]),(observed[None],tri[key]))
        for name,mesh in zip(("target","proxy"),shapes[key]):
            values,t = pair(folder,key+"-"+name,probe,fabric,mesh,threads=1)
            errors.append(abs(c[name]["distanceMm"]-float(values["gap_mm"][0])))
            checks[key+"-"+name] = t
            self_mm = float(values["garment_mm"][0])
    assert n==len(stream) and max(errors)<1.e-7
    body,arm = shapes["Body"],shapes["Forearm"]
    section, = scan(meta,body[0],arm[0],fabric,arm[1][0],[goal[step]])
    section["frame"] = summary["frame"]
    actual,_ = pair(folder,"actual",probe,body[1],arm[1],threads=1)
    wanted,_ = pair(folder,"target",probe,body[0],arm[0],threads=1)
    assert abs(wanted["gap_mm"][0]-goal[step])<.001
    assert all(test["normalSigns"]==[1] for test in section["rays"])
    section_hash = save(folder/"section.json",section)
    result = dict(accepted=False,job=job.name,gapMm=item["gapMm"],record=event["recordSha256"],
                  review=save(folder/"review.json",event),first=summary["frame"],bytes=len(raw),
                  maxGapErrorMm=max(errors),checks=checks,reason=summary["reason"],selfMm=self_mm,
                  center=section["rays"][0],section=section_hash,forearm=collider,
                  targetMm=float(wanted["gap_mm"][0]),actualMm=float(actual["gap_mm"][0]))
    print(item["gapMm"],summary["frame"],summary["reason"],result["targetMm"],result["actualMm"],flush=True)
    return result


def run(clip,review,probe):
    if not __debug__:
        raise RuntimeError("Assertions required")
    project = Path(clip[0][0]).resolve().parents[2]
    assert review.name=="PyrrhaReviewWorker.exe" and probe.name=="DrapeProbe.exe"
    out = project/"data"/("pressure-failure-"+uuid4().hex[:8])
    out.mkdir()
    data = dict(version=1,review=stamp(review),probe=stamp(probe),cases=[])
    for file,digest in clip:
        source = Path(file).resolve()
        assert source.parents[1]==project/"data" and stamp(source)==digest
        meta = load(source)
        assert re.fullmatch("Pressure_[0-9a-f]{12}",meta["id"]) and meta["id"]==source.parent.name
        samples = [inspect(project,meta,item,review,probe,out) for item in meta["versions"]]
        data["cases"].append(dict(source=meta["id"],sha256=digest,rows=samples))
        assert stamp(source)==digest
    assert stamp(review)==data["review"] and stamp(probe)==data["probe"]
    print(out.name,save(out/"evidence.json",data))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("review",type=Path)
    p.add_argument("probe",type=Path)
    p.add_argument("--clip",nargs=2,action="append",required=True)
    run(**vars(p.parse_args()))
