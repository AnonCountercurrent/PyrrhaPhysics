"""Recheck temporal clearance witnesses and locate the largest local material changes."""
import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from pose_decode import angle
from sleeve_bank import masks
from sleeve_catalog import require
from sleeve_clip import Clip, TIMES
from sleeve_fit import observations, normals
from sleeve_kinematics import checked
from sleeve_rotation import unit
from sleeve_selection import write
from sleeve_target import relative, sha
from sleeve_verify import distance, self_distance


def examine(project, proof, clip, study):
    root = project/proof["package"]
    result = proof["proof"]
    doc = json.loads(checked(root/"clip.json", result["manifestSha256"]))
    require(result["accepted"] and result["verified"] and doc["id"] == result["id"] and
            doc["request"] == proof["request"] and doc["snapshotSha256"] == clip.source["sha256"]
            and doc["receiver"] == clip.snapshot.meta["receiver"] and
            doc["source"] == clip.snapshot.meta["source"], "Wrong fitted clip")
    points = {"fit": {}, "skin": {}}
    for name, file, field in (("fit", "points.bin", "fittedSha256"), ("skin", "original.bin", "originalSha256")):
        with (root/file).open("rb") as stream:
            for t, frame, record in zip(TIMES, doc["frames"], study["frames"]):
                data = stream.read(doc["bytesPerFrame"])
                require(frame["frame"] == t == record["frame"] and
                        sha(data) == frame[field] == record["hashes"][name], "Changed frame")
                points[name][t] = np.frombuffer(data, "<f4").astype(float).reshape(-1, 3)
            require(not stream.read(1), "Trailing points")
    return doc, points


def contact(clip, doc, points, runs):
    def check(shot, precision):
        require(shot["id"] == doc["id"] and shot["inputHash"] == doc["source"]["inputHash"]
                and shot["outputHash"] == doc["source"]["outputHash"] and
                (shot["start"], shot["end"], shot["substeps"]) == (24, 143, 8) and
                shot["thresholdMm"] == 1 and abs(shot["toleranceMm"]-precision) < 1.e-10,
                "Incompatible sweep")
        require([(r["frame"], r["substep"], r["step"]) for r in shot["intervals"]] ==
                [(t, j, t*8+j) for t in TIMES[:-1] for j in range(8)], "Substep gap")

    check(runs[0], .001)
    check(runs[1], .0001)
    logs = {}
    for name in points:
        logs[name] = {}
        for key in ("self", "body"):
            def index(shot):
                return [r[name][key]["state"] for r in shot["intervals"]]
            rows = runs[1]["intervals"]
            require(index(runs[0]) == index(runs[1]), "Unstable interval flags")
            fails = [r for r in rows if r[name][key]["state"] != "safe"]
            sample = lambda r: r[name][key]["sample"]
            worst = min((r for r in rows if sample(r)), key=lambda r: sample(r)["mm"])
            output = dict(states=dict(Counter(index(runs[1]))), count=len(fails),
                          frames=sorted({r["frame"] for r in fails}),
                          minLowerMm=min(r[name][key]["lowerMm"] for r in rows),
                          area=min((r[name][key]["area"], r["frame"], r["substep"], r[name][key]["areaFace"])
                                   for r in rows), maximumDepth=max(r[name][key]["depth"] for r in rows),
                          crosscheck=[])
            # Independently test all reported failures, plus the closest
            # observation, using a double precision centre/radius search.
            selected = fails if worst in fails else fails+[worst]
            for r in selected:
                t, j, step = r["frame"], r["substep"], r["step"]
                ref = sample(r)
                f, u = (j+ref["u"])/8., ref["u"]
                x = (1.-f)*points[name][t]+f*points[name][t+1]
                y = ((1.-u)*clip.body[step].astype(float)+u*clip.body[step+1].astype(float))
                low = clip.snapshot.lf
                pair = (self_distance(x, low) if key == "self" else
                        distance(x[low], y[clip.model.rig.body.faces]))
                mm = float(pair[0]*1000.)
                require(mm <= ref["mm"]+1.e-7 and mm+1.e-7 >= r[name][key]["lowerMm"],
                        "Inconsistent distance bracket")
                if r in fails:
                    require(mm < 1. and abs(mm-ref["mm"]) < .000101, "Unconfirmed contact")
                output["crosscheck"].append(dict(frame=t, substep=j, time=t+f, mm=mm, reported=ref,
                                                  faces=[int(pair[1]), int(pair[2])]))
            logs[name][key] = output
    return logs


