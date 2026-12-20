"""Verify common samples and compare normal/fast pressure on one grab binding."""
import argparse
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from fold_study import validated
from lift_compare import extract
from pressure_study import expected, import_bytes, load, save, stamp


NORMAL = (36,66,80,100)
QUICK = (60,66,80,84)
WIDTHS = (6.,4.,2.5)


def checksum(a):
    return sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def normalize(doc):
    data = deepcopy(doc)
    del data["jobId"],data["inputHash"]
    count = data["physics"].pop("substeps")
    for entry in (data["motion"],data["driveStreams"]["targets"],data["driveStreams"]["strengths"]):
        assert entry["shape"][0]==120*count+1
        assert entry["bytes"]==4*np.prod(entry["shape"])
        del entry["bytes"],entry["shape"][0]
    return data


def verify_streams(job, doc, meta, item, common, dynamic):
    markers = {}
    sub = doc["physics"]["substeps"]
    phases = tuple(meta["settings"]["phases"])
    width = item["gapMm"]
    assert sub in (6,12,24) and phases in (NORMAL,QUICK)
    def match(key, data, shared=False):
        digest = checksum(data)
        book = common if shared else dynamic
        assert book.setdefault(key,digest)==digest, (job.name,key)
        markers[key] = digest
    for key in ("samples","triangles","colliderTriangles"):
        match(key,import_bytes(job,doc[key]),True)
    for key in ("indices","weights"):
        match(key,import_bytes(job,doc["driveStreams"][key]),True)
    point = import_bytes(job,doc["driveStreams"]["targets"])
    strength = import_bytes(job,doc["driveStreams"]["strengths"])
    bodies = import_bytes(job,doc["motion"])
    goal = expected(item,meta)
    start = 0
    for c in doc["physics"]["colliders"]:
        stop = start+c["vertexCount"]
        label = meta["colliders"][c["id"]]
        group = bodies[:,start:stop]
        if label=="Forearm":
            velocity = np.diff(group.astype(float),axis=0) @ np.asarray(meta["axis"])
            sign = velocity.mean(axis=1)*1000*30*sub
            assert np.max(abs(sign-np.diff(goal)*30*sub))<.1
            index = np.flatnonzero((np.arange(len(goal))<=36*sub) |
                                   ((np.arange(len(goal))>=66*sub)&(np.arange(len(goal))<=80*sub)) |
                                   (np.arange(len(goal))>=100*sub))
            match("commonHold/"+str(width),group[index[(index%(sub//6))==0]])
        for check in (6,12,24):
            if check<=sub:
                sample = slice(None,None,sub//check)
                tag = "/"+str(check)
                if label=="Forearm":
                    match(label+tag+"/"+str(width)+"/"+str(phases[0]),group[sample])
                else:
                    match(label+tag,group[sample],True)
        start = stop
    assert start==bodies.shape[1]
    for check in (6,12,24):
        if check<=sub:
            sample = slice(None,None,sub//check)
            match("drives/"+str(check),point[sample],True)
            match("strengths/"+str(check)+"/"+str(item["grab"]),strength[sample])
    return dict(peakApproachMmS=float(-sign.min()),peakAwayMmS=float(sign.max()),
                maxTargetStepMm=float(max(abs(sign))/(30*sub)),digests=markers)


def relative(frames, baseline, limit):
    error = np.linalg.norm(frames[:limit+1].astype(float)-baseline[:limit+1],axis=2)*1000.
    return dict(maxMm=float(error.max()),p95Mm=float(np.percentile(error,95)),end=limit)


def evidence(project, doc, meta, item, row, stats, sources, signatures, folder, review, grid):
    job = project/"cache"/"pyrrha"/row["job"]
    pair = extract(row,item,meta,job,sources)
    sub = meta["settings"]["substeps"]
    timing = "fast" if tuple(meta["settings"]["phases"])==QUICK else "normal"
    assert doc["jobId"]==job.name and doc["physics"]["substeps"]==sub
    assert sub==6 or timing=="fast"
    key = timing+str(sub)+"/"+str(item["gapMm"])+"/"+str(item["grab"])
    pair.update(timing=timing,substeps=sub,source=meta["id"],durationS=120/30)
    pair.update(verify_streams(job,doc,meta,item,*signatures))
    ext = "bin" if row["phase"]=="complete" else "tmp"
    file = job/"output"/("positions."+ext)
    assert stamp(file)==row["evidence"]["positions"]
    positions = np.fromfile(file,"<f4").reshape(row["frames"],doc["vertexCount"],3)
    assert np.isfinite(positions).all()
    pair["captureS"] = item["capture_seconds"]
    if row["failure"]:
        if row["failure"]["reason"] in ("tracking","clearance"):
            analysis = validated(project,meta,stats,item,row,pair,review,grid)
            pair["linesSha256"] = save(folder/(job.name+".json"),analysis)
            rejected = analysis["views"]["rejected"]
            for mode in ("target","proxy"):
                section = rejected[mode]
                center = section["focus"]["center"]
                where = section["focus"]["targetsecondM"]
                assert center["state"]=="measured"
                pair[mode+"Lines"] = dict(states=section["states"],short=section["shortOfSpace"],
                                          center=center,atTarget=where,tightest=section["tightest"])
        else:
            raise RuntimeError("Unmeasured stop in "+job.name)
    return key,pair,positions

def run(batches, review, grid):
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert review.name=="PyrrhaReviewWorker.exe"
    root = Path(batches[0][0]).resolve().parents[1]
    assert root.name=="data" and (root.parent/"workspace.mel").is_file()
    folder = root/("speed-check-"+uuid4().hex[:8])
    folder.mkdir()
    print(folder.name,flush=True)
    report = dict(schema=1,review=stamp(review),gridMm=grid,batches=[],cases={})
    base_doc = base_meta = None
    common,dynamic,positions = {},{},{}
    for filename,digest in batches:
        path = Path(filename).resolve()
        assert path.name=="study.json" and path.parents[1]==root and stamp(path)==digest
        assert re.fullmatch("lift-study-[a-f0-9]{8}",path.parent.name)
        stats = load(path)
        assert re.fullmatch("PressureLift_[a-f0-9]{12}",stats["source"])
        src = root/stats["source"]/"lift.json"
        assert stamp(src)==stats["sha256"]
        meta = load(src)
        assert meta["settings"]==stats["settings"] and meta["settings"]["strength"]==256000.
        assert stats["review"]==report["review"]
        if base_meta is None:
            base_meta = meta
            bound,token = meta["settings"]["bound"]
            assert re.fullmatch("PressureLift_[a-f0-9]{12}",bound)
            assert stamp(root/bound/"lift.json")==token
            assert stamp(root.parent/"scenes"/bound/"Bound.mb")==meta["sourceBoundSha256"]
        assert base_meta["settings"]["bound"]==meta["settings"]["bound"]
        for key in ("binding","colliders","topologyHash","sourceBoundSha256","workerSha256","axis",
                    "originCm","grip","other","armXCm","vertices","clothId"):
            assert base_meta[key]==meta[key]
        assert len(meta["versions"])==len(stats["rows"])
        report["batches"].append(dict(study=path.parent.name,sha256=digest,source=meta["id"],
                                      receipt=stats["sha256"],settings=meta["settings"]))
        for item,row in zip(meta["versions"],stats["rows"]):
            if item["gapMm"] not in WIDTHS:
                continue
            assert item["job"]==row["job"] and re.fullmatch("[a-f0-9]{32}",row["job"])
            job = root.parent/"cache"/"pyrrha"/row["job"]
            doc = load(job/"job.json")
            canonical = normalize(doc)
            if base_doc is None:
                base_doc = canonical
            assert canonical==base_doc
            key,pair,xyz = evidence(root.parent,doc,meta,item,row,stats,path.parent,
                                    (common,dynamic),folder,review,grid)
            assert key not in positions
            positions[key] = xyz
            report["cases"][key] = pair
            print(key,pair["phase"],flush=True)
    for key,pair in report["cases"].items():
        name,suffix = key.split("/",1)
        reference = "normal6/"+suffix
        assert reference in positions
        if name=="normal6":
            continue
        xyz = positions[key]
        pair["beforePress"] = relative(xyz,positions[reference],36)
        fast = "fast6/"+suffix
        if fast in positions:
            pair["beforeFast"] = relative(xyz,positions[fast],60)
            pair["throughLastCommon"] = relative(xyz,positions[fast],min(len(xyz),len(positions[fast]))-1)
    assert stamp(review)==report["review"]
    report.update(common=common,groups=dynamic)
    print(folder.name,save(folder/"speed.json",report),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("review",type=Path)
    parser.add_argument("--batch",dest="batches",nargs=2,action="append",required=True)
    parser.add_argument("--grid",type=float,choices=(.5,1.,2.),default=.5)
    run(**vars(parser.parse_args()))
