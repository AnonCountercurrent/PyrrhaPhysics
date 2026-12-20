"""Measure whole-frame divergence, repeatability and left-grab recapture in the fast squeeze."""
import argparse
from itertools import combinations
from pathlib import Path
from uuid import uuid4

import numpy as np

from lift_compare import directory, extract
from pressure_study import import_bytes, load, read_rows, save, stamp
from speed_check import checksum, normalize, QUICK


PHASES = ((0,20),(20,25),(25,60),(60,66),(66,80),(80,85),(85,100),(100,120))
STEPS = (6,12,24)
WIDTHS = (2.5,4.)


def norm(a):
    return np.linalg.norm(a,axis=-1)


def areas(points,faces):
    a,b,c = np.moveaxis(points[faces],1,0)
    weights = norm(np.cross(b-a,c-a))
    assert np.min(weights)>0
    mass = np.bincount(faces.ravel(),weights.repeat(3),minlength=len(points))
    assert np.min(mass)>0
    return mass/mass.sum()


def describe(a):
    return dict(peak=float(a.max()),rms=float(np.sqrt(np.mean(a*a))),p95=float(np.percentile(a,95)))


def onset(delta):
    result = {}
    for limit in (1,5,10):
        hit = np.flatnonzero(delta.max(axis=1)>limit)
        result[str(limit)] = int(hit[0]) if len(hit) else None
    return result


def compare(a,b,groups):
    last = min(len(a),len(b))-1
    diff = b[:last+1]-a[:last+1]
    mm = norm(diff)
    velocity = norm(30*np.diff(diff,axis=0))
    center = norm(np.einsum("fvc,v->fc",diff,groups["area"]))
    frames = []
    for i,row in enumerate(mm):
        frames.append(dict(frame=i,mm=describe(row),vertex=int(row.argmax()),centerMm=float(center[i]),
                           grip=describe(row[groups["grip"]]),core=describe(row[groups["core"]]),
                           rest=describe(row[groups["rest"]]),mmS=describe(velocity[i-1]) if i else None))
    phases = {}
    for start,end in PHASES+((0,60),(0,120)):
        if last<=start:
            continue
        stop = min(last,end)
        rows = mm[start:stop+1]
        frame,v = np.unravel_index(rows.argmax(),rows.shape)
        phases[str(start)+"-"+str(end)] = dict(first=start,last=stop,mm=describe(rows),frame=int(frame+start),
                vertex=int(v),centerMm=describe(center[start:stop+1]),mmS=describe(velocity[start:stop]),
                **{k:describe(rows[:,groups[k]]) for k in ("grip","core","rest")})
    return dict(last=last,frames=frames,phases=phases,
                first=dict(all=onset(mm),**{k:onset(mm[:,groups[k]]) for k in ("grip","core","rest")}))


def common(book,key,value):
    digest = checksum(value)
    assert book.setdefault(key,digest)==digest,key


