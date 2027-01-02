"""Rebuild the physical anchor forces and BDF1 balance from accepted positions.

Only for simple, initially free uniform swatches without ambiguous PTs.
Mixed EE/PE/PP contacts and reversed PTs retain the production response.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from force_audit import by_step, capture, dot, forces, length, require


def basis(tri):
    e, g = tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]
    u = e/length(e)[:, None]
    n = np.cross(e, g)
    n /= length(n)[:, None]
    return u, np.cross(n, u), n


def tangential(vectors, n):
    return vectors-dot(vectors, n)[:, None]*n


def audit(t, trace_dir, run_dir, moving=True, bridge=True, delta=.00005):
    """Returns a summary and the corrected per-step quantities."""
    require(not (run_dir/"watch-anchors.csv").exists(), "Watch-only records are not contact forces")
    require(math.isfinite(delta) and delta > 0., "Invalid yield displacement")
    details = []
    b, results = forces(t, trace_dir/"features.bin", details)
    events = np.loadtxt(run_dir/"anchor-pairs.csv", delimiter=",", skiprows=1, ndmin=2)
    steps = np.loadtxt(run_dir/"accepted-anchors.csv", delimiter=",", skiprows=1, ndmin=2)
    nc = t.job["vertexCount"]
    parts = t.job["physics"]["colliders"]
    count = len(t.cloth)
    require(np.array_equal(steps[:, 0], np.arange(1, count)), "Missing or repeated anchor commit")
    require(not steps[:, 9].any(), "Ambiguous points require a separate audit")
    require(len(events) == steps[:, 6].sum(), "Enable pair logging")
    candidates = [p for p in details if p["primitive"][0] == 0]
    require(bool(candidates) and len(events) > 0, "No active anchors")
    d = {k: np.concatenate([p[k] for p in candidates], axis=0) for k in candidates[0]}
    use = (d["ids"][:, 0] < nc) & (d["limit"] > 0.)
    ix = np.nonzero(use)[0]
    key = np.column_stack((d["step"][use], d["body"][use], d["ids"][use, 0]))
    order = np.lexsort(key.T)
    ix = ix[order]
    ev = events[np.lexsort(events[:, :3].T)]
    require(np.array_equal(key[order], ev[:, :3]), "Unmatched PT identity")
    require(not np.any(np.all(np.diff(key[order], axis=0) == 0, axis=1)), "Duplicate pair")
    k, body, p = ev[:, :3].astype(int).T
    start = nc+np.cumsum([0]+[b["vertexCount"] for b in parts[:-1]])
    ids = d["ids"][ix, 1:]
    require(np.array_equal(ids, start[body, None]+ev[:, 3:6]), "Face order mismatch")
    x = np.concatenate([t.cloth, *t.observed], axis=1)
    tri0 = x[k[:, None]-1, ids]
    tri1 = x[k[:, None], ids]
    u, v, n = basis(tri0)
    a, b1, n1 = basis(tri1)
    weights = -d["weights"][ix, 1:]
    cap = d["limit"][ix]
    off0 = t.cloth[k-1, p]-np.einsum("ij,ijk->ik", weights, tri0)
    off1 = t.cloth[k, p]-np.einsum("ij,ijk->ik", weights, tri1)
    side = np.sign(dot(n, off0))
    require(np.array_equal(side, ev[:, 8]), "Side mismatch")
    thickness = .5*t.job["physics"]["material"]["thickness"]
    reach = np.array([.0005+thickness+q["radius"] for q in parts])
    h = side*dot(n1, off1)
    support = (h > 0) & (h < reach[body]) & (dot(n, n1) > .95)
    adjacent = np.r_[False, (k[1:] == k[:-1]+1) & (p[1:] == p[:-1]) & (body[1:] == body[:-1])]
    share = np.sum(ids[:, :, None] == np.roll(ids, 1, axis=0)[:, None, :], axis=(1, 2))
    inherit = (adjacent & np.roll(support, 1) & (side == np.roll(side, 1)) &
               (dot(n, np.roll(n1, 1, axis=0)) > .99999))
    src = np.where(inherit & (share == 3), 1, np.where(inherit & (share == 2) & bridge, 2, 0))
    require(np.array_equal(src, ev[:, 9]), "Unexpected carry or migration")
    if moving:
        inc = ((dot(a, off1)-dot(u, off0))[:, None]*a+
               (dot(b1, off1)-dot(v, off0))[:, None]*b1)
    else:
        inc = tangential(off1-off0, n)
    # Follow the physical recurrence in world space using only accepted
    # positions. Never use the logged pending or accepted elastic offsets.
    elastic = np.zeros_like(off0)
    trial = np.zeros_like(off0)
    for r in np.split(np.argsort(k), np.cumsum(np.bincount(k, minlength=count))[1:-1]):
        if not len(r):
            continue
        prior = elastic[r-1]*(src[r, None] != 0)
        if moving:
            prior = dot(u[r], prior)[:, None]*a[r]+dot(v[r], prior)[:, None]*b1[r]
        else:
            prior = tangential(prior, n[r])
        trial[r] = prior+inc[r]
        elastic[r] = trial[r]*(delta/np.maximum(delta, length(trial[r])))[:, None]
    actual = -elastic*(cap/delta)[:, None]
    plastic = cap*np.maximum(0., length(trial)-delta)
    energy = .5*cap*dot(elastic, elastic)/delta
    correction = actual-d["shear"][ix]
    lf = len(parts)*count
    changed = by_step(body*count+k, correction, lf).reshape(-1, count, 3)
    arm = t.cloth[k, p]
    torque = by_step(body*count+k, np.cross(arm, correction), lf).reshape(-1, count, 3)
    b["friction"] += changed
    b["torqueF"] += torque
    results["residual"] += changed.sum(axis=0)
    results["torque"] += torque.sum(axis=0)-np.cross(results["center"], changed.sum(axis=0))
    summary = dict(pairs=len(k), changed=int((src == 2).sum()), peakLimitErrorN=float(abs(cap-ev[:, 10]).max()),
                   peakBetaError=float(abs(weights[:, 1:]-ev[:, 6:8]).max()),
                   peakForceErrorN=float(length(actual-ev[:, 17:20]).max()),
                   peakElasticErrorM=float(abs(length(elastic)-length(ev[:, 15:17])).max()),
                   coneExcessN=float(np.maximum(0., length(actual)-cap).max()),
                   peakPlasticErrorJ=float(abs(by_step(k, plastic, count)[1:]-steps[:, 19]).max()),
                   peakStoredErrorJ=float(abs(by_step(k, energy, count)[1:]-steps[:, 20]).max()),
                   imbalanceN=t.info["peakPairImbalanceN"], peakTorqueNm=float(length(results["torque"][1:-1]).max()),
                   peakResidualN=float(length(results["residual"][1:-1]).max()),
                   p95ResidualN=float(np.percentile(length(results["residual"][1:-1]), 95)))
    require(np.all(np.isfinite(list(summary.values()))), "Non-finite summary")
    return summary, b, results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("job", "trace", "run"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--fixed", action="store_true")
    cli.add_argument("--no-bridge", action="store_true")
    cli.add_argument("--delta", type=float, default=.00005)
    arg = cli.parse_args()
    print(json.dumps(audit(capture(arg.job, arg.trace), arg.trace, arg.run, not arg.fixed, not arg.no_bridge,
                           arg.delta)[0], indent=2))
