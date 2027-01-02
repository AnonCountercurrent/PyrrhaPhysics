"""Estimate editable Grab strength keys using one pre-release pose.

The estimate uses a straight path to a no-tip simulation. It never
overwrites a trajectory, result or animation. Input is limited to the
slot test fixture. Standard library only for Maya's Python interpreter.
"""
from array import array
from hashlib import sha256
import json
import math
import sys


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def equal_area(keys):
    """Fit the exponent of a monotone power fade at the same integer keys."""
    check(len(keys) >= 3 and keys[0] == 1 and keys[-1] == 0
          and all(a >= b for a, b in zip(keys, keys[1:])), "Invalid release weights")
    n = len(keys)-1
    area = sum(keys[1:-1])
    check(0. < area < n-1, "Need intermediate release weights")

    def trial(p):
        return [1.] + [(1.-j/n)**p for j in range(1, n)] + [0.]

    lo, hi = 0., 1.
    while sum(trial(hi)[1:-1]) > area:
        hi *= 2.
    for _ in range(64):
        mid = (lo+hi)/2.
        if sum(trial(mid)[1:-1]) > area:
            lo = mid
        else:
            hi = mid
    matched = trial(hi)
    check(abs(sum(matched)-sum(keys)) < 1.e-10, "Unmatched strength integrals")
    return matched, hi


def estimated_keys(distance):
    """Linear nominal decay of total pull under a predicted return path."""
    check(len(distance) >= 3 and all(math.isfinite(d) and d > 0 for d in distance),
          "No measurable target offset")
    values = [1.]
    for i, d in enumerate(distance[1:-1], 1):
        values.append(min(values[-1], (1.-i/(len(distance)-1))*distance[0]/d))
    return values+[0.]


def read(root, spec, kind, count):
    path = (root/spec["path"]).resolve()
    check(root.resolve() in path.parents and path.stat().st_size == spec["bytes"] == 4*count
          and sys.byteorder == "little", "Unexpected study stream")
    values = array(kind)
    check(values.itemsize == 4, "Unexpected scalar type")
    with path.open("rb") as f:
        values.fromfile(f, count)
    return values


def points(data, first, count):
    return [tuple(data[3*i:3*i+3]) for i in range(first, first+count)]


def delta(a, b):
    return tuple(u-v for u, v in zip(a, b))


def length(x):
    return math.sqrt(sum(t*t for t in x))


def weights_at_rest(rest, triangles):
    area = [0.]*len(rest)
    for j in range(0, len(triangles), 3):
        a, b, c = triangles[j:j+3]
        u, v = delta(rest[b], rest[a]), delta(rest[c], rest[a])
        share = length([u[i]*v[(i+1) % 3]-u[(i+1) % 3]*v[i] for i in range(3)])/6.
        check(share > 0, "Degenerate strip")
        for k in (a, b, c):
            area[k] += share
    return area


def frames(job):
    spec = json.loads((job/"job.json").read_bytes())
    result = json.loads((job/"result.json").read_bytes())
    check(all(spec[k] == result[k] for k in ("jobId", "clothId", "inputHash", "topologyHash"))
          and spec["vertexCount"] == 410 and spec["startFrame"] == 0 and spec["endFrame"] == 76
          and spec["physics"]["substeps"] == 4 and spec["physics"]["restFrame"] == 0,
          "Expected a completed 4-substep band")
    x = read(job, result["positions"], "f", 77*410*3)
    check(sha256(x.tobytes()).hexdigest() == result["outputHash"], "Corrupt output")
    return spec, x


def prepare_keys(job, base_job, end):
    """Read one held pose, later targets and a separate free trajectory."""
    check(end in (48, 52), "Unsupported end")
    j, solved = frames(job)
    baseline, free = frames(base_job)
    p = j["physics"]
    check(j["clothId"] == baseline["clothId"] and j["topologyHash"] == baseline["topologyHash"]
          and len(p["colliders"]) == 2 and len(baseline["physics"]["colliders"]) == 1
          and not baseline["physics"].get("drives") and p["initialState"] == "rest"
          and not p.get("secondMaterial"), "Mismatched baseline")
    grab, = p["drives"]
    check(grab["kind"] == "grab" and grab["pointCount"] == 31 and grab["grabStiffness"] == 2.,
          "Expected the twofold brush")
    fields = j["driveStreams"]
    targets = read(job, fields["targets"], "f", 305*31*3)
    strengths = read(job, fields["strengths"], "f", 305)
    check(strengths[42*4] == 1., "Need full strength at F42")
    ids = read(job, fields["indices"], "I", 31)
    weights = read(job, fields["weights"], "f", 31)
    tri = read(job, j["triangles"], "I", 720*3)
    rest = points(solved, 0, 410)
    check(rest == points(free, 0, 410) and len(set(ids)) == 31 and min(weights) > 0,
          "Changed strip or empty brush")
    areas = weights_at_rest(rest, tri)
    pose = points(solved, 42*410, 410)
    dist = []
    for t in range(42, end+1):
        u = (t-42.)/(end-42.)
        goal = points(targets, t*4*31, 31)
        ref = points(free, t*410, 410)
        d = 0.
        for i, vertex in enumerate(ids):
            pred = [(1-u)*a+u*b for a, b in zip(pose[vertex], ref[vertex])]
            d += areas[vertex]*weights[i]*length(delta(goal[i], pred))
        dist.append(d)
    keys = estimated_keys(dist)
    same, exponent = equal_area(keys)
    return dict(first=42, end=end, path=keys, matched=same, exponent=exponent, offsetsM3=dist,
                inputHash=j["inputHash"], referenceHash=baseline["inputHash"])
