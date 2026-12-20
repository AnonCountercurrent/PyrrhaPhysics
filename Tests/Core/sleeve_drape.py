"""Validate settling, drape, sleeve tracking and contact on complete physical takes."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
from uuid import uuid4

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Maya"))
from sleeve_pattern import Pattern, ELBOW


def load(path):
    return json.loads(path.read_bytes())


def import_bytes(job,field):
    path = job/field["path"]
    assert path.stat().st_size == field["bytes"]
    return np.memmap(path,{"float32":"<f4","uint32":"<u4"}[field["type"]],"r",shape=tuple(field["shape"]))


def read_rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def distances(a,b):
    return np.linalg.norm(a.astype(np.float64)-b,axis=-1)*1000


def masks(pattern,mesh):
    left = [float(side==1) for side,s,i in pattern.tags]
    elbow = [float(side==1 and abs(s-ELBOW)<=9) for side,s,i in pattern.tags]
    belt = [float(side==0 and s<=2) for side,s,i in pattern.tags]
    neck = [float(v in pattern.collar) for v in range(mesh.size)]
    cuff = [float(side==1 and s>=55) for side,s,i in pattern.tags]
    regions = dict(elbow=elbow,cuff=cuff,collar=neck,hem=belt,left=left)
    result = {k:np.flatnonzero(np.array(mesh.scalars(v))>=.5) for k,v in regions.items()}
    result["global"] = np.arange(len(mesh.parents))
    return result


def steps(job,end,substeps):
    data = read_rows(job/"steps.csv")
    contact = read_rows(job/"contact.csv")
    drives = read_rows(job/"drives.csv")
    for rows in (data,contact,drives):
        assert [int(r["step"]) for r in rows] == list(range(1,1+substeps*end))
    def column(table,key):
        a = np.array([float(row[key]) for row in table])
        assert np.isfinite(a).all()
        return a
    def stats(table,key,upper=True):
        v = column(table,key)
        i = int(v.argmax() if upper else v.argmin())
        return dict(mm=1000*float(v[i]),frame=(i+1)/substeps,step=i+1)
    target = stats(contact,"target_margin_m",False)
    proxy = stats(contact,"proxy_margin_m",False)
    tracking = stats(contact,"tracking_m")
    assert min(target["mm"],proxy["mm"])>=0. and tracking["mm"]<=.5000001
    return dict(advanceSeconds=float(column(data,"seconds").sum()),
                peakIterations=int(column(data,"iterations").max()),
                target=target,proxy=proxy,tracking=tracking,drive=stats(drives,"max_error_m"),
                rmsDrive=stats(drives,"weighted_rms_m"))


def drape(folder,probe,paths,xyz,triangles,body,body_faces,job,substeps,required_mm,threads):
    binary = paths/"geometry.bin"
    contact = paths/"geometry.csv"
    near = paths/"body-distance.f32"
    with binary.open("xb") as f:
        f.write(struct.pack("<II",1,len(folder)))
        for stream,faces in ((xyz,triangles),(body,body_faces)):
            f.write(struct.pack("<II",stream.shape[1],len(faces)))
            faces.tofile(f)
        for frame in folder:
            xyz[frame].tofile(f)
            body[frame*substeps].tofile(f)
    subprocess.run([str(probe),str(binary),str(contact),str(near),str(threads)],check=True)
    rows = read_rows(contact)
    reference = read_rows(job/"contact.csv")
    assert len(rows)==len(folder)
    for frame,row in zip(folder,rows):
        if frame:
            match = reference[frame*substeps-1]
            assert abs(float(row["gap_mm"])-required_mm-float(match["target_margin_m"])*1000)<1e-7
    mask = np.memmap(near,"<f4","r",shape=(len(folder),xyz.shape[1]))
    raw = {}
    for key in ("body_mm","garment_mm","gap_mm"):
        values = np.array([float(row[key]) for row in rows])
        assert np.isfinite(values).all()
        i = int(values.argmin())
        raw[key] = dict(mm=float(values[i]),frame=folder[i],witness=rows[i],zero=int((values<1e-6).sum()))
    return raw,mask


def progress(xyz,idx,start,width,fps,near,offsets,cutoff_mm):
    end = start+width
    x = xyz[start:end+1,idx]
    move = distances(x[1:],x[:-1])
    p95 = np.percentile(move,95,axis=1)
    change = distances(x[-1],x[0])
    window = [offsets[t] for t in range(start,end+1)]
    contact = near[window][:,idx]*1000 <= cutoff_mm
    count = contact.sum(axis=1)
    flips = (contact[1:]^contact[:-1]).sum(axis=1)
    drift = float(np.percentile(change,95))
    return dict(vertices=int(len(idx)),moveP95Mm=float(p95.max()),peakMm=float(move.max()),
                speedP95MmSec=float(p95.max()*fps),driftP95Mm=drift,
                motionOK=bool(p95.max()<=.2 and move.max()<=1. and drift<=1.),
                contactMin=int(count.min()),contactMax=int(count.max()),
                contactLast=int(count[-1]),switchMaxPct=float(flips.max()*100/len(idx)),
                contactNetPct=float(100*(contact[-1]^contact[0]).mean()))

def analyze(base,pose,probe,stride=1,width=12,threads=4):
    meta = load(base/"solve.json")
    info = meta["versions"][pose]
    assert info["verified"]
    options = meta["settings"]
    job = base.parents[1]/"cache"/"pyrrha"/info["job"]
    spec = load(job/"job.json")
    output = load(job/"result.json")
    assert info["reopenedHash"]==spec["inputHash"]==output["inputHash"]
    assert output["outputHash"]==info["outputHash"] and output["startFrame"]==0
    xyz = import_bytes(job,output["positions"])
    body = import_bytes(job,spec["motion"])
    tri = import_bytes(job,spec["triangles"])
    rest = import_bytes(job,spec["samples"])
    assert hashlib.sha256(xyz[0].tobytes()).hexdigest()==info["restHash"]
    assert np.array_equal(xyz[0],rest[0]) and np.isfinite(xyz).all()
    end = output["endFrame"]
    fps = output["fps"]
    physical = output["physics"]
    substeps = physical["substeps"]
    assert len(xyz)==end+1 and len(body)==end*substeps+1
    pattern = Pattern(True)
    mesh = pattern.refine(options["segments"],options["minimum_mm"])[0]
    regions = masks(pattern,mesh)
    assert np.array_equal(tri,mesh.faces)
    assert len(physical["colliders"])==1
    body_faces = import_bytes(job,spec["colliderTriangles"])
    job_steps = steps(job,end,substeps)
    required = 1000*(physical["colliders"][0]["radius"]+.5*physical["material"]["thickness"])
    folder = base/pose/("metrics-"+uuid4().hex[:8])
    folder.mkdir()
    final = end-width
    frames = sorted(set(range(0,end+1,stride))|set(range(final,end+1))|
                    {options["start"],options["arrival"]})
    assert final >= options["arrival"] and np.array_equal(body[-1],body[substeps*final])
    sampled,near = drape(frames,probe,folder,xyz,tri,body,body_faces,job,substeps,required,threads)
    offsets = {frame:index for index,frame in enumerate(frames)}
    details = dict(id=meta["id"],pose=pose,job=info["job"],folder=folder.name,
                   vertices=xyz.shape[1],frames=frames,width=width,substeps=job_steps,geometry=sampled,regions={})
    by_frame = {"frame":list(range(1,end+1))}
    for name,index in regions.items():
        stats = progress(xyz,index,final,width,fps,near,offsets,required+.5)
        change = []
        for a,b in zip(xyz,xyz[1:]):
            change.append(float(np.percentile(distances(a[index],b[index]),95)))
        by_frame[name] = change
        counts = np.count_nonzero(near[:,index]*1000 <= required+.5,axis=1)
        stats["firstContact"] = next((f for f,c in zip(frames,counts) if c>0),None)
        stats["peakContact"] = int(counts.max())
        stats["motionMeanP95Mm"] = float(np.mean(change[-width:]))
        stats["peakP95Mm"] = max(change)
        details["regions"][name] = stats
    with (folder/"motion.csv").open("x",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(list(by_frame))
        writer.writerows(zip(*by_frame.values()))
    left = np.array(pattern.rings[1][-1])
    neck = np.array(pattern.collar)
    for name,index in (("leftEnd",left),("neck",neck)):
        delta = distances(xyz[:,index],rest[:,index])
        details[name] = dict(maxMm=float(delta.max()),p95Mm=float(np.percentile(delta[-1],95)),
                             medianMm=float(np.median(delta[-1])),meanMaxMm=float(delta.mean(axis=1).max()))
    gates = ("global","elbow")
    details["motionOK"] = all(details["regions"][k]["motionOK"] for k in gates)
    details["noCrossing"] = all(x["zero"]==0 for x in sampled.values())
    with (folder/"measure.json").open("x",encoding="utf-8") as stream:
        json.dump(details,stream,indent=2)
    print(folder.name,pose,"motion",details["motionOK"],"contact",details["noCrossing"])
    print("gap mm",*(round(s["mm"],5) for s in sampled.values()))
    print("tracking",job_steps["tracking"],"sleeve",details["leftEnd"])
    for k,reg in details["regions"].items():
        print(k,*(round(reg[f],4) for f in ("moveP95Mm","peakMm","driftP95Mm",
                                          "contactMin","contactMax","switchMaxPct")))
    return details


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base",type=Path)
    p.add_argument("pose")
    p.add_argument("probe",type=Path)
    p.add_argument("--stride",type=int,default=1)
    p.add_argument("--width",type=int,default=12)
    p.add_argument("--threads",type=int,choices=range(1,9),default=4)
    analyze(**vars(p.parse_args()))
