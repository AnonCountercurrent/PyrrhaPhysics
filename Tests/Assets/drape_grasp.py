"""Measure the material edge, soft goal and release in a Meridian hem lift."""
import argparse
import json
from pathlib import Path

import numpy as np

from drape_metrics import csv_rows, read, sha


def field(job, item):
    path = job / item["path"]
    dtype = {"float32": "<f4", "uint32": "<u4"}[item["type"]]
    if path.stat().st_size != item["bytes"] or 4 * np.prod(item["shape"]) != item["bytes"]:
        raise ValueError("Wrong size for " + str(path))
    return np.memmap(path, dtype, mode="r", shape=tuple(item["shape"]))


def boundary(tri):
    """Find real open edges, excluding triangulation diagonals."""
    pairs = np.stack((tri.ravel(), np.roll(tri, -1, axis=1).ravel()), axis=1)
    edges, count = np.unique(np.sort(pairs, axis=1), return_counts=True, axis=0)
    if np.any(count > 2):
        raise ValueError("Non-manifold edge on the shirt")
    return edges[count == 1]


def verify_comparison(job, reference):
    other, current = (read(p / "job.json") for p in (reference, job))
    for key in ("clothId", "topologyHash", "physics", "fps", "startFrame", "endFrame"):
        if other[key] != current[key]:
            raise ValueError("Unmatched settings: " + key)
    digests = {}
    for key in ("samples", "triangles", "colliderTriangles", "motion", "indices", "weights", "targets"):
        a = other["driveStreams"] if key in other["driveStreams"] else other
        b = current["driveStreams"] if key in current["driveStreams"] else current
        if a[key] != b[key] or sha(reference / a[key]["path"]) != sha(job / b[key]["path"]):
            raise ValueError("Different control input: " + key)
        digests[key] = sha(job / b[key]["path"])
    if np.any(field(reference, other["driveStreams"]["strengths"]) != 0):
        raise ValueError("Control uses an active grab")
    return digests


def positions(job):
    data = read(job / "result.json")
    path = job / data["positions"]["path"]
    values = np.memmap(path, "<f4", mode="r").reshape(-1, data["vertexCount"], 3)
    if (data["inputHash"] != read(job / "job.json")["inputHash"] or
            sha(path) != data["outputHash"] or len(values) != data["endFrame"] + 1):
        raise ValueError("Cache verification failed")
    return data, values


def summarize(job, control=None):
    data, x = positions(job)
    spec = read(job / "job.json")
    physics = data["physics"]
    if (spec["startFrame"] != 0 or physics["initialization"] != "sag-free-v2"
            or physics["gravityY"] != -9.81 or not physics["selfContact"]
            or physics["fixedWorldVertices"] or [v["kind"] for v in physics["drives"]] != ["grab"]):
        raise ValueError("Expected an unpinned sag-free shirt with a single grab")
    h = physics["substeps"]
    stream = {key: field(job, item) for key, item in spec["driveStreams"].items()}
    ids = stream["indices"].ravel()
    strength = stream["strengths"].ravel()
    weights = stream["weights"].ravel()
    total = 1 + h * (len(x) - 1)
    if (not len(ids) or len(set(ids)) != len(ids) or ids.max() >= x.shape[1]
            or len(ids) != len(weights) or np.any(weights <= 0)
            or len(strength) != total or strength[0] != 0
            or not np.isfinite(strength).all() or np.any(strength < 0) or np.any(strength > 1)
            or stream["targets"].shape != (total, len(ids), 3)):
        raise ValueError("Unexpected grab samples")
    active = np.flatnonzero(strength > 0)
    if len(active) and np.any(np.diff(active) != 1):
        raise ValueError("Expected one continuous grab")
    tri = field(job, spec["triangles"])
    rim = boundary(tri)
    edge = np.intersect1d(rim.ravel(), ids)
    if len(edge) < 2:
        raise ValueError("The grab does not span the open edge")
    if not np.array_equal(x[0], field(job, spec["samples"])[0]):
        raise ValueError("Frame zero changed")
    goal = np.average(stream["targets"][::h].astype(float), axis=1, weights=weights)
    patch = np.average(x[:, ids].astype(float), axis=1, weights=weights)
    lip = x[:, edge].astype(float).mean(axis=1)
    mask = np.isin(rim, edge).any(axis=1)
    a, b = rim[mask].T
    lengths = np.linalg.norm(x[:, a].astype(float) - x[:, b], axis=2)
    if np.any(lengths[0] == 0):
        raise ValueError("Degenerate edge")
    ratio = lengths / lengths[0]
    slip = 1000. * np.linalg.norm(patch - goal, axis=1)
    motion = 1000. * (lip - lip[0])
    offset = 1000. * (goal - patch[0])
    travel = 1000. * np.linalg.norm(np.diff(lip, axis=0, prepend=lip[:1]), axis=1)
    highest = int(np.argmax(motion[:, 1]))
    summary = dict(job=data["jobId"], inputHash=data["inputHash"], outputHash=data["outputHash"],
                   grabbed=len(ids), edge=[int(i) for i in edge], samples=len(x),
                   peakFrame=highest, peakLiftMm=float(motion[highest, 1]),
                   finalLiftMm=float(motion[-1, 1]), lastStepMm=float(travel[-1]),
                   maxRimStretch=float(ratio.max()), minRimStretch=float(ratio.min()),
                   peakTravelMm=float(travel.max()), peakTravelFrame=int(travel.argmax()))
    if len(active):
        start, last = int(active[0]), int(active[-1])
        summary.update(firstActive=start / h, lastActive=last / h,
                       release=(last + 1) / h if last < total - 1 else None)
    rows = []
    for f in range(len(x)):
        rows.append(dict(frame=f, strength=float(strength[h*f]), liftMm=motion[f, 1],
                         acrossMm=motion[f, 0], forwardMm=motion[f, 2], travelMm=travel[f],
                         goalLiftMm=offset[f, 1], goalForwardMm=offset[f, 2], errorMm=slip[f],
                         rimRatioMin=ratio[f].min(), rimRatioMax=ratio[f].max()))
    if control:
        if not len(active):
            raise ValueError("Main run has no active grab")
        summary["matched"] = verify_comparison(job, control)
        other, y = positions(control)
        rise = 1000. * (y[:, edge, 1].astype(float).mean(axis=1) - lip[0, 1])
        summary.update(control=other["jobId"], controlHash=other["outputHash"],
                       controlPeakMm=float(rise.max()), controlAtPeakMm=float(rise[highest]),
                       differenceAtPeakMm=float(motion[highest, 1] - rise[highest]))
        for r, delta in zip(rows, rise):
            r["controlMm"] = delta
    return summary, rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--control", type=Path)
    args = parser.parse_args()
    summary, rows = summarize(args.job, args.control)
    args.output.mkdir(parents=True, exist_ok=True)
    csv_rows(args.output / "grasp.csv", rows)
    with (args.output / "grasp.json").open("x", encoding="utf-8") as fp:
        json.dump(summary, fp, allow_nan=False, indent=2)
    print("Peak lift %.3f mm at frame %d" % (summary["peakLiftMm"], summary["peakFrame"]))


if __name__ == "__main__":
    main()
