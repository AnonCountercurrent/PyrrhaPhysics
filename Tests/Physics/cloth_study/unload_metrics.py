"""Read back the two-layer release tests using the same physical points.

Job and baseline are two combined simulation directories. Supply no
trace for the Worker outputs recorded with --record-substeps. Supply
both private load traces to include per-vertex support.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

from band_reach import norm
from band_replay import contacts
from force_audit import check_features, effective_resistance, resistance_from_log
from slot_targets import band, brush, check_controls, check_reference
from study_trace import area_weights, capture, cloth_steps, read_json, require, stream


def recorded(job):
    """Only the matching published member recordings can be joined."""
    m = read_json(job.parent/"mapping.json")
    band(job)
    parts = []
    for row in sorted(m["members"], key=lambda r: r["vertexBase"]):
        root = job.parents[1]/row["jobId"]
        doc = read_json(root/"result.json")
        require(all(row[k] == doc[k] for k in ("jobId", "inputHash", "topologyHash", "clothId", "vertexCount")),
                "Wrong member recording")
        parts.append(cloth_steps(root))
    return np.concatenate(parts, axis=1).astype(float)


def read_poses(source, trace, tip=None):
    j = read_json(source/"job.json")
    if trace is None:
        return recorded(source), None, resistance_from_log(source.parent/"engine.log")
    z = capture(source, trace)
    require(not (trace.parent/"trace-log"/"anchor.in").exists(), "Unexpected anchor model")
    path = trace/"features.bin"
    hits = None
    if tip is not None:
        index, = [i for i, item in enumerate(j["physics"]["colliders"]) if item["id"] == tip]
        hits = check_features(z, path)["touching"][index]
    return z.cloth, hits, effective_resistance(z, path)


def check_steps(path, steps):
    with (path/"steps.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    require([int(r["step"]) for r in rows] == list(range(1, steps+1)), "Incomplete solver log")
    require(max(float(r["fixed_error_m"]) for r in rows) == 0, "Fixed vertex error")
    return max(int(r["iterations"]) for r in rows)


def loads(target, pos, coefficient, strength):
    """Sum magnitudes separately from the magnitude of the resultant.

    End-of-step spring force dotted with actual motion is a discrete
    work estimate for this one drive, not a total energy measurement.
    """
    require(target.shape == pos.shape == (len(strength), len(coefficient), 3)
            and (coefficient > 0).all() and np.isfinite(coefficient).all()
            and (strength >= 0).all() and (strength <= 1).all(), "Invalid Grab samples")
    f = (target-pos)*coefficient[None, :, None]*strength[:, None, None]
    pull = norm(f).sum(axis=1)
    net = norm(f.sum(axis=1))
    work = np.r_[0., np.einsum("tij,tij->t", f[1:], np.diff(pos, axis=0))]
    require(np.isfinite(work).all() and (net <= pull+1.e-12).all(), "Invalid reconstructed force")
    return pull, net, work


def outer_motion(outer, reference, sub):
    """Measure the original 620-point and far-edge probes and wider controls.

    Signed upward displacement at the second highest of the 20 far
    points follows slot_release.py. Windowed 3D norms on the entire
    opening and outer sheet guard against moving the peak off center.
    """
    require(sub in (4, 8) and outer.shape == reference.shape == (76*sub+1, 1271, 3),
            "Wrong outer sheet or time sampling")
    delta = (outer.astype(float, copy=False)-reference)*1.e3
    require(np.isfinite(delta).all() and not delta[0].any(), "Invalid reference geometry")
    far = [31*i for i in range(41) if abs(i-20) > 10]
    lift = np.sort(delta[:, far, 1], axis=1)[:, -2]
    distance = norm(delta)
    rim = distance[:, 620]
    opening = distance[:, ::31]
    edge = opening.max(axis=1)
    sheet = distance.max(axis=1)
    start = 52*sub
    te = start+edge[start:].argmax()
    ts = start+sheet[start:].argmax()
    result = dict(edgeMm=edge[te], edgeAt=te/sub, edgePoint=31*opening[te].argmax(),
                  edgeFrameMm=edge[start::sub].max(), sheetMm=sheet[ts], sheetAt=ts/sub,
                  sheetPoint=distance[ts].argmax(), sheetFrameMm=sheet[start::sub].max(),
                  farLiftFrameMm=lift[::sub].max(), farLiftStepMm=lift.max(), farLiftAt=lift.argmax()/sub)
    return result, rim, edge, sheet


def measure(source, base, tip, trace=None, base_trace=None):
    require((trace is None) == (base_trace is None), "Supply both traces or neither")
    j, b = [read_json(src/"job.json") for src in (source, base)]
    p = j["physics"]
    sub = p["substeps"]
    dt = 1./(j["fps"]*sub)
    require((j["startFrame"], j["endFrame"], j["fps"]) == (0, 76, 24)
            and all(j[k] == b[k] for k in ("startFrame", "endFrame", "fps"))
            and p["initialState"] == "rest" and not p.get("secondMaterial")
            and b["physics"]["substeps"] == sub and len(b["physics"]["colliders"]) == 1,
            "Use the paired slot job and its matching no-tip baseline")
    a, o = band(source), band(base)
    outer_first, outer_base = (410 if x == 0 else 0 for x in (a, o))
    local, weight, cols = brush(source)
    center = list(local).index(203)
    c, = [i for i, d in enumerate(p["drives"]) if d["kind"] == "grab"]
    drive = p["drives"][c]
    fields = j["driveStreams"]
    g = stream(source, fields["strengths"])[:, c].astype(float)
    check_reference(source, base, tip)
    if trace is not None:
        check_controls(read_json(trace/"study.json"), read_json(base_trace/"study.json"))
    target = stream(source, fields["targets"])[:, cols].astype(float)
    last, start = 76*sub, 42*sub
    require(np.all(g[32*sub:start+1] == 1.) and g[-1] == 0.
            and np.all(np.diff(g[start:]) <= 0.) and drive["grabStiffness"] == 2., "Unexpected fade")
    i0 = int(np.flatnonzero(g[start:] == 0)[0])+start
    x, hit, kappa = read_poses(source, trace, tip)
    y, _, ref_kappa = read_poses(base, base_trace)
    require(x.shape == y.shape == (last+1, 1681, 3)
            and np.array_equal(x[0, a:a+410], y[0, o:o+410])
            and np.array_equal(x[0, outer_first:outer_first+1271], y[0, outer_base:outer_base+1271]),
            "Mismatched rest pose")
    require(np.array_equal(x[0], stream(source, j["samples"])[0])
            and not np.diff(x[:, p["fixedWorldVertices"]], axis=0).any(), "Wrong fixed positions")
    area = area_weights(x[0], stream(source, j["triangles"], "<u4"))[local+a]
    coef = area*p["material"]["arealDensity"]*weight*p["driveFrequencyRadPerSec"]**2*drive["grabStiffness"]
    moving = x[:, local+a]
    pull, net, work = loads(target, moving, coef, g)
    require(not pull[i0:].any(), "Residual drive")
    err = norm(moving-target)*1.e3
    width, rim, edge, sheet = outer_motion(x[:, outer_first:outer_first+1271],
                                           y[:, outer_base:outer_base+1271], sub)
    speed = norm(np.diff(moving, axis=0))*(sub*1.e3)
    travel = norm(np.diff(moving[start::sub], axis=0))*1.e3
    speed_step, vertex = np.unravel_index(speed[start:].argmax(), speed[start:].shape)
    hard = None if hit is None else hit[:, local+a]
    prefix = source if trace is None else trace
    entry = slice(52*sub, None)
    release = slice(start+1, None)
    push = work[release]
    runs = np.flatnonzero(hard[start:-1].any(axis=1)) if hit is not None else []
    meta = dict(inputHash=j["inputHash"], refHash=b["inputHash"], substeps=sub, steps=last,
                kappa=kappa, baseKappa=ref_kappa, peakNewton=check_steps(prefix, last),
                basePeakNewton=check_steps(base if base_trace is None else base_trace, last),
                holdPeakMm=err[32*sub:start+1].max(),
                center42Mm=err[start, center], worst42Mm=err[start].max(),
                worst42=int(local[err[start].argmax()]), lastKey=i0/sub,
                strengthFrames=(g[start:].sum()-.5)/sub, pull42mN=pull[start]*1.e3,
                pull48mN=pull[48*sub]*1.e3, pull52mN=pull[52*sub]*1.e3,
                peakPullmN=pull[release].max()*1.e3,
                increases=int((np.diff(pull[start:i0+1]) > 1.e-8).sum()),
                totalPullmNs=pull[release].sum()*dt*1.e3,
                netWorkmJ=push.sum()*1.e3, positiveWorkmJ=push[push > 0].sum()*1.e3,
                negativeWorkmJ=push[push < 0].sum()*1.e3,
                centerStep=speed[start:, center].max(), centerFrame=(start+1+speed[start:, center].argmax())/sub,
                brushStep=speed[start:].max(), brushFrame=(start+speed_step+1)/sub, peakPoint=local[vertex],
                centerMm=travel[:, center].max(), centerAt=43+travel[:, center].argmax(),
                brushMm=travel.max(), rimMm=rim[entry].max(), rimAt=52+rim[entry].argmax()/sub,
                rimFrameMm=rim[52*sub::sub].max(), rimFinalMm=rim[-1],
                rimTailMm=rim[65*sub:].max(), bandPeakStep=norm(np.diff(x[start:, a:a+410], axis=0)).max()*sub*1.e3,
                outerPeakStep=norm(np.diff(x[start:, outer_first:outer_first+1271], axis=0)).max()*sub*1.e3,
                brushHitSteps=len(runs) if hard is not None else None,
                lastSupport=42+runs[-1]/sub if len(runs) else None, **width,
                **contacts(prefix/"contact.csv", last))
    samples = []
    for t in range(start, last+1):
        valid = hard is not None and t < last
        samples.append(dict(step=t, frame=t/sub, strength=g[t], pullmN=pull[t]*1.e3,
                            resultantmN=net[t]*1.e3, workmJ=work[t]*1.e3 if t > start else None,
                            centerErrorMm=err[t, center] if g[t] else None,
                            brushErrorMm=err[t].max() if g[t] else None,
                            centerStep=speed[t-1, center] if t > start else None,
                            brushStep=speed[t-1].max() if t > start else None,
                            centerMm=travel[t//sub-43, center] if t > start and not t % sub else None,
                            support=hard[t].sum() if valid else None, rimMm=rim[t],
                            edgeMm=edge[t], sheetMm=sheet[t]))
    return meta, samples


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("job", "baseline", "output"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--tip", required=True)
    cli.add_argument("--trace", type=Path)
    cli.add_argument("--base-trace", type=Path)
    args = cli.parse_args()
    result, samples = measure(args.job, args.baseline, args.tip, args.trace, args.base_trace)
    args.output.mkdir(parents=True)
    for name, rows in (("summary", [result]), ("steps", samples)):
        with (args.output/(name+".csv")).open("x", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
