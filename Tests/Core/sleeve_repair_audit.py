"""Independent sample, shape, trajectory and distance audit for the substep trial."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from sleeve_catalog import require
from sleeve_clip import Clip, TIMES
from sleeve_fit import normals
from sleeve_kinematics import checked
from sleeve_selection import write
from sleeve_target import relative, sha
from sleeve_verify import distance, self_distance
from sleeve_witness import examine


def validate(doc, entries, proof, pin):
    require(doc["accepted"] and doc["manifestSha256"] == proof["proof"]["manifestSha256"]
            and doc["inputHash"] == pin["source"]["inputHash"] and doc["id"] == pin["id"]
            and doc["outputHash"] == pin["source"]["outputHash"] and doc["thresholdMm"] == 1.
            and doc["start"] == TIMES[0] and doc["end"] == TIMES[-1] and doc["substeps"] == 8
            and doc["capMm"] <= 1.5, "Incompatible repair source")
    require([r["step"] for r in entries] == list(range(8*TIMES[0]+1, 8*TIMES[-1]+1)), "Missing substeps")
    for r in entries:
        require(not r.get("failure") and r["step"] == 8*r["frame"]+r["substep"] and
                all(r["repaired"][k]["lowerMm"] >= 1. and r["repaired"][k]["state"] == "safe"
                    for k in ("body", "self")), "Unverified interval")


def lengths(x, edges):
    return np.linalg.norm(x[edges[:,0]]-x[edges[:,1]], axis=1)


def stats(x):
    value = np.linalg.norm(x, axis=-1)*1000
    at, vertex = np.unravel_index(value.argmax(), value.shape)
    return dict(maximum=float(value.max()), vertex=int(vertex), interval=int(at),
                percentile=float(np.percentile(value, 95)), affected=int((value>1.e-5).sum()))


def temporal(x, offset):
    item = {}
    for name, n in (("position",0), ("step",1), ("second",2)):
        for label, start in (("whole",0), ("hold",8*(72-TIMES[0])), ("tail",8*(120-TIMES[0]))):
            key = label+"-"+name
            values = np.diff(x[start:], n=n, axis=0)
            m = item[key] = stats(values)
            m["frame"] = (m.pop("interval")+offset+start+n)/8
            m["peakP95"] = float(np.percentile(np.linalg.norm(values, axis=-1)*1000, 95, axis=1).max())
    return item


def check_motion(clip, track, raw, poses, points):
    faces, rest = clip.snapshot.lf, clip.snapshot.low.astype(float)
    body = clip.model.rig.body.faces
    edges = np.unique(np.sort(np.c_[faces.ravel(), np.roll(faces,-1,axis=1).ravel()], axis=1), axis=0)
    original = lengths(rest, edges)
    first = TIMES[0]*8
    for frame in TIMES:
        require(np.array_equal(track[8*frame-first], poses["fit"][frame]), "Changed integer key")
    base = np.empty_like(track)
    linear = np.empty_like(track)
    base[0], linear[0] = poses["skin"][TIMES[0]], poses["fit"][TIMES[0]]
    for i,row in enumerate(points,1):
        t, j = row["frame"], row["substep"]
        def interp(key):
            return ((1-j/8)*poses[key][t]+(j/8)*poses[key][t+1]).astype("<f4")
        x, y = interp("skin"), interp("fit")
        base[i],linear[i] = x,y
        require(sha(x.tobytes()) == row["baseSha256"] and sha(y.tobytes()) == row["linear"]["sha256"]
                and sha(raw[i].tobytes()) == row["repaired"]["sha256"]
                and sha(clip.body[first+i].tobytes()) == row["targetSha256"], "Wrong sample")
        difference = np.linalg.norm(track[i]-linear[i], axis=1)
        require(abs(float(difference.max())*1000-row["repaired"]["mm"]) < 1.e-7 and
                difference.max() <= .0015 and int(np.count_nonzero(difference)) ==
                row.get("adjust",{}).get("changed",0), "Inconsistent change")

    def sample(i):
        step = first+i
        x, y = base[i], track[i]
        a, b = normals(x,faces), normals(y,faces)
        scale = np.linalg.norm(normals(rest,faces), axis=1)/np.linalg.norm(a, axis=1)
        area = np.sum(a*b, axis=1)/np.sum(a*a, axis=1)
        start, final = lengths(x,edges), lengths(y,edges)
        lo = np.maximum(.45*np.minimum(original,start),.995*np.minimum(.40*original,start))
        hi = np.maximum(1.20*original,1.01*start)
        movement = float(np.linalg.norm(y-x, axis=1).max())*1000
        require((area >= np.maximum(.20,np.minimum(.90,.21*scale))).all() and
                (final >= lo).all() and (final <= hi).all() and movement <= 120., "Shape limit "+str(step))
        own = self_distance(y,faces)
        outside = distance(y[faces],clip.body[step][body].astype(float))
        require(min(own[0],outside[0]) >= .001, "Contact at "+str(step))
        def pair(v):
            return [float(v[0])*1000,int(v[1]),int(v[2])]
        if i:
            row = points[i-1]
            compare = row["adjust"]["limits"] if "adjust" in row else row["linear"]["limits"]
            require(max(abs(own[0]*1000-compare["self"]), abs(outside[0]*1000-compare["body"])) < 1.e-6,
                    "Different discrete clearance")
        return dict(step=step, own=pair(own), body=pair(outside), area=float(area.min()),
                    movement=movement, lowSlackMm=float((final-lo).min())*1000,
                    highSlackMm=float((hi-final).min())*1000)
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(sample, range(len(track))))
    witnesses = []
    for category in ("body","self"):
        for row in sorted(points, key=lambda v:v["repaired"][category]["lowerMm"])[:8]:
            result = row["repaired"][category]
            hit, step = result["sample"], row["step"]-1
            i, t = step-first, hit["u"]
            y = (1-t)*track[i]+t*track[i+1]
            x = (1-t)*clip.body[step].astype(float)+t*clip.body[step+1].astype(float)
            v = self_distance(y,faces) if category=="self" else distance(y[faces],x[body])
            require(v[0]*1000 >= result["lowerMm"]-1.e-7 and abs(v[0]*1000-hit["mm"]) < .000101,
                    "Independent witness outside bounds")
            witnesses.append(dict(kind=category, frame=(step+t)/8, lowerMm=result["lowerMm"],
                                  mm=float(v[0])*1000, first=int(v[1]), second=int(v[2])))
    return rows, witnesses, dict(linear=temporal(linear, first), fit=temporal(track, first),
                                 added=temporal(track-linear, first))


def run(validation, expected, standard, digest, fine, stamp):
    start = perf_counter()
    proof = json.loads(checked(validation, expected))
    project = validation.resolve().parents[2]
    study = json.loads(checked(project/proof["study"], proof["studySha256"]))
    clip = Clip(project/study["clip"], study["clipSha256"], project/study["freeze"], study["freezeSha256"])
    doc, poses = examine(project, proof, clip, study)
    one, two = json.loads(checked(standard, digest)), json.loads(checked(fine, stamp))
    for run in [one,two]:
        validate(run, run["intervals"], proof, doc)
    require(two["toleranceMm"] < one["toleranceMm"] and one["cushionMm"] == two["cushionMm"],
            "Expected a tighter independent replay")
    data = (fine.parent/"samples.f32").read_bytes()
    require(data == (standard.parent/"samples.f32").read_bytes(), "Recomputed points differ")
    raw = np.frombuffer(data,"<f4").reshape(len(two["intervals"])+1, -1, 3)
    samples, examples, time = check_motion(clip, raw.astype(float), raw, poses, two["intervals"])
    dest = project/"data"/("sleeve-repair-"+uuid4().hex[:8])
    dest.mkdir()
    summary = dict(version=1, validation=relative(project, validation), validationSha256=expected,
                   first=relative(project,standard), firstSha256=digest, fine=relative(project,fine),
                   fineSha256=stamp, pointsSha256=sha(data), completed=True, frames=samples,
                   witnesses=examples, change=time, seconds=perf_counter()-start)
    print(dest.name, write(dest/"checked.json",summary), summary["seconds"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for k in ("validation","expected","standard","digest","fine","stamp"):
        parser.add_argument(k,type=Path if k in ("validation","standard","fine") else str)
    run(**vars(parser.parse_args()))
