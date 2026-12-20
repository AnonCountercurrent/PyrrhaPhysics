"""Check contact-section against the original point streams without Maya or a renderer."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
from time import perf_counter
from uuid import uuid4

import numpy as np

from pressure_study import load, save, stamp


def meshes(job, doc, raw):
    _, _, length = struct.unpack_from("<8sII", raw)
    meta = json.loads(raw[16:16+length])
    assert sha256(raw[:-64]).hexdigest() == raw[-64:].decode()
    stream = np.frombuffer(raw[16+length:-64], "<f4").astype(float).reshape(-1, 3)
    fabric = np.fromfile(job/"input"/"triangles.bin", "<u4").reshape(-1, 3)
    faces = np.fromfile(job/"input"/"colliderTriangles.bin", "<u4").reshape(-1, 3)
    n = doc["vertexCount"]
    out = [("cloth", doc["clothId"], stream[:n], fabric)]
    offset = 0
    for body in doc["physics"]["colliders"]:
        v, f = body["vertexCount"], body["faceCount"]
        for mode in ("target", "proxy"):
            out.append((mode, body["id"], stream[n:n+v], faces[offset:offset+f]))
            n += v
        offset += f
    assert n == len(stream) and offset == len(faces)
    return out, meta


def point_error(p, tri):
    origin = tri[0]
    basis = (tri[1:] - origin).T
    uv, _, rank, _ = np.linalg.lstsq(basis, p - origin, rcond=None)
    assert rank == 2 and uv.min() >= -1.e-7 and uv.sum() <= 1.0000001, (p, tri, uv)
    return float(np.linalg.norm(p - origin - basis @ uv) * 1000)


def nearest(data, section, meta):
    request = section["options"]
    index = next(i for i,c in enumerate(meta["colliders"]) if c["id"] == request["colliderId"])
    item = meta["colliders"][index]
    p, q = np.array(section["firstM"]), np.array(section["secondM"])
    mode = request["mode"]
    if mode == "tracking":
        vertex = item["trackingVertex"]
        assert np.array_equal(data[1+2*index][2][vertex], p)
        assert np.array_equal(data[2+2*index][2][vertex], q)
        expected = item["trackingMm"]
        error = 0
    else:
        _, _, points, faces = data[0]
        _, _, other, other_faces = data[1+2*index+(mode == "proxy")]
        metric = item[mode]
        a = points[faces[metric["clothFace"]]]
        b = other[other_faces[metric["colliderFace"]]]
        error = max(point_error(p, a), point_error(q, b))
        assert min((a-p) @ (p-q)) > -1.e-13 and min((b-q) @ (q-p)) > -1.e-13
        expected = metric["distanceMm"]
    assert section["distanceMm"] == expected
    assert section["radiusMm"] >= .5 * expected and section["radiusMm"] >= request["radiusMm"]
    return max(error, abs(float(np.linalg.norm(q-p) * 1000) - expected))


def clip_candidates(a, b, radius):
    # Collect endpoints and intersections with each square edge separately.
    candidates = [a, b]
    for axis in (0, 1):
        d = b[axis] - a[axis]
        if abs(d) > 1.e-12:
            for side in (-radius, radius):
                t = (side-a[axis])/d
                if 0 <= t <= 1:
                    candidates.append(a + (b-a)*t)
    keep = [p for p in candidates if max(abs(p)) <= radius+1.e-9]
    if keep:
        keep.sort(key=lambda p: float(p @ (b-a)))
        return np.array([keep[0], keep[-1]])


def independent_lines(xyz, faces, center, frame, radius):
    local = (xyz-center) @ frame.T * 1000
    tol = 128 * np.finfo(float).eps * np.maximum(np.linalg.norm(xyz, axis=1), max(1.,np.linalg.norm(center))) * 1000
    local[np.abs(local[:,2]) <= tol, 2] = 0
    z = local[faces,2]
    crossing = (z.min(axis=1) <= 0) & (z.max(axis=1) >= 0)
    result = {}
    for i in np.flatnonzero(crossing):
        tri = local[faces[i]]
        on = [v[:2] for v in tri if v[2] == 0]
        if len(on) == 3:
            pieces = [(on[k-1], on[k]) for k in (1,2,0)]
            kind = "coplanar"
        else:
            cuts = []
            for k in range(3):
                a, b = tri[k-1], tri[k]
                if a[2]*b[2] < 0:
                    cuts.append((b[2]*a[:2] - a[2]*b[:2])/(b[2]-a[2]))
            points = on + cuts
            kind = "cut" if cuts else "tangent" if len(on) == 1 else "edge"
            pieces = [(points[0], points[-1])]
        for a, b in pieces:
            pair = clip_candidates(a, b, radius)
            if pair is not None:
                result.setdefault((int(i), kind), []).append(pair)
    return result


def check_lines(data, section):
    frame = np.array([section[k] for k in ("horizontal", "vertical", "normal")])
    center = np.array(section["centerM"])
    a = np.array(section["firstM"])
    b = np.array(section["secondM"])
    assert np.max(abs(frame @ frame.T - np.eye(3))) < 1.e-12
    assert abs(np.linalg.det(frame)-1) < 1.e-12
    assert np.max(abs(center - .5*(a+b))) < 1.e-12
    assert np.linalg.norm((b-a) @ frame.T * 1000 - [0, section["distanceMm"], 0]) < 1.e-7
    r = section["radiusMm"]
    assert len(data) == len(section["surfaces"])
    errors = [0]
    kinds = Counter()
    for ref, output in zip(data, section["surfaces"]):
        label, uid, xyz, faces = ref
        assert (label, uid) == (output["type"], output["id"])
        expected = independent_lines(xyz, faces, center, frame, r)
        for face, kind, *xy in output["lines"]:
            kinds[kind] += 1
            pair = np.array(xy).reshape(2, 2)
            assert np.isfinite(pair).all() and abs(pair).max() <= r
            tri = xyz[faces[face]]
            for p in center + pair @ frame[:2] / 1000:
                errors.append(point_error(p, tri))
            ref_pair = expected[(face, kind)].pop(0)
            errors.append(float(min(abs(pair-ref_pair).max(),abs(pair[::-1]-ref_pair).max())))
        assert not any(expected.values()), (uid, label, [k for k,v in expected.items() if v][:10])
    return max(errors), dict(kinds)


def measure(review, job, digest):
    raw = (job/"contact-failure.bin").read_bytes()
    data, meta = meshes(job, load(job/"job.json"), raw)
    assert digest == raw[-64:].decode() and job.name == meta["jobId"]
    assert not (job/"result.json").exists()
    details = []
    for i, body in enumerate(meta["colliders"]):
        for mode in ("target", "proxy", "tracking"):
            for angle, radius in ((0, 6), (31, .25), (90, 12), (157, 100)):
                options = dict(schemaVersion=1, jobId=job.name, inputHash=meta["inputHash"], recordSha256=digest,
                               colliderId=body["id"], angleDegrees=angle, mode=mode, radiusMm=radius)
                started = perf_counter()
                p = subprocess.run([str(review), "contact-section", "--input", str(job/"job.json")],
                                   input=json.dumps(options).encode(), capture_output=True, timeout=30)
                elapsed = perf_counter() - started
                assert p.returncode == 0, (p.stdout[-500:], p.stderr)
                rows = [json.loads(line) for line in p.stdout.splitlines()]
                assert [r["phase"] for r in rows] == ["verifying", "sectioning", "complete"]
                event = rows[-1]
                assert event["recordSha256"] == digest and event["failure"] == meta
                s = event["section"]
                assert s["options"] == options
                err = nearest(data, s, meta)
                delta, counts = check_lines(data, s)
                assert max(err, delta) < 1.e-7, (err, delta)
                details.append(dict(body=i, mode=mode, angle=angle, radius=radius, distanceMm=s["distanceMm"],
                                    bytes=len(p.stdout), elapsedS=elapsed, sha256=sha256(p.stdout).hexdigest(),
                                    errorMm=err, lineErrorMm=delta, kinds=counts))
    assert (job/"contact-failure.bin").read_bytes() == raw and not (job/"result.json").exists()
    print(job.name, max(d["lineErrorMm"] for d in details), flush=True)
    return dict(job=job.name, record=digest, frame=meta["frame"], details=details)


def run(review, evidence, digest):
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert review.name == "PyrrhaReviewWorker.exe" and stamp(evidence) == digest
    project = evidence.resolve().parents[2]
    assert evidence.resolve().parents[1] == project/"data"
    report = dict(version=1, review=stamp(review), source=evidence.parent.name, digest=digest, samples=[])
    for case in load(evidence)["cases"]:
        for item in case["rows"]:
            if item["accepted"]:
                continue
            assert re.fullmatch("[0-9a-f]{32}", item["job"])
            report["samples"].append(measure(review, project/"cache"/"pyrrha"/item["job"], item["record"]))
    assert report["samples"] and stamp(review) == report["review"] and stamp(evidence) == digest
    out = project/"data"/("pressure-section-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name, save(out/"sections.json", report))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("review", type=Path)
    p.add_argument("evidence", type=Path)
    p.add_argument("digest")
    run(**vars(p.parse_args()))