def local(clip, doc, points, study):
    snap, pattern = clip.snapshot, clip.field.pattern
    mesh = pattern.refine(7)[0]
    transfer = observations(pattern, mesh, snap.high.astype(float))[0]
    zones = masks(pattern, mesh, snap, transfer)
    regions = ("whole", "elbow", "shoulder", "cuff", "hem")
    peaks, track = {}, {}
    for segment, first, last in (("move", 26, 73), ("hold", 74, 143), ("tail", 122, 143)):
        for field in ("step", "second"):
            for z in regions:
                candidates = [(r["change"]["fitError"][field][z]["maximum"], r["frame"],
                               r["change"]["fitError"][field][z]["vertex"]) for r in study["frames"]
                              if first <= r["frame"] <= last and z != "cuff"]
                if candidates:
                    peaks[segment+"-"+field+"-"+z] = max(candidates)
    frames = set([*range(52, 58), *range(72, 79), 141, 142, 143])
    for value, t, vertex in peaks.values():
        frames.update([t-2, t-1, t])
    # Measure all regions independently. Retain material locations, the
    # face support, local contact, normal turns and solver choices at peaks.
    intervals = [("move", 26, 73), ("hold", 74, 143), ("tail", 122, 143)]
    previous = {}
    zone_data = {}
    for t in TIMES:
        high = snap.at(t)[0]
        require(sha(high.astype("<f4").tobytes()) == doc["frames"][t-24]["sourceSha256"], "Wrong high")
        residual = transfer@points["fit"][t]-high
        if t-2 in previous:
            for field, diff in (("step", residual-previous[t-1]),
                                ("second", residual-2*previous[t-1]+previous[t-2])):
                v = np.linalg.norm(diff, axis=1)*1000.
                segment = next((k for k, first, last in intervals[:2] if first <= t <= last), None)
                for z in regions:
                    idx = np.flatnonzero(zones[z])
                    i = int(idx[v[idx].argmax()])
                    for group in ([segment, "tail"] if t >= 122 else [segment]):
                        k = group+"-"+field+"-"+z
                        zone_data[k] = max(zone_data.get(k, (0, 0, 0)), (float(v[i]), t, i))
        previous[t] = residual
        previous.pop(t-2, None)
    for k, p in peaks.items():
        require(np.isclose(zone_data[k][0], p[0], atol=1.e-7) and zone_data[k][1:] == tuple(p[1:]),
                "Different peak "+k)
    ids = sorted(set(i for _, _, i in zone_data.values()))
    for _, t, _ in zone_data.values():
        frames.update([t-2, t-1, t])
    frames = sorted(set(t-j for t in frames for j in range(3) if t-j >= 24))
    for vertex in ids:
        weights = [(int(i), int(w)) for i, w in mesh.parents[vertex]]
        support = [int(i) for i, face in enumerate(snap.lf) if all(j in face for j, _ in weights)]
        high_faces = np.flatnonzero((snap.hf == vertex).any(axis=1))
        track[vertex] = dict(weights=weights, denominator=7, faces=support, highFaces=high_faces.tolist(),
                             zones=[z for z, mask in zones.items() if mask[vertex]], rows=[])
    for t in frames:
        high, hn, skin, *_ = snap.at(t)
        p = points["fit"][t]
        report = doc["frames"][t-24]["report"]
        table = dict(high=high[ids], fit=transfer[ids]@p, skin=transfer[ids]@skin)
        table["residual"] = table["fit"]-table["high"]
        for i, vertex in enumerate(ids):
            entry = track[vertex]
            low = snap.lf[entry["faces"]]
            hi = entry["highFaces"]
            area = normals(p, low)
            rest = normals(skin, low)
            cur = dict(frame=t, selected=report["refinement"]["selectedStep"],
                       body=report["final"]["targets"][0], own=report["final"]["self"],
                       globalArea=report["final"]["minimumProjectedArea"],
                       localArea=float((np.sum(area*rest, axis=1)/np.sum(rest*rest, axis=1)).min()),
                       normal=unit(unit(hn[hi]).sum(axis=1)).tolist(), fitNormal=unit(area).tolist(),
                       positions={k:(q[i]*1000).tolist() for k, q in table.items()})
            r = entry["rows"]
            if r and r[-1]["frame"] == t-1:
                def delta(part):
                    vec = {k:np.array(q)-np.array(r[-1][part][k]) for k, q in cur[part].items()}
                    return {k:q.tolist() for k,q in vec.items()}
                cur["velocity"] = delta("positions")
                if "velocity" in r[-1]:
                    cur["acceleration"] = delta("velocity")
                for k in ("normal", "fitNormal"):
                    cur[k+"Turn"] = float(angle(np.array(cur[k]), np.array(r[-1][k])).max())
            r.append(cur)
    for k, peak in zone_data.items():
        value, t, i = peak
        key = "acceleration" if "-second-" in k else "velocity"
        v = next(r for r in track[i]["rows"] if r["frame"] == t)[key]
        require(abs(np.linalg.norm(v["residual"])-value) < 1.e-6, "Incorrect material peak")
    return dict(peaks=zone_data, tracks=track)


def run(validation, expected, path, digest, fine, stamp):
    start = perf_counter()
    proof = json.loads(checked(validation, expected))
    project = validation.resolve().parents[2]
    study = json.loads(checked(project/proof["study"], proof["studySha256"]))
    clip = Clip(project/study["clip"], study["clipSha256"], project/study["freeze"], study["freezeSha256"])
    doc, points = examine(project, proof, clip, study)
    runs = [json.loads(checked(path, digest)), json.loads(checked(fine, stamp))]
    require(all(r["manifestSha256"] == proof["proof"]["manifestSha256"] for r in runs), "Other sweep")
    gaps = contact(clip, doc, points, runs)
    detail = local(clip, doc, points, study)
    dest = project/"data"/("sleeve-witness-"+uuid4().hex[:8])
    dest.mkdir()
    report = dict(version=1, validation=relative(project, validation), validationSha256=expected,
                  coarse=relative(project, path), coarseSha256=digest, fine=relative(project, fine),
                  fineSha256=stamp, gaps=gaps, **detail, seconds=perf_counter()-start)
    print(dest.name, write(dest/"witness.json", report), report["seconds"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("validation", "expected", "path", "digest", "fine", "stamp"):
        parser.add_argument(arg, type=Path if arg in ("validation", "path", "fine") else str)
    run(**vars(parser.parse_args()))
