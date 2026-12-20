"""Frame windows on immutable geometry, with optional point-to-body observations."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from sleeve_drape import load, masks, import_bytes, Pattern, distances


def ranges(numbers):
    """Inclusive intervals. Do not silently fill a failed or unobserved gap."""
    result = []
    for k in numbers:
        if not result or result[-1][1]+1 != k:
            result.append([k,k])
        else:
            result[-1][1] = k
    return result


def face_motion(triangles,previous,current):
    def axes(frame):
        tri = frame[triangles].astype(float)
        n = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        lengths = np.linalg.norm(n,axis=1)
        if not np.isfinite(lengths).all() or np.min(lengths)<=0:
            raise ValueError("Invalid triangle in displacement event")
        return n/lengths[:,None]
    x,y = axes(previous),axes(current)
    return np.rad2deg(np.arctan2(np.linalg.norm(np.cross(x,y),axis=1),np.sum(x*y,axis=1)))


def changing_face(previous,current,vertex,faces):
    incident = np.flatnonzero((faces==vertex).any(axis=1))
    assert len(incident)
    turns = face_motion(faces[incident],previous,current)
    index = int(np.argmax(turns))
    return dict(face=int(incident[index]),degrees=float(turns[index]))


def measure(xyz,faces,regions,start,width,near=None,cutoff=None,contact_frames=None):
    if width<=0 or start<0 or start+width>=len(xyz):
        raise ValueError("A complete fixed-pose window is required")
    if not {"global","elbow"}.issubset(regions):
        raise ValueError("Expected named global and elbow sets")
    moving,events = [],[]
    first = start+width
    windows = []
    mapping = {t:i for i,t in enumerate(contact_frames or [])}
    if near is not None:
        assert cutoff>0 and len(mapping)==len(near) and len(contact_frames)==len(near)
    for t in range(start+1,len(xyz)):
        a,b = xyz[t-1],xyz[t]
        move = distances(a,b)
        if not np.isfinite(move).all():
            raise ValueError("Non-finite position stream")
        drift = distances(b,xyz[t-width]) if t>=first else None
        contact_now = near[mapping[t]]*1000<=cutoff*1000 if near is not None and t in mapping else None
        def switches(other):
            if contact_now is not None and other in mapping:
                return contact_now^(near[mapping[other]]*1000<=cutoff*1000)
            return None
        changed,net = switches(t-1),switches(t-width)
        frame = {}
        for label,index in regions.items():
            arr = move[index]
            peak = int(arr.argmax())
            k = int(index[peak])
            record = dict(peak=float(arr[peak]),vertex=k,p95=float(np.percentile(arr,95)))
            if drift is not None:
                record["drift"] = float(np.percentile(drift[index],95))
            if contact_now is not None:
                record["count"] = int(contact_now[index].sum())
            if changed is not None:
                record["flips"] = int(changed[index].sum())
            if net is not None:
                record["net"] = int(net[index].sum())
            frame[label] = record
        moving.append(frame)
        if frame["global"]["peak"]>1.:
            rec = frame["global"]
            event = changing_face(a,b,rec["vertex"],faces)
            events.append(dict(frame=t,above1mm=int((move>1.).sum()),**rec,**event))
        if t<first:
            continue
        report = {}
        for label,index in regions.items():
            band = [r[label] for r in moving[-width:]]
            p = max(r["p95"] for r in band)
            worst = max(band,key=lambda r:r["peak"])
            peak = worst["peak"]
            change = band[-1]["drift"]
            entry = dict(p95=p,peak=peak,drift=change,vertex=worst["vertex"],
                         motionOK=p<=.2 and peak<=1. and change<=1.)
            if all("flips" in r for r in band):
                c = [r["count"] for r in band]
                c.append(int((near[mapping[t-width],index]*1000<=cutoff*1000).sum()))
                entry.update(nearMin=min(c),nearMax=max(c),
                             switchMaxPct=100*max(r["flips"] for r in band)/len(index),
                             contactNetPct=100*band[-1]["net"]/len(index))
            report[label] = entry
        windows.append(dict(end=t,regions=report,motionOK=all(report[k]["motionOK"] for k in ("global","elbow"))))
    return moving,windows,events

def describe(windows,events,width):
    last = windows[-1]["end"]
    intervals = ranges([w["end"] for w in windows if w["motionOK"]])
    all_zones = ranges([w["end"] for w in windows if all(s["motionOK"] for s in w["regions"].values())])
    completed = [i[1] for i in intervals if i[1]<last]
    returned = [e for e in events if completed and e["frame"]>completed[0]]
    return dict(passIntervals=intervals,allZoneIntervals=all_zones,
                finalPass=windows[-1]["motionOK"],
                consecutiveWindows=bool(intervals and intervals[-1][1]==last and intervals[-1][0]<=last-width),
                allZonesAtEnd=bool(all_zones and all_zones[-1][-1]==last),
                firstReturn=returned[0] if returned else None,
                worstEvent=max(events,key=lambda e:e["peak"]) if events else None)


def test():
    x = np.zeros((65,32,3),float)
    x[:,1,0] = .022
    x[:,2,1] = .02
    faces = np.array([[0,1,2]])
    zones = {"global":np.arange(32),"elbow":np.arange(1,4)}
    body = np.full((65,32),.02)
    body[38:,2] = .001
    x[31:,0,2] += .003
    frames,w,e = measure(x,faces,zones,0,12,body,.0015,list(range(65)))
    d = describe(w,e,12)
    assert d["passIntervals"]==[[12,30],[43,64]]
    assert d["consecutiveWindows"] and d["firstReturn"]["frame"]==31
    assert len(e)==1 and e[0]["vertex"]==0 and e[0]["face"]==0 and e[0]["degrees"]>1
    assert frames[37]["elbow"]["flips"]==1
    assert w[38-12]["regions"]["elbow"]["nearMax"]==1
    drift = x + np.arange(65)[:,None,None]*np.array([0.,.00013,0.])
    _,w,e = measure(drift,faces,zones,0,12)
    assert not describe(w,e,12)["passIntervals"]
    assert abs(w[-1]["regions"]["global"]["drift"]-1.56)<1e-8
    print("Synthetic late-event and drift checks passed")


def analyze(base,pose,metrics,width):
    info = load(base/"solve.json")
    take = info["versions"][pose]
    directory = base/pose/metrics
    reference = load(directory/"measure.json")
    assert take["verified"] and reference["job"]==take["job"]
    assert reference["id"]==base.name and reference["pose"]==pose
    job = base.parents[1]/"cache"/"pyrrha"/take["job"]
    spec = load(job/"job.json")
    result = load(job/"result.json")
    assert spec["inputHash"]==take["reopenedHash"]==result["inputHash"]
    assert take["outputHash"]==result["outputHash"] and result["startFrame"]==0
    options = info["settings"]
    xyz = import_bytes(job,result["positions"])
    tri = import_bytes(job,spec["triangles"])
    body = import_bytes(job,spec["motion"])
    begin = options["arrival"]
    assert all(np.array_equal(p,body[-1]) for p in body[begin*options["substeps"]:])
    assert sha256(xyz[0].tobytes()).hexdigest()==take["restHash"]
    pattern = Pattern(True)
    mesh = pattern.refine(options["segments"],options["minimum_mm"])[0]
    assert np.array_equal(tri,mesh.faces)
    zones = masks(pattern,mesh)
    contact_frames = reference["frames"]
    length = (len(contact_frames),xyz.shape[1])
    path = directory/"body-distance.f32"
    assert path.stat().st_size==length[0]*length[1]*4
    near = np.memmap(path,"<f4","r",shape=length)
    cfg = result["physics"]
    cutoff = cfg["colliders"][0]["radius"]+.5*cfg["material"]["thickness"]+.0005
    frames,windows,events = measure(xyz,tri,zones,begin,width,near,cutoff,contact_frames)
    description = describe(windows,events,width)
    if width==reference.get("width",12):
        assert reference["motionOK"]==description["finalPass"]
        for name,record in windows[-1]["regions"].items():
            old = reference["regions"][name]
            for new,prev in (("p95","moveP95Mm"),("peak","peakMm"),("drift","driftP95Mm"),
                             ("switchMaxPct","switchMaxPct"),("contactNetPct","contactNetPct")):
                assert abs(record[new]-old[prev])<1e-6,(name,new,record[new],old[prev])
    target = directory/("stability-"+uuid4().hex[:8])
    target.mkdir()
    result = dict(pose=pose,job=take["job"],arrival=begin,window=width,fps=result["fps"],
                  summary=description,events=events,windows=windows)
    with (target/"windows.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    with (target/"frames.csv").open("x",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame","region","p95_mm","peak_mm","vertex","drift_mm","near","flipped"])
        for t,frame in enumerate(frames,begin+1):
            for name,data in frame.items():
                writer.writerow([t,name,data["p95"],data["peak"],data["vertex"],
                                 data.get("drift"),data.get("count"),data.get("flips")])
    print(base.name,target.name,description["passIntervals"],"2 windows",description["consecutiveWindows"],
          "all areas",description["allZonesAtEnd"],"events",len(events))
    if events:
        print("Largest",description["worstEvent"],"Last",events[-1])
    return target


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base",type=Path,nargs="?")
    p.add_argument("pose",nargs="?")
    p.add_argument("metrics",nargs="?")
    p.add_argument("--width",type=int,default=12)
    args = p.parse_args()
    test()
    if args.base:
        analyze(**vars(args))
