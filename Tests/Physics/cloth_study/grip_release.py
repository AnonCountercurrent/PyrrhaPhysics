"""Compare a two-layer Grab with support on the painted and unpainted cloth.

A frozen normal at position k belongs to the candidate set for k+1.
The tangential force at k uses the previous position's frozen set.
Only for the ordinary contact model, a uniform mass density and one Grab.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

from force_audit import check_features, effective_resistance
from study_trace import capture, read_json, require
from surface_motion import membership


def divide(events, nc, first, count, body, samples):
    """Each contact contributes once to its owner, even for edge or face support."""
    normal = np.zeros((2, samples, 3))
    shear = np.zeros_like(normal)
    pressure = np.zeros((2, samples))
    for batch in events:
        take = batch["body"] == body
        vertices = batch["ids"][take]
        cloth = (0 <= vertices) & (vertices < nc)
        own = cloth & (vertices >= first) & (vertices < first+count)
        require(cloth.any(axis=1).all() and not (own.any(axis=1) & (cloth & ~own).any(axis=1)).any(),
                "Feature crosses cloth members")
        layer = (~own.any(axis=1)).astype(int)
        k = batch["step"][take]
        require(((0 < k) & (k < samples)).all(), "Feature outside recorded steps")
        n = batch["reaction"][take]
        np.add.at(normal, (layer, k-1), n)
        np.add.at(pressure, (layer, k-1), np.linalg.norm(n, axis=1))
        np.add.at(shear, (layer, k), batch["shear"][take])
    return normal, pressure, shear


def support_intervals(flags, first):
    """Inclusive sample intervals, split at every loss of support."""
    require(0 <= first < len(flags), "Invalid first sample")
    mask = np.asarray(flags[first:], dtype=bool)
    require(mask.ndim == 1, "Expected one support flag per sample")
    change = np.diff(np.r_[0, mask, 0])
    return list(zip(first+np.flatnonzero(change > 0), first+np.flatnonzero(change < 0)-1))


def pull(z, drive):
    c, ids, weights, strength, targets = drive
    p = z.job["physics"]
    require(not p.get("secondMaterial") and p["initialState"] == "rest",
            "Expected uniform density and a rest start")
    require(len(set(ids)) == len(ids) and (weights > 0).all() and c["kind"] == "grab",
            "Expected unique, positive painted Grab weights")
    require(not set(ids).intersection(p.get("fixedWorldVertices", [])), "Pinned brush")
    mass = z.areas()[ids]*p["material"]["arealDensity"]
    k = mass*weights*p["driveFrequencyRadPerSec"]**2*c.get("grabStiffness", 1.)
    delta = targets-z.cloth[:, ids]
    return np.einsum("i,t,tij->tj", k, strength, delta), delta


def measure(job, trace, body, center):
    z = capture(job, trace)
    p = z.job["physics"]
    n, nc = z.cloth.shape[:2]
    require(z.stride == 1 and 0 <= body < len(z.observed) and not (trace.parent/"trace-log"/"anchor.in").exists(),
            "Use ordinary full load traces")
    drives = list(z.drives())
    require(z.job["clothId"].startswith("pair-"), "Expected a combined pair job")
    grabs = [d for d in drives if d[0]["kind"] == "grab"]
    require(len(grabs) == 1, "Expected one Grab")
    c, ids, _, strength, _ = grabs[0]
    require(all(not np.intersect1d(ids, d[1]).size for d in drives if d is not grabs[0]), "Overlapping drives")
    force, delta = pull(z, grabs[0])
    location = membership(z, ids)
    require(len(set(t[0] for t in location)) == 1, "A brush cannot span members")
    cloth_id = location[0][0]
    local = np.array([t[1] for t in location], dtype=int)
    require(center in local, "Requested center is outside brush")
    j = list(local).index(center)
    m = read_json(job.parent/"mapping.json")
    members = sorted(m["members"], key=lambda row: row["vertexBase"])
    require(len(members) == 2 and members[0]["vertexBase"] == 0 and
            members[0]["vertexCount"] == members[1]["vertexBase"] and
            sum(r["vertexCount"] for r in members) == nc, "Missing or overlapping joint blocks")
    own, = [row for row in members if row["clothId"] == cloth_id]
    first, count = own["vertexBase"], own["vertexCount"]
    require(np.array_equal(first+local, ids), "Bad local vertex mapping")
    sub = p["substeps"]
    frame0 = z.job["startFrame"]
    bind = (c["bindFrame"]-frame0)*sub
    require(int(bind) == bind and 0 <= bind < n-1, "Invalid bind time")
    bind = int(bind)
    path = trace/"features.bin"
    events = []
    results = check_features(z, path, events)
    normal, pressure, shear = divide(events, nc, first, count, body, n)
    for probe, key in ((normal, "normal"), (pressure, "sumNormal"), (shear, "friction")):
        require(np.allclose(probe.sum(axis=0), results[key][body], rtol=1.e-10, atol=1.e-12),
                "Lost a contact or counted it more than once")
    hit = results["touching"][body]
    painted = hit[:, ids]
    hand = hit[:, first:first+count]
    require((hand.any(axis=1) == (pressure[0] > 0)).all(), "Support and normal load disagree")
    intervals = []
    for region, flags in (("center", painted[:, j]), ("brush", painted.any(axis=1)),
                          ("member", hand.any(axis=1)), ("all", hit.any(axis=1))):
        for k, (i, last) in enumerate(support_intervals(flags[:-1], bind), 1):
            intervals.append(dict(region=region, segment=k, start=i, end=last, samples=last+1-i,
                                  firstFrame=frame0+i/sub, lastFrame=frame0+last/sub))
    error = np.linalg.norm(delta, axis=2)*1.e3
    x = z.cloth[:, ids[j]]
    kappa = effective_resistance(z, path)
    history = []
    for i in range(bind, n):
        valid = i+1 < n
        row = dict(step=i, frame=frame0+i/sub, forceStep=i+1 if valid else None,
                   strength=strength[i], centerErrorMm=error[i,j] if strength[i] else None,
                   brushErrorMm=error[i].max() if strength[i] else None,
                   extremeLocalPoint=local[error[i].argmax()] if strength[i] else None,
                   movementMm=np.linalg.norm(x[i]-x[i-sub])*1.e3 if i >= sub else None,
                   centerHit=int(painted[i,j]) if valid else None,
                   paintedHits=int(painted[i].sum()) if valid else None,
                   points=" ".join(map(str,local[painted[i]])) if valid else None,
                   memberHits=int(hand[i].sum()) if valid else None,
                   memberPoints=" ".join(map(str, np.flatnonzero(hand[i]))) if valid else None,
                   memberPressureMilliN=pressure[0,i]*1.e3 if valid else None,
                   otherPressureMilliN=pressure[1,i]*1.e3 if valid else None)
        for key, values in (("grab", force), ("normal", normal[0]), ("shear", shear[0])):
            for axis, component in zip("XYZ", values[i]):
                row[key+axis+"MilliN"] = component*1.e3 if valid or key != "normal" else None
        history.append(row)
    meta = dict(inputHash=z.job["inputHash"], body=p["colliders"][body]["id"], member=cloth_id,
                first=first, count=count, substeps=sub, gain=c.get("grabStiffness", 1.), kappa=kappa,
                localCenter=center, globalCenter=ids[j], painted=len(ids))
    return meta, history, intervals


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("job", "trace", "output"):
        cli.add_argument(k, type=Path)
    cli.add_argument("--body", type=int, required=True)
    cli.add_argument("--center", type=int, required=True)
    args = cli.parse_args()
    info, frames, ranges = measure(args.job, args.trace, args.body, args.center)
    args.output.mkdir(parents=True)
    for name, rows in (("metadata", [info]), ("steps", frames), ("segments", ranges)):
        if not rows:
            continue
        with (args.output/(name+".csv")).open("x", encoding="utf-8-sig", newline="") as dest:
            writer = csv.DictWriter(dest, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