def match(job,doc,meta,row,variant,book,groups):
    sub = doc["physics"]["substeps"]
    assert sub==meta["settings"]["substeps"] and sub in STEPS and doc["jobId"]==job.name
    streams = doc["driveStreams"]
    targets = import_bytes(job,streams["targets"])
    strength = import_bytes(job,streams["strengths"])
    indices = import_bytes(job,streams["indices"])
    weights = import_bytes(job,streams["weights"])
    motion = import_bytes(job,doc["motion"])
    faces = import_bytes(job,doc["triangles"])
    samples = import_bytes(job,doc["samples"])
    for key,val in (("faces",faces),("samples",samples),("indices",indices),("weights",weights),
                    ("colliders",import_bytes(job,doc["colliderTriangles"]))):
        common(book,key,val)
    drives = doc["physics"]["drives"]
    left, = (i for i,d in enumerate(drives) if d["id"]==meta["grip"])
    lengths = [d["pointCount"] for d in drives]
    assert lengths[left]==9 and drives[left]["bindFrame"]==20 and drives[left]["kind"]=="grab"
    mask = np.repeat(np.arange(len(drives))==left,lengths)
    ids = indices[mask].astype(int)
    w = weights[mask].astype(float)
    assert len(set(ids))==9 and min(w)>0 and list(ids[w==1])==[42,43]
    if not groups:
        groups.update(area=areas(samples[0].astype(float),faces),grip=ids,core=ids[w==1],
                      rest=np.setdiff1d(np.arange(doc["vertexCount"]),ids))
    assert not strength[:20*sub+1,left].any() and not strength[85*sub:,left].any()
    assert strength[:,left].max()==int(row["grab"])
    for rate in STEPS:
        if rate>sub:
            continue
        t = slice(None,None,sub//rate)
        key = str(rate)
        common(book,"other/"+key,targets[t][:,~mask])
        common(book,"strength/"+key+"/"+str(row["grab"]),strength[t])
        common(book,"before/"+key,motion[t][:60*rate+1])
        common(book,"motion/"+key+"/"+str(row["gapMm"]),motion[t])
        group = "original" if variant not in ("new","again") else "new/{}/{}".format(sub,row["gapMm"])
        common(book,"left/"+key+"/"+group,targets[t][:,mask])
    return targets[::sub,mask].astype(float)*1000,w,strength[::sub,left].copy()


def sample(path,job,meta,row,xyz,goals,weights,strength,groups):
    sections = load(path/row["name"]/"section.json")
    count = len(xyz)
    assert len(sections)==count
    sub = meta["settings"]["substeps"]
    ids = groups["grip"]
    drift = norm(xyz[:,ids]-goals[:count])
    rms = np.sqrt(np.average(drift**2,axis=1,weights=weights))
    points = np.einsum("fvc,v->fc",xyz,groups["area"])
    table = read_rows(job/"contact.csv")
    names = [meta["colliders"][c["id"]] for c in load(job/"job.json")["physics"]["colliders"]]
    assert len(names)==3
    view = []
    for f,section in enumerate(sections):
        assert section["frame"]==f and section["rays"][0]["xMm"]==0
        contacts = {}
        if f:
            for j,name in enumerate(names):
                record = table[3*(f*sub-1)+j]
                assert int(record["step"])==f*sub and int(record["collider"])==j
                contacts[name] = [1000*float(record[t]) for t in ("target_margin_m","proxy_margin_m","tracking_m")]
        view.append(dict(frame=f,contactMm=contacts,centerMm=points[f].tolist(),
                         centerSigns=section["rays"][0]["normalSigns"],
                         changed=sum(r["normalSigns"]!=[1] for r in section["rays"]),
                         strength=float(strength[f]),gripMm=drift[f].tolist(),coreMm=float(drift[f,weights==1].max()),
                         weightedMm=float(rms[f]),peakMm=float(drift[f].max())))
    return view


def label(kind,n,g,on):
    return "{}/{}/{}/{}".format(kind,n,g,"lift" if on else "free")


def run(speed,sha,batches):
    if not __debug__:
        raise RuntimeError("Assertions required")
    root = speed.resolve().parents[1]
    assert root.name=="data" and (root.parent/"workspace.mel").is_file()
    assert speed.name=="speed.json" and stamp(speed)==sha
    old = load(speed)
    originals = [(root/item["study"]/"study.json",item["sha256"]) for item in old["batches"]
                 if tuple(item["settings"]["phases"])==QUICK]
    assert len(originals)==3
    cases,positions,goals,groups,book,studies = {},{},{},{},{},[]
    base = canonical = None
    for index,(file,digest) in enumerate(originals+batches):
        file = Path(file).resolve()
        folder = directory(file.parent,root,"lift-study-[0-9a-f]{8}")
        assert file.name=="study.json" and stamp(file)==digest
        study = load(file)
        path = directory(root/study["source"],root,"PressureLift_[0-9a-f]{12}")/"lift.json"
        assert stamp(path)==study["sha256"]
        meta = load(path)
        settings = meta["settings"]
        variant = "base" if index<3 else ("new" if "rebound" in meta else "repeat")
        if variant=="new" and any(x["settings"]==settings for x in studies):
            variant = "again"
        assert ("rebind" in settings)==(variant in ("new","again"))
        assert meta["id"]==study["source"] and settings==study["settings"]
        sub = settings["substeps"]
        assert tuple(settings["phases"])==QUICK and settings["strength"]==256000.
        if base is None:
            base = meta
            bound,token = settings["bound"]
            assert stamp(root/bound/"lift.json")==token
            assert stamp(root.parent/"scenes"/bound/"Bound.mb")==meta["sourceBoundSha256"]
        for key in ("binding","colliders","topologyHash","sourceBoundSha256","workerSha256","axis",
                    "originCm","grip","other","armXCm","vertices","clothId"):
            assert meta[key]==base[key]
        for key in ("segments","palm_strength","bound","retime"):
            assert settings[key]==base["settings"][key]
        assert len(meta["versions"])==len(study["rows"])
        assert stamp(root.parent/"scenes"/meta["id"]/"Bound.mb")==meta["boundSha256"]
        studies.append(dict(study=folder.name,sha256=digest,source=meta["id"],receipt=study["sha256"],
                            variant=variant,settings=settings,review=study["review"],probe=study["probe"]))
        for item,row in zip(meta["versions"],study["rows"]):
            gap,on = row["gapMm"],row["grab"]
            if gap not in WIDTHS:
                continue
            key = label(variant,sub,gap,on)
            assert key not in positions
            if index<3:
                assert row["job"]==old["cases"]["fast{}/{}/{}".format(sub,gap,on)]["job"]
            job = directory(root.parent/"cache"/"pyrrha"/row["job"],root.parent/"cache"/"pyrrha","[0-9a-f]{32}")
            case = extract(row,item,meta,job,folder)
            doc = load(job/"job.json")
            if canonical is None:
                canonical = normalize(doc)
            assert normalize(doc)==canonical
            target,w,s = match(job,doc,meta,row,variant,book,groups)
            src = job/"output"/("positions.bin" if row["phase"]=="complete" else "positions.tmp")
            assert stamp(src)==row["evidence"]["positions"]
            xyz = np.fromfile(src,"<f4").reshape(row["frames"],doc["vertexCount"],3).astype(float)*1000
            assert np.isfinite(xyz).all()
            common(book,"initial",xyz[0])
            case.update(source=meta["id"],evidence=row["evidence"],gripIds=groups["grip"].tolist(),
                        weights=w.tolist(),view=sample(folder,job,meta,row,xyz,target,w,s,groups))
            if variant in ("new","again"):
                ref = label("base",sub,gap,False)
                proof = meta["rebound"]
                assert proof["job"]==cases[ref]["job"] and proof["source"]==cases[ref]["source"]
                assert proof["row"]==cases[ref]["name"] and proof["frame"]==20
                assert proof["manifest"]==stamp(job.parent/proof["job"]/"result.json")
                assert [proof[k] for k in ("source","receipt","row")]==settings["rebind"]
                assert stamp(root/proof["source"]/"lift.json")==proof["receipt"]
                expected = positions[ref][20,groups["grip"]]
                assert norm(target[20]-expected).max()<.001
                delta = norm(target-goals[ref])
                measured = np.array([proof["grabMm"][str(i)] for i in groups["grip"]])
                assert np.max(abs(delta[20]-measured))<.001
                case.update(rebound=proof,goalChangeMm=describe(delta),bindingErrorMm=float(norm(target[20]-expected).max()))
            goals[key] = target
            cases[key],positions[key] = case,xyz
            print(key,case["phase"],flush=True)
    assert len(positions)==len(set(r["job"] for r in cases.values()))==30
    folder = root/("lift-timing-"+uuid4().hex[:8])
    folder.mkdir()
    pairs = {}
    def add(a,b):
        key = a+" vs "+b
        assert key not in pairs
        report = compare(positions[a],positions[b],groups)
        file = "pair-{:02d}.json".format(len(pairs))
        pairs[key] = dict(file=file,sha256=save(folder/file,dict(a=a,b=b,**report)),
                          last=report["last"],first=report["first"],phases=report["phases"])
    for on in (False,True):
        for n in STEPS:
            add(label("base",n,2.5,on),label("base",n,4.,on))
            add(label("base",n,2.5,on),label("repeat",n,2.5,on))
            if n>6:
                for gap in WIDTHS:
                    add(label("base",n,gap,on),label("new",n,gap,on))
                add(label("repeat",n,2.5,on),label("new",n,2.5,on))
                add(label("new",n,2.5,on),label("new",n,4.,on))
        for gap in WIDTHS:
            for a,b in combinations(STEPS,2):
                add(label("base",a,gap,on),label("base",b,gap,on))
                add(label("base" if a==6 else "new",a,gap,on),label("new",b,gap,on))
        for first,second in (("base","repeat"),("new","again"),("repeat","again")):
            add(label(first,12,4.,on),label(second,12,4.,on))
    for gap in WIDTHS:
        for sub in STEPS:
            for variant in (("base","new") if sub>6 else ("base",)):
                add(label(variant,sub,gap,False),label(variant,sub,gap,True))
    result = dict(schema=1,speed=speed.parent.name,sha256=sha,studies=studies,common=book,
                  cases=cases,pairs=pairs,worker=base["workerSha256"],
                  contactColumns=["targetMargin","proxyMargin","tracking"])
    print(folder.name,save(folder/"timing.json",result))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("speed",type=Path)
    parser.add_argument("sha")
    parser.add_argument("--batch",dest="batches",action="append",nargs=2,required=True)
    run(**vars(parser.parse_args()))
