"""Measure support for a pair of alternative triangulations of the same plates."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from anchor_audit import audit
from force_audit import ACTIVATION, check_features, effective_resistance, forces, length
from study_trace import capture, require, stream


def ordered(z):
    return sorted(z.target, key=lambda p: p[0,0,2])


def same_input(a, b):
    """Check every target sample even if the plate UUIDs reverse order."""
    def canonical(z):
        p = json.loads(json.dumps(z.job["physics"]))
        for c in p["colliders"]:
            c.pop("id")
            c.pop("topologyHash")
        return p
    require(a.dt == b.dt and canonical(a) == canonical(b)
            and a.job["topologyHash"] == b.job["topologyHash"]
            and np.array_equal(stream(a.root,a.job["samples"]),stream(b.root,b.job["samples"]))
            and len(a.target) == len(b.target) == 2
            and all(np.array_equal(u,v) for u,v in zip(ordered(a),ordered(b))), "Different motions")
    expected = [np.array([[0,1,2],[0,2,4],[2,3,4]]), np.array([[0,1,2],[0,2,3],[0,3,4]])]
    for z,pattern in zip([a,b],expected):
        require(all(np.array_equal(f,pattern) for f in z.faces), "Wrong topology")
        for surface in z.target:
            x = surface[0]
            u,v,w = x[pattern].transpose(1,0,2)
            oriented = np.cross(v-u,w-u)
            require(np.all(oriented[:,2] < 0) and np.all(oriented[:,:2] == 0.)
                    and np.isclose(oriented[:,2].sum()*.5, -.03), "Wrong plate area or orientation")


def partition(z, trace, moving):
    log = trace.with_name(trace.name+"-log")
    features = trace/"features.bin"
    details = []
    if moving:
        extra, b, totals = audit(z, trace, log)
        check_features(z, features, details)
    else:
        extra = {}
        b, totals = forces(z, features, details)
    n = len(z.steps)
    counts, limits, reaction = {}, {}, {}
    for typ in ("pt","reverse","ee","pe","pp"):
        counts[typ] = np.zeros(n, dtype=int)
        limits[typ] = np.zeros(n)
        reaction[typ] = np.zeros(n)
    for d in details:
        kind = ("pt","ee","pe","pp")[d["primitive"][0]]
        pos = d["limit"] > 0.
        forward = d["ids"][:,0] < z.job["vertexCount"]
        masks = [(kind,pos)] if kind != "pt" else [("pt",pos & forward),("reverse",pos & ~forward)]
        for k, mask in masks:
            j = d["step"][mask]
            counts[k] += np.bincount(j,minlength=n)
            limits[k] += np.bincount(j,d["limit"][mask]*1.e3,minlength=n)
            reaction[k] += np.bincount(j,d["shear"][mask,1]*1.e3,minlength=n)
    if moving:
        anchors = np.loadtxt(log/"anchor-pairs.csv", delimiter=",", skiprows=1, ndmin=2)
        reaction["pt"] = np.bincount(anchors[:,0].astype(int),anchors[:,18]*1.e3,minlength=n)
        require(len(anchors) == counts["pt"].sum(), "Incomplete PT partition")
    require(np.max(abs(sum(limits.values())-b["cap"].sum(0)*1.e3)) < 1.e-9, "Incomplete limit partition")
    require(np.max(abs(sum(reaction.values())-b["friction"].sum(0)[:,1]*1.e3)) < 1.e-9,
            "Incomplete reaction partition")
    return extra, b, totals, counts, limits, reaction


def release_step(records, begin, end):
    """First accepted position with both proxies outside the contact range."""
    require(len(records) == end*2, "Missing contact records")
    clearance = np.full((end+1, 2), np.nan)
    for row in records:
        step, body = int(row["step"]), int(row["collider"])
        margin = float(row["proxy_margin_m"])
        require(0 < step <= end and 0 <= body < 2 and np.isfinite(margin)
                and np.isnan(clearance[step, body]), "Invalid contact record")
        clearance[step, body] = margin
    free = (clearance > ACTIVATION).all(axis=1)
    candidates = np.flatnonzero(free[begin:])
    require(len(candidates) and candidates[0] < end-begin, "No free step after opening")
    first = begin+int(candidates[0])
    require(free[first:].all(), "Unexpected recontact")
    return first


def measure(z, trace, moving):
    sub = z.job["physics"]["substeps"]
    require(z.job["startFrame"] == 0 and z.job["endFrame"] == 139 and z.stride == 1, "Unexpected shot")
    statistics, b, totals, count, cap, force = partition(z, trace, moving)
    weight = -totals["gravity"][0,1]*1.e3
    aggregate = sum(cap.values())
    cloth_y = z.cloth[:,:,1].mean(axis=1)*1.e3
    y = cloth_y-cloth_y[0]
    y_pads = np.mean([blk[:,:,1].mean(axis=1) for blk in z.observed],axis=0)*1.e3
    rel = (y_pads-y_pads[0])-y
    with (trace/"contact.csv").open() as f:
        records = list(csv.DictReader(f))
    clear = release_step(records, 120*sub+1, len(z.steps)-1)
    total_y = b["friction"].sum(axis=0)[:,1]*1.e3
    normal_y = b["normal"].sum(axis=0)[:,1]*1.e3
    settle = slice(2*sub+1,5*sub+1)
    hold = slice(60*sub+1,115*sub+1)
    def avg(a, span):
        return float(a[span].mean())
    def first(mask):
        return int(np.argmax(mask)) if mask.any() else None
    # Normal load uses accepted positions. Friction uses the preceding step.
    require(not np.any(b["normal"][:, clear:]) and not np.any(b["check"][:, clear:])
            and not np.any(b["friction"][:, clear+1:]) and not np.any(aggregate[clear+1:]),
            "Release carries force")
    last = int(np.flatnonzero(aggregate>0)[-1])
    profile = dict(inputHash=z.job["inputHash"], substeps=sub, tolerance=z.info["velocityTolerance"],
                   smooth=z.info["frictionVelocity"], kappa=effective_resistance(z, trace/"features.bin"),
                   newton=z.info["newton"], peakNewton=z.info["peakNewton"], weight_mN=weight,
                   firstBelow20mm=first(rel>20.), firstBelow60mm=first(rel>60.),
                   lastSupport=last, firstClear=clear, minProxyMm=min(float(r["proxy_margin_m"]) for r in records)*1.e3,
                   minTargetMm=min(float(r["target_margin_m"]) for r in records)*1.e3,
                   maxTrackMm=max(float(r["tracking_m"]) for r in records)*1.e3,
                   meanInitialCap_mN=avg(aggregate,settle), initialForce_mN=avg(total_y,settle),
                   meanHoldCap_mN=avg(aggregate,hold), holdFriction_mN=avg(total_y,hold),
                   holdNormal_mN=avg(normal_y,hold), holdActive=int(np.count_nonzero(aggregate[hold])),
                   holdResidual=length(totals["residual"][hold]).max()*1.e3/weight,
                   f2Mm=y[sub*2], f15Mm=y[sub*15], liftMm=y[30*sub]-y[15*sub],
                   f30Mm=y[30*sub], f120Mm=y[120*sub], driftMm=rel[120*sub]-rel[30*sub],
                   dropAfterMm=y[120*sub]-y[-1], **statistics)
    for k in count:
        profile.update({k+"Count":avg(count[k],settle), k+"InitialCap_mN":avg(cap[k],settle),
                        k+"InitialFy_mN":avg(force[k],settle), k+"HeldFy_mN":avg(force[k],hold)})
    require(profile["minProxyMm"] > 0. and profile["minTargetMm"] > 0.
            and profile["peakNewton"] < z.info["newtonLimit"], "Incomplete or invalid run")
    events = []
    samples = sorted(set(range(1,5*sub+1)) | {k*sub for k in (8,12,15,25,30,60,90,115,120,124)}
                     | {last,last+1,120*sub+1,120*sub+2,clear,clear+1})
    for k in samples:
        event = dict(step=k,frame=k/sub,centerMm=y[k],slipMm=rel[k],cap_mN=aggregate[k],
                     fy_mN=total_y[k],ny_mN=normal_y[k],residual_mN=length(totals["residual"][k])*1.e3)
        for part in count:
            event.update({part+"Count":count[part][k],part+"Cap_mN":cap[part][k],part+"Fy_mN":force[part][k]})
        events.append(event)
    return profile, events


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("wideJob","wideTrace","diagonalJob","diagonalTrace"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--moving", action="store_true")
    args = cli.parse_args()
    wide, diag = capture(args.wideJob,args.wideTrace), capture(args.diagonalJob,args.diagonalTrace)
    same_input(wide,diag)
    for trace,item in [(args.wideTrace,wide),(args.diagonalTrace,diag)]:
        print(json.dumps(measure(item,trace,args.moving)[0],allow_nan=False))
