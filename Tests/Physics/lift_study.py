"""Repeatable contact and motion audit for a paired grab/pressure experiment."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct
from uuid import uuid4

import numpy as np

from lift_measures import failure, tracking
from pressure_geometry import pair, scan
from pressure_study import diagnostic, expected, extreme, import_bytes, load, minimum, read_rows, save, stamp


def arrays(meta, job, doc, goal):
    raw = import_bytes(job, doc["motion"])
    surfaces = import_bytes(job, doc["colliderTriangles"])
    groups = {}
    targets = {}
    v = f = 0
    for c in doc["physics"]["colliders"]:
        uid = c["id"]
        name = meta["colliders"][uid]
        n, m = c["vertexCount"], c["faceCount"]
        points, faces = raw[:,v:v+n], surfaces[f:f+m]
        assert sha256(struct.pack("<I",n)+faces.tobytes()).hexdigest() == c["topologyHash"]
        v += n
        f += m
        assert c["friction"] == .35 and c["radius"] == .0005
        assert c["strength"] == {"Body":4000., "Forearm":meta["settings"]["strength"],
                                 "Palm":meta["settings"]["palm_strength"]}[name]
        groups[name] = (points, faces)
        targets[uid] = points
    assert raw.shape == (len(goal), v, 3) and surfaces.shape == (f, 3)
    assert set(groups) == {"Body","Forearm","Palm"}
    body, arm, palm = (groups[n][0] for n in ("Body","Forearm","Palm"))
    assert np.all(body == body[0])
    assert np.allclose(meta["axis"], np.array([0.,1.,15.])/np.sqrt(226.))
    assert np.allclose(meta["originCm"], [0.,99.,10.6-1./3.])
    assert abs(.5*float(arm[0,:,0].min()+arm[0,:,0].max())*100 - meta["armXCm"]) < .0001
    horizontal = (palm[:,:,0].min(axis=1).astype(float) - arm[:,:,0].max(axis=1))*1000
    assert min(horizontal) > 10 and abs(min(horizontal)-meta["palmClearance"]["mm"]) < .0001
    moved = 1000*(arm.astype(float) - arm[0])
    miss = np.linalg.norm(moved-(goal-96.)[:,None,None]*np.array(meta["axis"]),axis=2)
    assert miss.max() < .001
    return groups, targets, float(miss.max())


def scheduled(data, sub, goal, folder, probe, meta, centered):
    stats = {}
    for a,b in (("Body","Palm"), ("Body","Forearm"), ("Forearm","Palm")):
        key = a + "-" + b
        metrics, digest = pair(folder,key,probe,data[a],data[b])
        row = minimum(metrics["gap_mm"], sub)
        row.update(firstSelf=minimum(metrics["garment_mm"], sub),
                   secondSelf=minimum(metrics["body_mm"], sub), csv=digest)
        assert min(row["mm"],row["firstSelf"]["mm"],row["secondSelf"]["mm"])>0
        if key == "Body-Forearm":
            row["gapErrorMm"] = float(np.max(abs(metrics["gap_mm"]-goal)))
            assert row["gapErrorMm"] < .001
        stats[key] = row
    if centered:
        # Geometric counterfactual only. Do not feed intersecting proxies to the solver.
        arm = data["Forearm"][0].copy()
        arm[:,:,0] -= meta["armXCm"]*.01
        metrics, digest = pair(folder,"Unshifted",probe,(arm, data["Forearm"][1]),data["Palm"])
        zeros = np.flatnonzero(metrics["gap_mm"]<1.e-7)
        stats["unshifted"] = dict(minimum=minimum(metrics["gap_mm"],sub), hits=len(zeros),
                                  first=int(zeros[0])/sub if len(zeros) else None,csv=digest)
    return stats


def summary(meta, job, doc, item, problem, status_root=None):
    spec = doc["physics"]
    sub = spec["substeps"]
    steps = read_rows(job/"steps.csv")
    rows = read_rows(job/"contact.csv")
    assert steps and [int(r["step"]) for r in steps] == list(range(1,len(steps)+1))
    assert all(0<int(r["iterations"]) and float(r["fixed_error_m"])==0 for r in steps)
    assert all((int(r["step"]),int(r["collider"])) == (i//3+1,i%3) for i,r in enumerate(rows))
    rejected = [r for r in rows if float(r["tracking_m"])>.0005 or
                min(float(r["target_margin_m"]),float(r["proxy_margin_m"]))<-.000001]
    if item["phase"] == "complete":
        assert not problem and not rejected and len(steps)==120*sub and len(rows)==3*len(steps)
    elif problem["reason"]!="other":
        assert rejected == rows[-1:] and int(rejected[0]["step"])==len(steps)+1==problem["step"]
        assert meta["colliders"][spec["colliders"][int(rejected[0]["collider"])]["id"]] == problem["collider"]
    else:
        assert not rejected
    contacts = {}
    for i,c in enumerate(spec["colliders"]):
        name = meta["colliders"][c["id"]]
        part = rows[i::3]
        contacts[name] = dict(rows=len(part), visible=extreme(part,"target_margin_m",sub),
                              proxy=extreme(part,"proxy_margin_m",sub), tracking=extreme(part,"tracking_m",sub,True))
    status = load((status_root or job)/"status.json")
    assert status["phase"] == item["phase"] and status["completed"] == 1+len(steps)//sub
    return dict(job=job.name, name=item["name"], gapMm=item["gapMm"], grab=item["grab"],
                phase=item["phase"], failure=problem, steps=len(steps), frames=status["completed"],
                contacts=contacts, maxIterations=max(int(r["iterations"]) for r in steps),
                advanceS=sum(float(r["seconds"]) for r in steps),
                elapsedS=item["capture_and_solve_seconds"]), rows


def measured(meta, job, doc, data, targets, rows, stats, item, folder, probe, goal, review):
    spec = doc["physics"]
    sub, count = spec["substeps"], stats["frames"]
    xyz, actual, proof = diagnostic(job,item,doc,targets,count,sub)
    stats["evidence"] = proof
    faces = import_bytes(job,doc["triangles"])
    samples = import_bytes(job,doc["samples"])
    assert np.all(samples==samples[0]) and np.array_equal(samples[0],xyz[0])
    assert sha256(struct.pack("<I",doc["vertexCount"])+faces.tobytes()).hexdigest()==doc["topologyHash"]
    stats["motion"] = tracking(meta,item,job,doc,xyz,stats["steps"],review)
    minimum_self = None
    integer = {}
    for i,c in enumerate(spec["colliders"]):
        name = meta["colliders"][c["id"]]
        points, triangles = data[name]
        target = points[::sub][:count]
        proxy = actual[c["id"]]
        integer[name] = (target, triangles)
        ref = rows[i::3]
        drift = np.linalg.norm(target.astype(float)-proxy,axis=2).max(axis=1)*1000
        assert drift.max() <= .500001
        assert max(abs(float(ref[t*sub-1]["tracking_m"])*1000-drift[t]) for t in range(1,count)) < 1.e-7
        for side, surface in (("target",target),("proxy",proxy)):
            key = name+"-"+side
            values, digest = pair(folder,key,probe,(xyz,faces),(surface,triangles))
            error = [abs(float(ref[t*sub-1][side+"_margin_m"])*1000+1.-values["gap_mm"][t])
                     for t in range(1,count)]
            assert max(error) < 1.e-7 and values["gap_mm"].min()>=.999
            if minimum_self is None:
                minimum_self = values["garment_mm"]
            assert np.array_equal(minimum_self,values["garment_mm"])
            stats[key] = dict(minimum(values["gap_mm"],1), csv=digest, maxDifferenceMm=max(error))
    stats["self"] = minimum(minimum_self,1)
    assert stats["self"]["mm"] > 0
    proxy = next(actual[c["id"]] for c in spec["colliders"] if meta["colliders"][c["id"]]=="Forearm")
    rays = (0.,-5.,5.,-10.,10.,-20.,20.,-40.,30.,-60.,38.,-80.,-100.)
    sliced = scan(meta,integer["Body"],integer["Forearm"],(xyz,faces),proxy,goal[::sub],rays)
    stats["section"] = save(folder/"section.json",sliced)
    changes = [(s["frame"],r["xMm"],r["normalSigns"]) for s in sliced for r in s["rays"]
               if r["normalSigns"] != [1]]
    stats["layers"] = dict(checked=len(sliced)*len(rays), changed=len(changes),
                           first=changes[0] if changes else None, peak=max(
                               r["count"] for s in sliced for r in s["rays"]),
                           center=[s["frame"] for s in sliced if s["rays"][0]["normalSigns"] != [1]])
    return xyz

def run(file, digest, probe, review):
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert stamp(file)==digest and probe.name=="DrapeProbe.exe" and review.name=="PyrrhaReviewWorker.exe"
    meta = load(file)
    project = file.resolve().parents[2]
    assert re.fullmatch("PressureLift_[a-f0-9]{12}",meta["id"]) and file.parent.name == meta["id"]
    assert file.resolve().parents[1] == project/"data"
    scenes = project/"scenes"/meta["id"]
    assert stamp(scenes/"Bound.mb") == meta["boundSha256"]
    assert stamp(review.parent/"cuda"/"PyrrhaCudaWorker.exe")==meta["workerSha256"]
    binding = meta["binding"]
    fallback = project/"cache"/"pyrrha"/binding["job"]
    assert stamp(fallback/"result.json")==binding["resultSha256"]
    assert [item["gapMm"] for item in meta["versions"]] == [x for x in meta["settings"]["gaps"] for _ in range(2)]
    out = project/"data"/("lift-study-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name, flush=True)
    report = dict(version=1,source=meta["id"],sha256=digest,probe=stamp(probe),review=stamp(review),
                  settings=meta["settings"],colliders=meta["colliders"],rows=[],comparisons=[])
    schedules = {}
    inputs = {}
    previous = None
    reference = None
    for i, item in enumerate(meta["versions"]):
        assert item["grab"] == bool(i%2)
        name = ("Lift" if i%2 else "Free")+"%02d"%(i//2)
        assert item["name"]==name and re.fullmatch("[0-9a-f]{32}",item["job"])
        assert item["prior"] == (fallback/"result.json").relative_to(project).as_posix()
        job = project/"cache"/"pyrrha"/item["job"]
        for key in ("scene","input"):
            if key in item:
                assert Path(item[key]).name==item[key] and stamp(scenes/item[key])==item[key+"Sha256"]
        for filename,checksum in item["evidence"].items():
            assert Path(filename).name==filename and stamp(job/filename)==checksum
        doc = load(job/"job.json")
        assert doc["jobId"] == job.name and stamp(job/"job.json")==item["captureSha256"]
        assert doc["backend"]=="uipc.cuda" and doc["schemaVersion"]==6
        assert (doc["startFrame"],doc["endFrame"],doc["fps"])==(0,120,30.)
        assert (doc["clothId"],doc["vertexCount"],doc["topologyHash"])==(
            meta["clothId"],meta["vertices"],meta["topologyHash"])
        spec = doc["physics"]
        if reference is None:
            reference = spec
        sub = spec["substeps"]
        assert spec == reference and spec["material"]["thickness"]==.001 and spec["selfContact"]
        assert spec["solver"]["femPreconditioner"]=="mas" and sub==meta["settings"]["substeps"]
        for p in sorted((job/"input").glob("*.bin")):
            group = str(item["grab"]) if p.name=="strengths.bin" else str(item["gapMm"]) if p.name=="motion.bin" else "all"
            key = p.name+"/"+group
            h = stamp(p)
            assert inputs.setdefault(key,h)==h,(name,key)
        folder = out/name
        folder.mkdir()
        print(name,item["gapMm"],item["phase"],flush=True)
        goal = expected(item,meta)
        data, targets, error = arrays(meta,job,doc,goal)
        problem = failure(meta,item,job,doc,review)
        stats, rows = summary(meta,job,doc,item,problem)
        stats["trajectoryErrorMm"] = error
        if problem and "step" in problem:
            problem["scheduledMm"] = float(goal[problem["step"]])
        gap = str(item["gapMm"])
        if gap not in schedules:
            schedules[gap] = dict(folder=name, pairs=scheduled(data,sub,goal,folder,probe,meta,True))
        xyz = measured(meta,job,doc,data,targets,rows,stats,item,folder,probe,goal,review)
        report["rows"].append(stats)
        if i%2:
            delta = np.linalg.norm(xyz[:21].astype(float)-previous[:21],axis=2)
            report["comparisons"].append(dict(gapMm=item["gapMm"], beforeMm=float(delta.max()*1000)))
            assert delta.max()<.001
        previous = xyz
        print("checked",stats["self"],stats["layers"]["changed"],flush=True)
    report.update(inputs=inputs,schedules=schedules)
    assert inputs["strengths.bin/True"] != inputs["strengths.bin/False"]
    assert stamp(probe)==report["probe"] and stamp(review)==report["review"] and stamp(file)==digest
    print(out.name,save(out/"study.json",report),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("digest")
    parser.add_argument("probe",type=Path)
    parser.add_argument("review",type=Path)
    run(**vars(parser.parse_args()))
