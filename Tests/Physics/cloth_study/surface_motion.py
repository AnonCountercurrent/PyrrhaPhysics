"""Measure material slip, Grab error and proxy motion on the same samples.

Use published frames or an accepted-step study trace. The activation band
marks geometric proximity only. An optional support table records vertices
in an independently recomputed normal contact with this body.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

from study_trace import capture, require, read_json


def dot(a, b):
    return np.einsum("...j,...j->...", a, b)


def norm(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    return x/np.maximum(norm(x)[..., None], 1.e-30)


def sample(tri, w):
    return np.einsum("...ij,...i->...j", tri, w)


def basis(tri):
    u, v = tri[..., 1, :]-tri[..., 0, :], tri[..., 2, :]-tri[..., 0, :]
    normal = np.cross(u, v)
    valid = norm(normal) > 1.e-10*np.maximum(dot(u, u), dot(v, v))
    u, normal = unit(u), unit(normal)
    return np.stack([u, np.cross(normal, u), normal], axis=-2), valid


def nearest(points, surface, faces):
    """Closest finite triangle per point, with a conservative tie test.

    Accept a tie only on a shared edge/vertex with coincident projections
    and consistent face normals. Distance uses edges even on degenerate faces.
    """
    triangles = surface[:, faces]
    frame, good = basis(triangles)
    a, b, c = (triangles[:, None, :, j, :] for j in range(3))
    p = points[:, :, None]
    u, v = b-a, c-a
    uu, uv, vv = dot(u, u), dot(u, v), dot(v, v)
    ru, rv = dot(p-a, u), dot(p-a, v)
    det = np.maximum(uu*vv-uv*uv, 1.e-80)
    s, t = (ru*vv-rv*uv)/det, (rv*uu-ru*uv)/det
    inside = good[:, None] & (s >= 0) & (t >= 0) & (s+t <= 1)
    plane = dot(p-a, frame[:, None, :, 2, :])
    best = np.where(inside, plane*plane, np.inf)
    w = np.stack((1-s-t, s, t), axis=-1)
    for start, end, i, j in ((a, b, 0, 1), (b, c, 1, 2), (c, a, 2, 0)):
        edge = end-start
        f = np.clip(dot(p-start, edge)/np.maximum(dot(edge, edge), 1.e-40), 0., 1.)
        d = p-start-f[..., None]*edge
        dist = dot(d, d)
        improve = dist < best
        best[improve] = dist[improve]
        w[improve] = 0.
        w[..., i][improve] = 1.-f[improve]
        w[..., j][improve] = f[improve]
    row, col = np.indices(points.shape[:-1])
    face = np.argmin(best, axis=2)
    bary = w[row, col, face]
    distance = np.sqrt(best[row, col, face])
    ambiguous = ~good[row, face]
    ties = best <= (distance[..., None]+1.e-9)**2
    ties[row, col, face] = False
    i, j, other = np.where(ties)
    if len(other):
        first = face[i, j]
        shared = (faces[first, :, None] == faces[other, None, :]).any(axis=2).sum(axis=1)
        common = (shared == 1) | (shared == 2)
        same = norm(sample(triangles[i, first], bary[i, j])
                    - sample(triangles[i, other], w[i, j, other])) < 1.e-8
        parallel = dot(frame[i, first, 2], frame[i, other, 2]) > .99999
        # A near tie on either side of a triangulation edge is still unique
        # on a locally flat sheet. Check that the edge directions oppose.
        rev = np.zeros(len(first), dtype=bool)
        for u in range(3):
            for v in range(3):
                rev |= ((faces[first, u] == faces[other, (v+1)%3])
                        & (faces[first, (u+1)%3] == faces[other, v]))
        same_sheet = rev & (shared == 2) & (dot(frame[i, first, 2], frame[i, other, 2]) > .9999999)
        consistent = common & parallel & (same | same_sheet)
        np.logical_or.at(ambiguous, (i, j), ~(good[i, other] & consistent))
    return face, bary, distance, ambiguous


def tangent_axis(n):
    x = np.broadcast_to([1., 0., 0.], n.shape).copy()
    x[abs(n[..., 0]) > .95] = [0., 1., 0.]
    return unit(x-dot(x, n)[..., None]*n)


def track(points, surface, target, faces, radius, band=.0005):
    """Input shapes [steps, points, 3] and [steps, body vertices, 3]."""
    p, obs, goal = (np.asarray(a, dtype=float) for a in (points, surface, target))
    faces = np.asarray(faces)
    require(p.ndim == obs.ndim == 3 and p.shape[-1] == obs.shape[-1] == 3
            and obs.shape == goal.shape and len(p) == len(obs) and len(p) > 0
            and faces.ndim == 2 and faces.shape[1] == 3 and len(faces) > 0
            and np.all((faces >= 0) & (faces < obs.shape[1]))
            and all(np.isfinite(a).all() for a in (p, obs, goal)), "Invalid input surfaces")
    batch = max(1, 120000//(p.shape[1]*len(faces)))
    blocks = [nearest(p[i:i+batch], obs[i:i+batch], faces) for i in range(0, len(p), batch)]
    face, w, d, bad = [np.concatenate(x) for x in zip(*blocks)]
    idx = faces[face]
    rows = np.arange(len(p))[:, None, None]
    tri = obs[rows, idx]
    x = sample(tri, w)
    displacement = x-sample(goal[rows, idx], w)
    local, good = basis(tri)
    normal = local[..., 2, :]
    side = np.sign(dot(p-x, normal))
    gap = d-radius
    reason = np.full(d.shape, "", dtype="U16")
    reason[(abs(dot(p-x, normal)) < d*.01) | (d < 1.e-12)] = "grazing"
    reason[bad] = "ambiguous"
    reason[gap > band] = "away"
    reason[~good] = "degenerate"
    valid = reason == ""
    proxy_n = dot(displacement, normal)*side
    proxy_t = norm(displacement-(proxy_n*side)[..., None]*normal)
    proxy_n[bad | ~good | (side == 0)] = np.nan
    proxy_t[bad | ~good] = np.nan

    # Evaluate the *old* triangle and old material coordinates at the new
    # instant. Rotate the initial cloth-to-surface offset with that triangle.
    moved = obs[rows[1:], idx[:-1]]
    end, ok = basis(moved)
    prior = np.einsum(
        "...ij,...j->...i", local[:-1], p[:-1]-x[:-1])
    delta = p[1:]-sample(moved, w[:-1])-sample(end, prior)
    n_end = end[..., 2, :]
    delta -= n_end*dot(delta, n_end)[..., None]
    common = (idx[1:, :, :, None] == idx[:-1, :, None, :]).any(axis=3).sum(axis=2)
    issues = reason[1:].copy()
    issues[(~valid[:-1]) & valid[1:]] = "restart"
    pair = valid[1:] & valid[:-1]
    issues[pair & (common < 2)] = "nonadjacent"
    issues[pair & (dot(normal[1:], n_end) < .95)] = "fold"
    issues[pair & ((dot(normal[:-1], n_end) <= 0) | (side[1:] != side[:-1]))] = "flip"
    issues[pair & ~ok] = "degenerate"
    reason[1:] = issues
    reason[0, valid[0]] = "start"

    # Carry the first tangent by the face motion and the shortest normal
    # rotation across an edge. Restart at every break. No score spans a gap.
    axis = tangent_axis(normal)
    increments = np.full((*d.shape, 2), np.nan)
    net = np.zeros_like(increments)
    path = np.zeros_like(d)
    segment = np.zeros_like(face)
    segment[0] = valid[0]
    serial = segment[0].copy()
    for i, status in enumerate(issues):
        carry = status == ""
        serial += valid[i+1] & ~carry
        segment[i+1, valid[i+1]] = serial[valid[i+1]]
        if not carry.any():
            continue
        du = np.einsum("pij,pj->pi", local[i, carry], axis[i, carry])
        e = unit(sample(end[i, carry], du))
        n, m = n_end[i, carry], normal[i+1, carry]
        # For a vector e tangent to n, the minimal rotation n -> m
        # is e - (n+m) * dot(e,m)/(1+dot(n,m)).
        axis[i+1, carry] = unit(e-(n+m)*(dot(e, m)/(1+dot(n, m)))[:, None])
        inc = np.stack((dot(e, delta[i, carry]), dot(np.cross(n, e), delta[i, carry])), axis=1)
        increments[i+1, carry] = inc
        net[i+1, carry] = net[i, carry]+inc
        path[i+1, carry] = path[i, carry]+norm(inc)
    path[~valid] = np.nan
    net[~valid] = np.nan
    return dict(face=face, w=w, gap=gap, ambiguous=bad, reason=reason, segment=segment, delta=increments,
                net=net, path=path, proxyNormal=proxy_n, proxyTangent=proxy_t, side=side)


def membership(z, vertices):
    """Use the solver mapping for combined jobs. Never merge local point IDs."""
    j = z.job
    if not j["clothId"].startswith("pair-"):
        return [(j["clothId"], i) for i in vertices]
    m = read_json(z.root.parent/"mapping.json")
    require(m["combinedInputHash"] == j["inputHash"] and m["combinedTopologyHash"] == j["topologyHash"],
            "Wrong joint mapping")
    result = []
    for i in vertices:
        owners = [b for b in m["members"] if b["vertexBase"] <= i < b["vertexBase"]+b["vertexCount"]]
        require(len(owners) == 1, "Missing or overlapping member")
        one = owners[0]
        result.append((one["clothId"], i-one["vertexBase"]))
    return result


def measure(z, vertices, body, band_mm=.5):
    require(len(vertices) and len(set(vertices)) == len(vertices)
            and min(vertices) >= 0 and max(vertices) < z.job["vertexCount"], "Invalid vertices")
    p = z.job["physics"]
    require(0 <= body < len(p["colliders"]) and np.isfinite(band_mm) and band_mm >= 0,
            "Invalid body or band")
    require(not p.get("secondMaterial"), "Use a separate recording for each material")
    radius = p["colliders"][body]["radius"] + .5*p["material"]["thickness"]
    return track(z.cloth[:, vertices], z.observed[body], z.target[body], z.faces[body],
                 radius, band_mm*.001)


def tables(z, vertices, body, result, folder, support=None, grab=None):
    folder = Path(folder)
    membership_map = membership(z, vertices)
    sub = z.job["physics"]["substeps"]
    first = z.job["startFrame"]
    body_id = z.job["physics"]["colliders"][body]["id"]
    areas = z.areas()
    drives = {}
    for channel, ids, weights, strength, target in z.drives():
        if channel["kind"] != "grab" or (grab is not None and channel["id"] != grab):
            continue
        for j, v in enumerate(ids):
            if v not in vertices:
                continue
            require(v not in drives, "Use --grab to select one of the overlapping Grab channels")
            error = norm(z.cloth[:, v]-target[:, j])
            drives[v] = channel["id"], weights[j], strength, error
    if grab is not None:
        require(bool(drives), "No such Grab channel on these points")
    if support is not None:
        require(z.stride == 1 and support.shape == (len(z.observed), len(z.steps), z.cloth.shape[1]),
                "Missing step support")
    folder.mkdir(parents=True, exist_ok=False)
    with (folder/"points.csv").open("x", newline="", encoding="utf8") as f, \
         (folder/"segments.csv").open("x", newline="", encoding="utf8") as summary:
        write = csv.writer(f)
        segments = csv.writer(summary)
        base = ["job", "cloth", "vertex", "collider"]
        write.writerow(base+["step", "frame", "substep", "stride", "face", "b0", "b1", "b2",
                            "side", "gapMm", "ambiguous", "normalSupport", "segment", "status", "duMm", "dvMm",
                            "netUMm", "netVMm", "pathMm", "proxyNormalMm", "proxyTangentMm",
                            "grab", "weight", "areaMm2", "strength", "grabErrorMm"])
        segments.writerow(base+["segment", "firstStep", "lastStep", "seconds", "pathMm", "netMm",
                                "netUMm", "netVMm", "endReason"])
        steps = z.steps
        mm = {k: 1000*result[k] for k in ("gap", "delta", "net", "path", "proxyNormal", "proxyTangent")}

        def val(f):
            return "%.12g" % f if np.isfinite(f) else ""

        for j, vertex in enumerate(vertices):
            key = [z.job["jobId"], *membership_map[j], body_id]
            for i, step in enumerate(steps):
                extra = [""]*5
                if vertex in drives:
                    name, weight, strength, error = drives[vertex]
                    extra = [name, val(weight), val(1.e6*areas[vertex]*weight), val(strength[i]),
                             val(1000*error[i]) if strength[i]*weight > 0 else ""]
                support_value = ""
                if support is not None and 0 < i < len(steps)-1:
                    support_value = int(support[body, i, vertex])
                write.writerow(key+[step, first+step/sub, step%sub, z.stride, result["face"][i, j],
                                    *map(val, result["w"][i, j]), int(result["side"][i, j]),
                                    val(mm["gap"][i, j]), int(result["ambiguous"][i, j]), support_value, result["segment"][i, j],
                                    result["reason"][i, j] or "tracked", *map(val, mm["delta"][i, j]),
                                    *map(val, mm["net"][i, j]), val(mm["path"][i, j]),
                                    val(mm["proxyNormal"][i, j]), val(mm["proxyTangent"][i, j]), *extra])
            for serial in np.unique(result["segment"][:, j]):
                if not serial:
                    continue
                where = np.flatnonzero(result["segment"][:, j] == serial)
                a, b = where[0], where[-1]
                reason = "end" if b+1 == len(steps) else result["reason"][b+1, j]
                net = mm["net"][b, j]
                segments.writerow(key+[serial, steps[a], steps[b], val((b-a)*z.dt),
                                       val(mm["path"][b, j]), val(norm(net)), *map(val, net), reason])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--body", type=int, required=True)
    parser.add_argument("--vertices", nargs="+", type=int, required=True)
    parser.add_argument("--grab")
    parser.add_argument("--band-mm", type=float, default=.5)
    parser.add_argument("--support", action="store_true", help="Recompute swatch support from the trace")
    a = parser.parse_args()
    z = capture(a.job_directory, a.trace)
    result = measure(z, a.vertices, a.body, a.band_mm)
    support = None
    if a.support:
        require(a.trace is not None, "Need load trace")
        from force_audit import check_features
        support = check_features(z, a.trace/"features.bin")["touching"]
    tables(z, a.vertices, a.body, result, a.output, support, a.grab)


if __name__ == "__main__":
    main()
