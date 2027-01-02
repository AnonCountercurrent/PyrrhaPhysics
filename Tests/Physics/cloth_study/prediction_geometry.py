"""Material-point comparisons of step-level traces or published frames."""
import csv
import numpy as np

from study_trace import capture, require, stream


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def first(values):
    steps = np.flatnonzero(values)
    return int(steps[0]) if len(steps) else None


def length(x):
    return np.linalg.norm(x, axis=-1)


def normals(x, faces):
    a, b, c = x[:, faces].transpose(2, 0, 1, 3)
    v = np.cross(b-a, c-a)
    m = length(v)
    require(np.all(m > 0), "Degenerate triangle")
    return v/m[:, :, None]


def differences(a, b, local, periods):
    """periods uses inclusive step numbers. Sample angular differences at frame boundaries."""
    x, y = a.cloth, b.cloth
    require(x.shape == y.shape and np.array_equal(x[0], y[0]) and a.dt == b.dt,
            "Different initial samples")
    require(len(a.target) == len(b.target) and all(np.array_equal(u, v) for u, v in zip(a.target, b.target)),
            "Collider targets changed")
    require(a.job["topologyHash"] == b.job["topologyHash"], "Geometry identity changed")
    tris = stream(a.root, a.job["triangles"], "<u4")
    vertices = np.asarray(local, dtype=int)
    require(vertices.ndim == 1 and vertices.size > 0 and np.all((vertices>=0) & (vertices<x.shape[1])),
            "Invalid material sample")
    sub = a.job["physics"]["substeps"]
    require(sub == b.job["physics"]["substeps"] and a.stride == b.stride
            and a.stride in (1, sub), "Different sampling strides")
    steps = a.steps
    frame_ids = np.flatnonzero(steps % sub == 0)
    frame_steps = steps[frame_ids]
    normal_error = []
    for i in range(0,len(frame_steps),8):
        ids = frame_ids[i:i+8]
        left = normals(x[ids].astype(float), tris)
        right = normals(y[ids].astype(float), tris)
        normal_error.append(2*np.degrees(np.arcsin(np.minimum(.5*length(left-right), 1.))))
    angle = np.concatenate(normal_error)
    for name, (start, end) in periods.items():
        require(0 <= start <= end <= steps[-1], "Invalid time window")
        segment = slice(np.searchsorted(steps, start), np.searchsorted(steps, end, side="right"))
        sampled = steps[segment]
        require(len(sampled) > 0, "No samples in this time window")
        left, right = x[segment].astype(float), y[segment].astype(float)
        distances = length(left-right)*1000
        by_step = distances.max(axis=1)
        at, point = np.unravel_index(distances.argmax(), distances.shape)
        proxy_peak = max(length(u[segment].astype(float)-v[segment]).max()*1000
                         for u,v in zip(a.observed,b.observed))
        extent = max(np.abs(func(left,axis=1)-func(right,axis=1)).max()*1000
                     for func in (np.min,np.max))
        ff = angle[(frame_steps>=start)&(frame_steps<=end)]
        span = distances[:, vertices]
        def atstep(mask):
            k = first(mask)
            return None if k is None else int(sampled[k])
        yield dict(period=name, start=start, end=end, firstStep=atstep(by_step>0.),
                   firstMicron=atstep(by_step>.001), firstTenthMm=atstep(by_step>.1),
                   peakMm=by_step[at], peakStep=int(sampled[at]), peakPoint=point,
                   p95Mm=np.percentile(distances,95), lastMm=by_step[-1],
                   maxLocalMm=span.max(), local95Mm=np.percentile(span,95), maxProxyMm=proxy_peak,
                   boxBoundMm=extent, frameNormal95Deg=np.percentile(ff,95) if ff.size else None,
                   frameNormalMaxDeg=ff.max() if ff.size else None)


def trace_info(root, folder):
    cap = capture(root, folder)
    info = cap.info
    steps = read(folder/"steps.csv")
    contact = read(folder/"contact.csv")
    drives = read(folder/"drives.csv") if cap.job["physics"].get("drives") else []
    totals = [(v["step"],v["collider"]) for v in contact]
    require([int(r["step"]) for r in steps] == list(range(1,len(cap.steps))), "Missing steps")
    expected = {(str(k),str(j)) for k in cap.steps[1:] for j in range(len(cap.observed))}
    require(len(totals) == len(expected) and set(totals) == expected, "Missing observation")
    fixed = cap.job["physics"]["fixedWorldVertices"]
    observed = length(cap.cloth[:, fixed]-cap.cloth[0, fixed]).max(initial=0)*1000
    record = {k:info[k] for k in ("inputHash","steps","velocityPrediction","velocityTolerance","newtonLimit",
                                 "newton","peakNewton","linear","lineSearch")}
    prox = min(contact,key=lambda v:float(v["proxy_margin_m"]))
    target = min(contact,key=lambda v:float(v["target_margin_m"]))
    record.update(fixed=len(fixed), fixedMm=max(float(r["fixed_error_m"]) for r in steps)*1000,
                  observedFixedMm=observed, proxyMinMm=float(prox["proxy_margin_m"])*1000,
                  proxyMinStep=prox["step"], proxyBody=prox["collider"],
                  targetMinMm=float(target["target_margin_m"])*1000,
                  trackMaxMm=max(float(r["tracking_m"]) for r in contact)*1000,
                  hitLimit=sum(int(r["iterations"])>=info["newtonLimit"] for r in steps),
                  driveMaxMm=max((float(r["max_error_m"])*1000 for r in drives if r["max_error_m"]), default=None))
    require(info["newton"] == sum(int(s["iterations"]) for s in steps), "Missing iterations")
    return cap, record
