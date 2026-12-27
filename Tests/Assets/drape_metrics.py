"""Audit published Meridian frames independently of Maya, in millimetres."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import struct

import numpy as np

from fold_marks import Marks


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(4*1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def csv_data(path):
    with path.open(newline="") as f:
        return [{k:float(v) for k,v in row.items()} for row in csv.DictReader(f)]


def csv_rows(path,rows):
    with path.open("x",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def length(x):
    return np.sqrt(np.einsum("...i,...i->...",x,x))


def regions(p):
    x,y,z = p.T
    u = np.abs(x)
    arm = u>169
    return {
        "collar":y>1580,
        "shoulders":(y>1460)&(y<1580)&(u>73),
        "chest":(y>=1350)&(y<1500)&(z>18)&(u<=164),
        "abdomen":(y>=1125)&(y<1350)&(z>20)&(u<145),
        "waist":(y<1125)&(u<158),
        "L_cuff":(x>165)&(y<1127),
        "R_cuff":(x<-165)&(y<1140),
        "L_elbow":(x>169)&(y>1142)&(y<1250)&(z>-21),
        "R_elbow":(x<-169)&(y>1155)&(y<1250)&(z>-32),
        "axilla":(u>136)&(u<212)&(y>1345)&(y<1417),
        "back":(z<-60)&(y>1125)&(y<1530)&(~arm)
    }


def physics(job,doc,points,faces):
    p = doc["physics"]
    a,b,c = points[faces.T]*.001
    twice = length(np.cross(b-a,c-a))
    mass = np.bincount(faces.ravel(),np.repeat(twice*p["material"]["arealDensity"]/6,3))
    free = np.ones(len(points),bool)
    free[p["fixedWorldVertices"]] = False
    if len(mass)!=len(points) or mass.min()<=0 or not free.any():
        raise ValueError("Unexpected mass or support mask")
    height = twice/np.maximum.reduce((length(b-a),length(c-b),length(a-c)))
    stats = dict(vertices=len(points),triangles=len(faces),free=int(free.sum()),
                 area_m2=float(twice.sum()/2),mass_kg=float(mass.sum()),
                 weight_N=float(-p["gravityY"]*mass.sum()),minAltitude_mm=float(1000*height.min()))
    if p.get("initialization") in ("sag-free-v1", "sag-free-v2"):
        fit = read(job/"sag-free.json")
        if (fit["inputHash"]!=doc["inputHash"] or fit["topologyHash"]!=doc["topologyHash"]
                or fit["stateHash"]!=sha(job/"sag-free.bin")
                or fit["edges"]*32!=(job/"sag-free.bin").stat().st_size
                or abs(fit["mass_kg"]-mass.sum())>1e-9):
            raise ValueError("Invalid equilibrium state")
        stats["fit"] = fit
    return mass,free,stats


def max_value(rows,field,absolute=False):
    worst = max(rows,key=lambda row:abs(row[field]) if absolute else row[field])
    return dict(value=worst[field],frame=worst["frame"])


def windows(rows,stream,vertices):
    out = []
    for offset in (24,12):
        end = len(rows)-1-offset+12
        start = end-12
        if start<0:
            continue
        data = rows[start+1:end+1]
        step = max(r["step_p95"] for r in data)
        peak = max(r["step_max"] for r in data)
        delta = stream[end].astype(float)-stream[start]
        span = float(np.percentile(length(delta[vertices])*1e3,95))
        out.append(dict(start=start,end=end,stepP95=step,stepMax=peak,spanP95=span,
                        settled=step<=.2 and peak<=1. and span<=1.))
    return out


def contacts(job,rows,doc,stats):
    h = doc["physics"]["substeps"]
    n = h*(len(rows)-1)
    report = csv_data(job/"contact.csv")
    objects = doc["physics"]["colliders"]
    if len(report)!=n*len(objects):
        raise ValueError("Incomplete substep contact audit")
    stats["colliders"] = []
    for i,body in enumerate(objects):
        r = [row for row in report if row["collider"]==i]
        if [d["step"] for d in r]!=list(range(1,n+1)):
            raise ValueError("Unordered contact audit")
        stats["colliders"].append(dict(index=i,vertices=body["vertexCount"],steps=n,
            maxTracking_mm=1e3*max(d["tracking_m"] for d in r),
            minTargetMargin_mm=1e3*min(d["target_margin_m"] for d in r),
            minProxyMargin_mm=1e3*min(d["proxy_margin_m"] for d in r)))
    steps = csv_data(job/"steps.csv")
    if [row["step"] for row in steps]!=list(range(1,n+1)):
        raise ValueError("Missing convergence records")
    stats["convergence"] = dict(steps=n,maxIterations=int(max(r["iterations"] for r in steps)),
        averageIterations=sum(r["iterations"] for r in steps)/n,
        advance_s=sum(r["seconds"] for r in steps))
    if "initialization" not in doc["physics"]:
        stats["firstStep"] = None
        stats["firstFrameSteps"] = None
        return
    early = csv_data(job/"startup.csv")
    if len(early)!=h:
        raise ValueError("Incomplete startup capture")
    stats["firstStep"] = early[0]
    stats["firstFrameSteps"] = dict(p95_mm=max(r["free_p95_m"]*1000 for r in early),
                                     peak_mm=max(r["free_max_m"]*1000 for r in early))


def audit(job,target,binary,count):
    dest = target/"self.csv"
    with dest.open("xb") as out:
        subprocess.run([str(binary),str(job/"input/triangles.bin"),str(job/"output/positions.bin"),
                        str(count),"6"],stdout=out,check=True)
    with dest.open(newline="") as f:
        rows = list(csv.DictReader(f))
    return dict(frames=len(rows),intersections=sum(bool(r["distance_if_within_range_m"])
                       and float(r["distance_if_within_range_m"])<=1e-9 for r in rows),
                initialNonAdjacentMin_mm=1e3*float(rows[0]["distance_if_within_range_m"]))


def run(job,target,binary=None):
    doc = read(job/"result.json")
    if doc["startFrame"]!=0 or doc["endFrame"]<1 or doc["backend"]!="uipc.cuda":
        raise ValueError("Expected a cold start at 0 with CUDA positions")
    raw = job/"input/triangles.bin"
    count = doc["vertexCount"]
    faces = np.fromfile(raw,"<u4").reshape(-1,3)
    if hashlib.sha256(struct.pack("<I",count)+raw.read_bytes()).hexdigest()!=doc["topologyHash"]:
        raise ValueError("Mismatched triangle file")
    positions = job/doc["positions"]["path"]
    data = np.memmap(positions,dtype="<f4",mode="r").reshape(-1,count,3)
    if len(data)!=doc["endFrame"]+1 or len(data)!=len(doc["frameHashes"]):
        raise ValueError("Unexpected frame count")
    with (job/"input/samples.bin").open("rb") as f:
        if data[0].tobytes()!=f.read(count*12):
            raise ValueError("Frame 0 was modified")
    target.mkdir(parents=True)
    rest = data[0].astype(float)*1000
    mass,free,stats = physics(job,doc,rest,faces)
    stats.update(job=job.name,frames=len(data),inputHash=doc["inputHash"],
                 topologyHash=doc["topologyHash"],restHash=doc["frameHashes"][0],
                 outputHash=doc["outputHash"])
    marks = Marks(rest,faces)
    marks.save(target)
    areas = {key:np.flatnonzero(mask&free) for key,mask in regions(rest).items()}
    if not all(len(v) for v in areas.values()):
        raise ValueError("No free samples in one test area")
    which = np.flatnonzero(free)
    rows,folds = [],[]
    last = rest
    digest = hashlib.sha256()
    for frame,points in enumerate(data):
        if hashlib.sha256(points).hexdigest()!=doc["frameHashes"][frame] or not np.isfinite(points).all():
            raise ValueError("Frame hash or value error at "+str(frame))
        digest.update(points)
        p = points.astype(float)*1000
        delta = p-rest
        dist = length(delta)
        peak = which[np.argmax(dist[free])]
        low = which[np.argmin(delta[free,1])]
        high = which[np.argmax(delta[free,1])]
        step = length(p[free]-last[free])
        row = dict(frame=frame,p95=float(np.percentile(dist[free],95)),peak=float(dist[peak]),
                   peakVertex=int(peak),massY=float(np.sum(mass*delta[:,1])/mass.sum()),
                   minY=float(delta[low,1]),minVertex=int(low),maxY=float(delta[high,1]),maxVertex=int(high),
                   step_p95=float(np.percentile(step,95)),step_max=float(step.max()))
        for key,ids in areas.items():
            row[key] = float(np.percentile(dist[ids],95))
        for side in ("L","R"):
            cuff = areas[side+"_cuff"]
            arm = np.array([.024 if side=="L" else -.024,-.995,.10])
            slip = np.einsum("ij,j->i",delta[cuff],arm/np.linalg.norm(arm))
            row[side+"_maxSlip"] = float(np.max(np.abs(slip)))
        rows.append(row)
        last = p
        height,ratio,travel,shift = marks.measure(p)
        for i,name in enumerate(marks.names):
            folds.append(dict(frame=frame,name=name,h0=marks.h0[i],h=height[i],
                diff=height[i]-marks.h0[i],ratio=ratio[i],travel=travel[i],shift=shift[i]))
    if digest.hexdigest()!=doc["outputHash"]:
        raise ValueError("Position stream checksum failed")
    csv_rows(target/"frames.csv",rows)
    csv_rows(target/"folds.csv",folds)
    stats["range"] = {key:max_value(rows,key,key=="massY")
        for key in ("p95","peak","massY","L_maxSlip","R_maxSlip",*areas)}
    stats["low"] = min(rows,key=lambda r:r["minY"])
    stats["high"] = max(rows,key=lambda r:r["maxY"])
    stats["worst"] = max(rows,key=lambda r:r["peak"])
    stats["first"] = rows[1]
    stats["last"] = rows[-1]
    stats["windows"] = windows(rows,data,which)
    stats["folds"] = dict(count=len(marks.names),large=int((marks.h0>=3).sum()),
        maxTravel=max(folds,key=lambda f:f["travel"]),maxPeakShift=max(folds,key=lambda f:f["shift"]),
        maxRatioError=max((r for r in folds if r["h0"]>=3),key=lambda r:abs(1-r["ratio"])),
        maxShallowError=max((r for r in folds if r["h0"]<3),key=lambda r:abs(r["diff"])))
    contacts(job,rows,doc,stats)
    physics_config = doc["physics"]
    stats["mode"] = physics_config.get("initialization","standard")
    if binary:
        stats["self"] = audit(job,target,binary,count)
    (target/"metrics.json").write_text(json.dumps(stats,indent=2),encoding="utf-8")
    print(json.dumps({k:stats[k] for k in ("range","windows","folds","firstFrameSteps")},indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job",type=Path)
    parser.add_argument("target",type=Path)
    parser.add_argument("--audit",type=Path)
    args = parser.parse_args()
    run(args.job,args.target,args.audit)
