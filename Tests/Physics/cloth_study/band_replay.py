"""Compare the reach of each F29 target to a fully sampled slot replay.

Only for the 41 x 10 extruded inner strip. All lengths in the output
are in millimetres. This does not impose hard limits on the solver.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

from band_reach import norm, path_samples, reach, rectangle, stretches
from force_audit import check_features, effective_resistance
from slot_targets import band, brush, check_controls, check_reference, verify
from study_trace import capture, read_json, require, stream

ROWS = 10
VERTICES = 410
CENTER = 203
CAPS = (1., 1.01, 1.02, 1.03, 1.05)


def contacts(file, n):
    with file.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = {(i, j) for i in range(1, n+1) for j in range(2)}
    require(len(rows) == len(expected) and
            {(int(r["step"]), int(r["collider"])) for r in rows} == expected,
            "Incomplete probe margins")
    return {k+"MinMm": 1.e3*min(float(r[k+"_margin_m"]) for r in rows) for k in ("proxy", "target")}


def geometry(z, first):
    j = z.job
    p = j["physics"]
    require(p["initialState"] == "rest" and p["restFrame"] == j["startFrame"] == 0
            and z.stride == 1 and j["endFrame"] == 76 and j["fps"] == 24, "Unexpected replay")
    rest = stream(z.root, j["samples"])[0].astype(float)*1.e3
    pins = np.asarray(p["fixedWorldVertices"])
    local = pins[(pins >= first) & (pins < first+VERTICES)]-first
    require(np.array_equal(np.sort(local), np.r_[0:10, 400:410]), "Unexpected fixed vertices")
    require(np.array_equal(rest, z.cloth[0]*1.e3), "Initial and material poses differ")
    fixed = norm(z.cloth[:, pins]*1.e3-rest[pins]).max()
    require(fixed < 1.e-8, "Fixed anchors moved")
    ids = stream(z.root, j["triangles"], "<u4").astype(int)-first
    own = (ids >= 0) & (ids < VERTICES)
    require(np.all(own.any(axis=1) == own.all(axis=1)), "Triangle crosses garments")
    tri = ids[own.all(axis=1)]
    x = z.cloth[:, first:first+VERTICES]*1.e3
    return x, tri, rectangle(x[0], tri, ROWS), fixed


def inspect_at_hold(x, tri, uv, ids, weights, q, actual, hit):
    r = reach(x[0], uv, ROWS, ids, q)
    require(r.exact.all(), "One opposing pair did not certify the full projection")
    peak = stretches(uv, tri, actual)
    observed = reach(x[0], uv, ROWS, ids, actual[ids])
    require(observed.ratio.max() <= peak.max()+1.e-8, "Inconsistent measured stretch")
    points = []
    for i, v in enumerate(ids):
        pin = int(r.pin[i])
        samples = path_samples(uv, tri, v, pin)
        L = norm(uv[v]-uv[pin])
        chord = norm(actual[v]-actual[pin])
        segments = norm(np.diff(samples@x[0], axis=0))
        lengths = norm(np.diff(samples@actual, axis=0))
        require(abs(segments.sum()-L) < 1.e-7 and lengths.sum() >= chord-1.e-8
                and lengths.sum() <= peak.max()*L+1.e-7, "Broken material line")
        axis = int(v % ROWS)
        same = [axis, VERTICES-ROWS+axis]
        record = dict(point=v, weight=weights[i], pin=pin, restMm=L, targetChordMm=norm(q[i]-x[0, pin]),
                      requiredRatio=r.ratio[i], acceptedChordMm=chord, materialLineMm=lengths.sum(),
                      sameRowMm=norm(q[i]-x[0, same]).sum(), missBoundMm=r.distance[i],
                      observedRatio=observed.ratio[i], errorMm=norm(actual[v]-q[i]), hit=int(hit[i]))
        for name, v3 in (("target", q[i]), ("adjust", r.projection[i]-q[i]), ("actual", actual[v])):
            record.update({name+a+"Mm": d for a, d in zip("XYZ", v3)})
        points.append(record)
    return points


def first_true(flag, start, sub):
    indices = np.flatnonzero(flag)
    return (indices[0]+start)/sub if len(indices) else None


def windows(x, tri, uv, ids, target, strength, hit, steps, sub):
    m = list(ids).index(CENTER)
    q = target[steps]
    err = norm(q-x[steps][:, ids])
    peak = stretches(uv, tri, x[steps])
    local = np.isin(tri, ids).any(axis=1)
    require(local.any() and not local.all(), "Expected a local brush")
    r = reach(x[0], uv, ROWS, ids, q)
    require(r.exact.all(), "Need a multi-pin projection")
    over = r.ratio > 1.+1.e-9
    require(np.array_equal(over, r.distance > 1.e-7), "Inconsistent reach flags")
    records = []
    bounds = []
    for i, k in enumerate(steps):
        active = strength[k] > 0
        records.append(dict(step=k, frame=k/sub, forceStep=k+1, strength=strength[k],
                            bindCenterMm=err[i, m] if i == 0 else None,
                            bindPeakMm=err[i].max() if i == 0 else None, centerRatio=r.ratio[i, m],
                            centerBoundMm=r.distance[i, m], centerHit=int(hit[k, m]),
                            centerErrorMm=err[i, m] if active else None, requiredPoints=over[i].sum(),
                            maxRatio=r.ratio[i].max(), maxBoundMm=r.distance[i].max(),
                            maxBoundPoint=ids[r.distance[i].argmax()] if over[i].any() else None,
                            peakErrorMm=err[i].max() if active else None,
                            worst=ids[err[i].argmax()] if active else None,
                            countHit=hit[k].sum(), points=" ".join(map(str, ids[hit[k]])),
                            principal=peak[i].max(), brushPrincipal=peak[i, local].max(),
                            brushP95=np.percentile(peak[i, local], 95)))
    for cap in CAPS:
        b = r if cap == 1. else reach(x[0], uv, ROWS, ids, q, cap)
        require(b.exact.all(), "Closest pair projection violates another pin")
        high = b.ratio > cap+1.e-9
        bounds.append(dict(cap=cap,
                           firstAny=first_true(high.any(1), steps[0], sub),
                           firstCenter=first_true(high[:, m], steps[0], sub),
                           firstAll=first_true(high.all(1), steps[0], sub),
                           count42=high[-1].sum(), bound42Mm=b.distance[-1, m],
                           maxBound42Mm=b.distance[-1].max()))
    return records, bounds


def measure(source, trace, tip, alternate=None, reference=None, baseline=None):
    """Verify the source before using its member IDs for an alternate target stream."""
    job = source
    if alternate is not None:
        require(reference is not None, "Specify the matching original target job")
        verify(source, reference, alternate)
        job = alternate
    z = capture(job, trace)
    require(not (trace.parent/"trace-log"/"anchor.in").exists(), "Use a plain model")
    p = z.job["physics"]
    sub = p["substeps"]
    ids, weights, cols = brush(source)
    first = band(source)
    x, tri, uv, fixed = geometry(z, first)
    m = list(ids).index(CENTER)
    body, = [k for k, b in enumerate(p["colliders"]) if b["id"] == tip]
    target = stream(job, z.job["driveStreams"]["targets"])[:, cols].astype(float)*1.e3
    drive, = [entry for entry in z.drives() if entry[0]["kind"] == "grab"]
    begin, hold, end = 29*sub, 32*sub, 42*sub
    require(drive[3][begin] == 0 and np.all(drive[3][hold:end+1] == 1), "Changed hold window")
    path = trace/"features.bin"
    hit = check_features(z, path)["touching"][body][:, ids+first]
    live = hit[hold:end+1]
    steps = np.arange(begin, end+1)
    samples, bounds = windows(x, tri, uv, ids, target, drive[3], hit, steps, sub)
    points = inspect_at_hold(x, tri, uv, ids, weights, target[end], x[end], hit[end])
    movements = norm(np.diff(x[42*sub::sub, CENTER], axis=0))
    velocity = norm(np.diff(x[end:, ids], axis=0))*sub
    worst_step, worst_point = np.unravel_index(velocity.argmax(), velocity.shape)
    cases = samples[hold-begin:]
    interval = samples[-1]
    center_steps = steps[hit[steps, m]]
    summary = dict(inputHash=z.job["inputHash"], memberFirst=first, actualKappa=effective_resistance(z, path),
                   substeps=sub, gain=drive[0].get("grabStiffness", 1.), steps=z.info["steps"],
                   peakNewton=z.info["peakNewton"], fixedMm=fixed, lengthMm=uv[-1, 0],
                   startErrorMm=samples[0]["bindPeakMm"], holdCenterMm=max(v["centerErrorMm"] for v in cases),
                   holdPeakMm=max(v["peakErrorMm"] for v in cases), samples=len(live),
                   centerHit=live[:, m].sum(), brushHit=live.any(axis=1).sum(), pointHit=live.any(axis=0).sum(),
                   centerLast=center_steps[-1]/sub if len(center_steps) else None,
                   centerRuns=len(np.flatnonzero(np.diff(np.r_[False, live[:, m]].astype(int)) > 0)),
                   firstOver=bounds[0]["firstAny"], firstCenter=bounds[0]["firstCenter"],
                   centerBoundMm=interval["centerBoundMm"], maxBoundMm=interval["maxBoundMm"],
                   count42=interval["requiredPoints"], center42Mm=interval["centerErrorMm"],
                   worst42=interval["worst"], peak42Mm=interval["peakErrorMm"],
                   near42=interval["brushPrincipal"], nearP95=interval["brushP95"],
                   all42=interval["principal"], points42=interval["points"],
                   releasePeakMm=movements.max(), releaseFrame=movements.argmax()+43,
                   subCenterPeak=velocity[:, m].max(), subCenterFrame=(end+1+velocity[:, m].argmax())/sub,
                   subPeak=velocity.max(), subFrame=(end+1+worst_step)/sub, subPoint=ids[worst_point],
                   **contacts(trace/"contact.csv", len(x)-1))
    if baseline is not None:
        base, trace_b = baseline
        check_reference(source, base, tip)
        other = capture(base, trace_b)
        b = band(base)
        check_controls(z.info, other.info)
        require(not (trace_b.parent/"trace-log"/"anchor.in").exists()
                and other.dt == z.dt and other.stride == z.stride
                and np.array_equal(other.cloth[0, b:b+410]*1.e3, x[0]), "Mismatched no-tip trace")
        offset = 410 if not first else 0
        base_offset = 410 if not b else 0
        outer = z.cloth[:, offset:offset+1271]
        ref = other.cloth[:, base_offset:base_offset+1271]
        require(np.array_equal(outer[0], ref[0]), "Wrong outer reference pose")
        full = norm(outer[52*sub:, 620]-ref[52*sub:, 620])*1.e3
        rim = full[::sub]
        base_info = read_json(trace_b.parent/"summary.json")
        require(base_info["inputHash"] == other.job["inputHash"], "Baseline trace identity")
        summary.update(rimPeakMm=rim.max(), rimFrame=52+rim.argmax(), rimFinalMm=rim[-1],
                       rimStepMm=full.max(), rimStepFrame=52+full.argmax()/sub,
                       rimKappa=base_info["effectiveResistance"])
    return dict(summary=[summary], samples=samples, caps=bounds, points=points)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("source", "trace", "output"):
        cli.add_argument(k, type=Path)
    cli.add_argument("--tip", required=True, help="UUID of the animated tip")
    cli.add_argument("--baseline", nargs=2, type=Path, metavar=("JOB", "TRACE"))
    cli.add_argument("--alternate", type=Path, help="Replay job created by slot_targets.py")
    cli.add_argument("--reference", type=Path, help="Source of the transferred targets")
    a = cli.parse_args()
    result = measure(a.source, a.trace, a.tip, a.alternate, a.reference, a.baseline)
    a.output.mkdir(parents=True)
    for key, rows in result.items():
        with (a.output/(key+".csv")).open("x", newline="", encoding="utf-8-sig") as dest:
            writer = csv.DictWriter(dest, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
