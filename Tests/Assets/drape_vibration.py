"""Inspect rapid shoulder motion in a Meridian lift, in millimetres.

The centred fourth difference divided by sixteen removes cubic trends
and has unit gain at Nyquist. It is a diagnostic, not a correction. The
same material points are always used, even after they leave the body.
Do not infer physical frequency or penetration from this statistic.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import numpy as np

from drape_metrics import csv_rows, length
from drape_relative import Reference, unit


def highpass(points):
    if len(points) < 5:
        raise ValueError("At least five successive frames are required")
    return np.diff(points, n=4, axis=0) / 16.0


def regions(rest):
    # Signed X is positive on the character's left. Regions are measured
    # at F0, so a point cannot switch sides when the arm rises.
    x, y, _ = rest.T
    return {
        "shoulder": (x > 64) & (y > 1410),
        "upperArm": (x > 171) & (y > 1290) & (y < 1505),
        "sleeve": (x > 171) & (y > 1220) & (y < 1390),
        "underarm": (x > 136) & (x < 212) & (y > 1345) & (y < 1417),
        "opposite": (x < -64) & (y > 1410),
    }


def check_faces(info, triangles):
    n = info["vertexCount"]
    h = hashlib.sha256(struct.pack("<I", n))
    h.update(triangles)
    if h.hexdigest() != info["topologyHash"] or np.any(triangles >= n):
        raise ValueError("Inconsistent topology")


def check_index(data, hashes):
    # Match the identity fields of the version 1 contact recording.
    digest = hashlib.sha256(b"PYRCNT01")

    def field(value):
        raw = value.encode("utf8")
        digest.update(struct.pack("<Q", len(raw)))
        digest.update(raw)

    for key in ("jobId", "clothId", "inputHash", "outputHash", "topologyHash"):
        field(data[key])
    digest.update(struct.pack("<iid", data["startFrame"], data["endFrame"], data["fps"]))
    for collider in data["physics"]["colliders"]:
        field(collider["id"])
        field(collider["topologyHash"])
        digest.update(struct.pack("<II", collider["vertexCount"], collider["faceCount"]))
    field(hashes)
    if digest.hexdigest() != data["contactSurfaces"]["indexHash"]:
        raise ValueError("Wrong contact cache identity or checksum table")


def surfaces(job, data, count, selected):
    colliders = data["physics"].get("colliders", [])
    if not -len(colliders) <= selected < len(colliders):
        raise ValueError("Expected a valid driven body index")
    index = selected % len(colliders)
    vertices = sum(c["vertexCount"] for c in colliders)
    faces = sum(c["faceCount"] for c in colliders)
    name = job / "output/contact.bin"
    offset = 8 + 12 * faces
    size = offset + count * (24 * vertices + 64)
    if (data["contactSurfaces"]["schemaVersion"] != 1
            or data["contactSurfaces"]["bytes"] != size or name.stat().st_size != size):
        raise ValueError("Inconsistent contact cache")
    with name.open("rb") as stream:
        if stream.read(8) != b"PYRCNT01":
            raise ValueError("Unknown contact cache")
        triangles = np.fromfile(stream, "<u4", count=faces * 3).reshape(-1, 3)
        stream.seek(-count * 64, 2)
        hashes = stream.read().decode("ascii")
    check_index(data, hashes)
    start = 0
    for info in colliders:
        stop = start + info["faceCount"]
        check_faces(info, triangles[start:stop])
        start = stop
    frames = np.memmap(name, "<f4", mode="r", offset=offset, shape=(count, 2 * vertices, 3))
    for i, points in enumerate(frames):
        if not np.isfinite(points).all() or hashlib.sha256(points).hexdigest() != hashes[64*i:64*(i+1)]:
            raise ValueError("Corrupt contact frame at " + str(i))
    start = sum(c["faceCount"] for c in colliders[:index])
    tri = triangles[start:start + colliders[index]["faceCount"]]
    first = 2 * sum(c["vertexCount"] for c in colliders[:index])
    n = colliders[index]["vertexCount"]
    return frames[:, first:first+n], frames[:, first+n:first+2*n], tri


def gaps(tool, folder, points, surface):
    points.astype("<f4").tofile(folder / "sample.xyz")
    surface.astype("<f4").tofile(folder / "body.xyz")
    raw = subprocess.check_output([str(tool), "--vertices", str(folder / "sample"), str(folder / "body")])
    rows = np.loadtxt(io.BytesIO(raw), delimiter=",", skiprows=1, ndmin=2)
    if (rows.shape != (len(points), 3) or not np.isfinite(rows).all()
            or not np.array_equal(rows[:, 0], np.arange(len(points)))):
        raise ValueError("Invalid surface samples")
    return rows[:, 1] * 1000., rows[:, 2].astype(int)


def normals_at(triangles, ids, positions):
    a, b, c = positions[triangles.T]
    normals = np.cross(b - a, c - a)
    total = [sum(np.bincount(ids_t, weights=w, minlength=len(positions))
                 for ids_t in triangles.T) for w in normals.T]
    return unit(np.array(total).T[ids])


def summary(frame, points, ids):
    values = length(highpass(points))
    row, col = np.unravel_index(np.argmax(values), values.shape)
    return values, dict(
        points=len(ids), rms=float(np.sqrt(np.mean(values**2))),
        p95=float(np.percentile(values, 95)), p99=float(np.percentile(values, 99)),
        maxFrameP95=float(np.max(np.percentile(values, 95, axis=1))),
        peak=float(values[row, col]), frame=int(frame + row), vertex=int(ids[col]))


def reversals(start, points, ids, minimum_mm=2.):
    """Count five-frame windows with three turns larger than 120 degrees."""
    delta = np.diff(points, axis=0)
    size = length(delta)
    large = size > minimum_mm
    dot = np.einsum("ijk,ijk->ij", delta[1:], delta[:-1])
    turns = (dot < -.5 * size[1:] * size[:-1]) & large[1:] & large[:-1]
    # A window centred at start uses the two earlier and two later frames.
    active = turns[:-2] & turns[1:-1] & turns[2:]
    counts = active.sum(axis=1)
    run = np.zeros(len(ids), dtype=int)
    longest, vertex, last = 0, None, None
    for i, turning in enumerate(turns):
        run = (run + 1) * turning
        if run.max() > longest:
            longest = int(run.max())
            vertex = int(ids[run.argmax()])
            last = start - 1 + i
    return counts, dict(minimumMm=minimum_mm, minimumDegrees=120, window=5,
                        vertices=int(active.any(axis=0).sum()), peak=int(counts.max()),
                        peakFrame=int(start + counts.argmax()) if counts.any() else None,
                        maxReversals=longest, vertex=vertex, lastTurn=last)


def analyze(tool, job, dest, start, end, index, vertex=None):
    data = json.loads((job / "result.json").read_bytes())
    count, n, dims = data["positions"]["shape"]
    if (data["startFrame"] != 0 or data["fps"] != 30 or dims != 3 or n != data["vertexCount"]
            or count != data["endFrame"] + 1 or not 2 <= start <= end < count - 2):
        raise ValueError("Expected a 30 fps recording with two extra frames at each end")
    path = job / "output/positions.bin"
    if path.stat().st_size != count * n * 12:
        raise ValueError("Inconsistent garment cache size")
    cloth = np.memmap(path, "<f4", mode="r", shape=(count, n, 3))
    if hashlib.sha256(cloth).hexdigest() != data["outputHash"]:
        raise ValueError("Garment checksum mismatch")
    target, proxy, body_faces = surfaces(job, data, count, index)
    tri = np.fromfile(job / "input/triangles.bin", "<u4").reshape(-1, 3)
    check_faces(data, tri)
    rest = cloth[0].astype(float) * 1000.
    masks = regions(rest)
    body_mask = regions(target[0].astype(float) * 1000.)["shoulder"]
    ids = np.flatnonzero(masks["shoulder"])
    arm = np.flatnonzero(masks["upperArm"])
    both = np.union1d(ids, arm)
    if vertex is not None and vertex not in ids:
        raise ValueError("Choose a vertex in the shoulder region")
    body_ids = np.flatnonzero(body_mask)
    include = slice(start - 2, end + 3)
    target_points = target[include][:, body_mask].astype(float) * 1000.
    proxy_points = proxy[include][:, body_mask].astype(float) * 1000.
    if not len(ids) or not len(body_ids):
        raise ValueError("Missing shoulder vertices")
    results = dict(job=data["jobId"], start=start, end=end, body=index % len(data["physics"]["colliders"]),
                   inputHash=data["inputHash"], outputHash=data["outputHash"], mm={})
    material = data["physics"]["material"]
    radius = data["physics"]["colliders"][index]["radius"]
    results["contactBandMm"] = (radius + material["thickness"] * .5) * 1000. + .5
    stats = results["mm"]
    rows = [dict(frame=i) for i in range(start, end + 1)]
    for key, mask in masks.items():
        points = cloth[include][:, mask].astype(float) * 1000.
        if not mask.any() or not np.isfinite(points).all():
            raise ValueError("Missing or invalid points in " + key)
        v, stats[key] = summary(start, points, np.flatnonzero(mask))
        for row, levels in zip(rows, v):
            row[key] = np.percentile(levels, 95)
    results["trackingMaxMm"] = float(length(target_points - proxy_points).max())
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        folder = Path(temp)
        body_faces.tofile(folder / "body.tri")
        _, nearest = gaps(tool, folder, cloth[0, both], target[0])
        ref = Reference(target[0].astype(float)*1000., body_faces, rest[both], nearest)
        moving = np.array([ref.displacement(b.astype(float)*1000., c[both].astype(float)*1000.)
                           for c, b in zip(cloth[include], target[include])])
        local = moving[:, np.searchsorted(both, ids)]
        results["reversals"] = {}
        for key, values, group in (("relative", local, ids),
                                   ("relativeArm", moving[:, np.searchsorted(both, arm)], arm),
                                   ("target", target_points, body_ids),
                                   ("observed", proxy_points, body_ids)):
            v, stats[key] = summary(start, values, group)
            for row, levels in zip(rows, v):
                row[key + "P95"] = np.percentile(levels, 95)
                row[key + "Peak"] = levels.max()
            if key in ("relative", "relativeArm"):
                counts, results["reversals"][key] = reversals(start, values, group)
                for row, total in zip(rows, counts):
                    row[key + "Reversals"] = int(total)

        tri = tri[np.any(masks["shoulder"][tri], axis=1)]
        normals = np.array([normals_at(tri, ids, c.astype(float)) for c in cloth[include]])
        turns = np.rad2deg(np.arccos(np.clip(np.sum(normals[2:-2]*normals[1:-3], axis=2), -1., 1.)))
        results["normalTurnDegrees"] = dict(p95=float(np.percentile(turns, 95)), peak=float(turns.max()))
        response = length(highpass(local))
        peak = np.searchsorted(ids, stats["relative"]["vertex"])
        track = peak if vertex is None else np.searchsorted(ids, vertex)
        results["trackedVertex"] = int(ids[track])
        all_gaps = []
        for k, row in enumerate(rows):
            frame = row["frame"]
            distance, _ = gaps(tool, folder, cloth[frame, ids], proxy[frame])
            all_gaps.append(distance)
            level = response[k]
            row.update(peakVertex=int(ids[level.argmax()]), nearestMm=distance.min(),
                       gapAtPeakMm=distance[level.argmax()], medianGapMm=np.median(distance),
                       normalTurnP95Deg=np.percentile(turns[k], 95),
                       observedPeakGapMm=distance[peak], observedPeakResponseMm=level[peak],
                       trackedGapMm=distance[track], trackedResponseMm=level[track],
                       pointsInBand=int((distance <= results["contactBandMm"]).sum()))
        distances = np.array(all_gaps)
        results["sampledGapMm"] = dict(minimum=float(distances.min()),
                                        atPeak=float(distances[stats["relative"]["frame"] - start, peak]))
        np.savez_compressed(dest / "samples.npz", vertex=ids, response=response.astype("<f4"),
                            distance=distances.astype("<f4"), normalTurn=turns.astype("<f4"))
    csv_rows(dest / "frames.csv", rows)
    (dest / "metrics.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("audit", type=Path)
    ap.add_argument("job", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--start", type=int, default=120)
    ap.add_argument("--end", type=int, default=216)
    ap.add_argument("--body", type=int, default=-1)
    ap.add_argument("--vertex", type=int, help="Track this zero-based shoulder vertex across takes")
    options = ap.parse_args()
    analyze(options.audit.resolve(), options.job, options.dest, options.start, options.end,
            options.body, options.vertex)
