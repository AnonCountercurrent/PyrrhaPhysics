"""Prepare one high-density garment with an empty initial self-contact band.

This is a modelling recipe for the Meridian pattern in millimetres. It must
finish before the Maya rest pose, mass and UVs are established. It never
operates on a job or a recorded mesh.
"""
import argparse
import csv
import io
from pathlib import Path
import subprocess

import numpy as np

import knit
from fitting import fit_proxy, tailor
from sampling import redistribute
from surface_net import adjacency, dot, pairs, quality, unit


def relax(tool, p, t, rim, steps, altitude, weight, rate, decay, limit):
    """Redistribute in the tangent plane, leaving rim planes in place."""
    data = p.astype("<f8").tobytes() + t.astype("<u4").tobytes() + rim.astype("u1").tobytes()
    args = len(p), len(t), steps, altitude, weight, rate, decay, limit
    result = subprocess.run([tool, *map(str, args)], input=data, stdout=subprocess.PIPE, check=True)
    out = np.frombuffer(result.stdout, "<f8").reshape(p.shape).copy()
    if not np.isfinite(out).all() or (p[rim, 1] != out[rim, 1]).any():
        raise ValueError("Invalid surface relaxation")
    return out


def pattern(tool, start):
    # First preserve density. Then retire edges that trap a few short
    # triangles despite redistributing the neighbouring samples.
    p, t, rim = start
    for cut in (1.407, 1.423, 1.451, 1.462, 1.470, 1.478, 1.484, 1.487, 1.487):
        p = relax(tool, p, t, rim, 153, 1.521, 1.65, .104, .957, .040)
        p, t, rim = redistribute(p, t, rim, cut)
    p = relax(tool, p, t, rim, 315, 1.519, 1., .12, .958, .040)
    for cut in (1.497, 1.499, 1.501, 1.501):
        p, t, rim = redistribute(p, t, rim, cut)
        p = relax(tool, p, t, rim, 232, 1.518, 1.8, .096, .957, .039)
    return p, t, rim


def armholes(p, t, rim):
    """Round only acute turns where the sleeve meets the chest and back."""
    i, j, k, l, a, b = pairs(t)
    avg = adjacency(t, rim)
    for _ in range(8):
        x, y, _ = p.T
        area = (y > 1320) & (y < 1445) & (np.abs(x) < 211) & (np.abs(x) > 132)
        u, v, w = p[t.T]
        n = unit(np.cross(v-u, w-u))
        excess = np.maximum(0., np.cos(np.deg2rad(22.)) - dot(n[a], n[b]))
        turn = np.zeros(len(p))
        for vertices in (i, j, k, l):
            np.maximum.at(turn, vertices, excess)
        scale = np.where(area, np.minimum(1., turn*9.), 0.)
        scale = np.maximum(scale, (avg @ scale)*.86)
        scale = np.maximum(scale, (avg @ scale)*.75)
        p = p + .32*(avg @ p - p)*scale[:, None]
    return p


def witness(p, first, second):
    """Distance, indices, signed barycentric weights and vector at a face pair."""
    best = np.inf
    hit = None

    def accept(indices, weights, difference):
        nonlocal best, hit
        distance = np.linalg.norm(difference)
        if distance < best:
            best = distance
            hit = indices, np.array(weights), difference

    for left, right in ((first, second), (second, first)):
        for a in left:
            for b, c in zip(right, np.roll(right, 1)):
                e = p[c] - p[b]
                s = np.clip((p[a]-p[b]) @ e / (e @ e), 0., 1.)
                accept([a,b,c], [1.,s-1,-s], p[a]-p[b]-s*e)
            b, c, d = right
            m = np.array([p[c]-p[b], p[d]-p[b]])
            x, y = np.linalg.solve(m @ m.T, m @ (p[a]-p[b]))
            if min(x,y) >= 0. and x+y <= 1.:
                accept([a,b,c,d], [1.,x+y-1,-x,-y], p[a]-p[b]-x*m[0]-y*m[1])
    for a, b in zip(first, np.roll(first, 1)):
        for c, d in zip(second, np.roll(second, 1)):
            m = np.array([p[b]-p[a], p[c]-p[d]])
            if np.linalg.det(m @ m.T) < 1e-9:
                continue
            x, y = np.linalg.solve(m @ m.T, m @ (p[c]-p[a]))
            if min(x,y) >= 0 and max(x,y) <= 1:
                accept([a,b,c,d], [1.-x,x,y-1.,-y], p[a]-p[c]+x*m[0]+y*m[1])
    return best, hit


def check(audit, *args):
    result = subprocess.run([audit, *map(str, args)], stdout=subprocess.PIPE, text=True, check=True)
    record, = csv.DictReader(io.StringIO(result.stdout))
    return record


def check_band(audit, directory, p, t, activation):
    knit.export(directory, "cloth", p, t)
    return check(audit, "--self-band", directory/"cloth", .001, activation)


def open_gaps(audit, tool, directory, p, t, rim):
    # An adequate altitude is necessary but a sharp bend can still bring
    # disjoint triangles into contact. Resolve the worst witness and retest
    # on the exact single-precision stream used by the next modelling pass.
    for _ in range(6):
        p = (p*.001).astype("<f4").astype(float)*1000
        for attempt in range(48):
            row = check_band(audit, directory, p, t, .0005015)
            if not int(row["pairs"]) or attempt == 47:
                break
            a, b = int(row["face_a"]), int(row["face_b"])
            distance, (ids, weights, delta) = witness(p, t[a], t[b])
            if distance <= 1 or abs(distance - 1000*float(row["min_within_range_m"])) > .0002:
                raise ValueError("Invalid nearest faces: " + str(row))
            correction = ((1.507-distance)/distance/(weights @ weights)) * (weights[:,None]*delta)
            correction[rim[ids], 1] = 0.
            low = quality(p, t)[0].min()
            p[ids] += correction
            if low < 1.502:
                p = relax(tool, p, t, rim, 45, 1.506, 0., .145, .84, .020)
        p = np.fromfile(directory/"cloth.xyz", "<f4").reshape(-1,3).astype(float)*1000
        band = check(audit, "--self-band", directory/"cloth", .001, .0005)
        if int(band["pairs"]) == 0 and quality(p, t)[0].min() > 1.5:
            return p
    raise ValueError("The initial self-contact band is still occupied")


def generate(dest, tool, audit, start):
    dest.mkdir(parents=True)
    p, t, rim = pattern(tool, start)
    np.savez(dest/"base.npz", p=p, t=t, boundary=rim)
    print("Pattern", len(t), "triangles", flush=True)
    q = armholes(tailor(p, t)[0], t, rim)
    for target in (1.518, 1.515, 1.512, 1.509, 1.506, 1.504):
        q = relax(tool, q, t, rim, 200, target, 1.25, .109, .973, .032)
    cloth = open_gaps(audit, tool, dest, q, t, rim)
    knit.describe("knit", cloth, t)
    base, faces, _ = knit.shape(8.23)
    body = fit_proxy(base, faces, cloth, t)
    knit.export(dest, "body0", body, faces)
    pair = check(audit, "--pair", dest/"cloth", dest/"body0")
    if not .001 < float(pair["distance_m"]) < .0015:
        raise ValueError("Unexpected clearance at the body: " + str(pair))
    print("Closest garment and upper body:", pair)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("relax", type=Path)
    parser.add_argument("audit", type=Path)
    args = parser.parse_args()
    if args.dest.exists():
        parser.error("Choose a new output directory")
    generate(args.dest, args.relax.resolve(), args.audit.resolve(), knit.shape(7.70, 2))
