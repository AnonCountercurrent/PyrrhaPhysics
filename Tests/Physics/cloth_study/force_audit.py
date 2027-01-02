"""Independently recompute IPC contact wrenches at accepted substeps.

Restricted to uniform, initially stationary free swatches with quadratic
point grabs. The recorded N and F gradients are *pre-update* references.
For step k the actual friction candidates use step k-1. Their geometry
also gives a second evaluation of normal load at k-1. The last row has
no next-step snapshot and uses only the last normal assembly candidates.
"""
import argparse
import csv
import re
from pathlib import Path

import numpy as np

from study_trace import capture, require

RECORD = np.dtype([("step", "<i4"), ("kind", "<i4"), ("prim", "<i4"),
                   ("ids", "<i4", 4), ("f", "<f8", 3)])
AXES = "xyz"
ACTIVATION = 0.0005
RESISTANCE = 1e8


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def length(a):
    return np.linalg.norm(a, axis=-1)


def resistance_from_log(log, requested=RESISTANCE):
    """The SDK may clamp all requested entries to a scene-specific bound."""
    require(np.isfinite(requested) and requested > 0., "Invalid requested resistance")
    require(log.stat().st_size > 0, "Empty solver log")
    values = set()
    with log.open(encoding="utf8", errors="replace") as stream:
        for text in stream:
            require("\x00" not in text, "Expected the original byte stream, not a UTF-16 transcript")
            if "Contact " not in text or "kappa" not in text or "clamped" not in text:
                continue
            match = re.search(r"Contact (?:default )?kappa ([\d.eE+\-]+)(?: for model \(\d+,\d+\))?"
                              r" is clamped to \[?([\d.eE+\-]+)", text)
            require(match and float(match[1]) == requested, "Unknown contact stiffness in "+str(log))
            value = float(match[2])
            require(np.isfinite(value) and value > 0., "Invalid effective resistance")
            values.add(value)
    require(len(values) <= 1, "Contact models use different resistances")
    return next(iter(values),requested)


def effective_resistance(trace, feature_path, log=None):
    directory = feature_path.parent
    requested = trace.info.get("requestedResistance", RESISTANCE)
    if log is None:
        sibling = directory.with_name(directory.name+"-log")/"replay.txt"
        log = directory/"replay.txt" if not sibling.is_file() else sibling
        if directory.name == "trace" and not log.is_file():
            log = directory.parent/"run.txt"
    require(log.is_file(), "Keep replay stdout next to a load trace or pass --log")
    return resistance_from_log(log, requested)


def barrier_force(d, xi, resistance=RESISTANCE):
    """Positive normal force in N from the squared-log barrier."""
    x = d*d - xi*xi
    require(np.all(x > 0), "Feature outside the barrier domain")
    h = ACTIVATION*(ACTIVATION+2*xi)
    u = np.minimum(x/h, 1.)
    log = np.log(u)
    return -4*resistance*d*(x-h)*log*(log+(x-h)/x)


def bounded_weights(p, primitive):
    """Closest boundary pair for a projection outside a finite simplex."""
    order = ([(0, 1, 2), (0, 2, 3), (0, 3, 1)] if primitive == 0 else
             [(0, 2, 3), (1, 2, 3), (2, 0, 1), (3, 0, 1)])
    choices = []
    for i, j, k in order:
        u = p[:, k]-p[:, j]
        t = np.clip(dot(p[:, i]-p[:, j], u)/dot(u, u), 0., 1.)
        w = np.zeros((len(p), 4))
        w[:, i], w[:, j], w[:, k] = 1., t-1., -t
        choices.append(-w if i >= 2 else w)
    distances = np.stack([length(blend(w, p)) for w in choices], axis=1)
    return np.stack(choices, axis=1)[np.arange(len(p)), distances.argmin(axis=1)]


def extra_torque(points, rest, d, xi, ratio, sign, resistance=RESISTANCE):
    """Moment of the equal and opposite forces from the EE mollifier."""
    a, b, c, e = points.transpose(1, 0, 2)
    ra, rb, rc, re = rest.transpose(1, 0, 2)
    threshold = .001 * dot(rb-ra, rb-ra) * dot(re-rc, re-rc)
    u, v = b-a, e-c
    x = d*d-xi*xi
    h = ACTIVATION*(ACTIVATION+2*xi)
    energy = resistance*((x-h)*np.log(np.minimum(x/h, 1.)))**2
    factor = sign*4*energy*(1.-ratio)*dot(u, v)/threshold
    return np.cross(u, v)*factor[:, None]


def coefficients(p, rest, primitive):
    """Signed vertex weights and squared-edge mollifier ratio."""
    w = np.zeros((len(p), 4))
    ratio = np.ones(len(p))
    a, b, c, d = p.transpose(1, 0, 2)
    w[:, 0], w[:, 1] = 1., -1.
    if primitive == 3:  # PP
        return w, ratio
    if primitive == 2:  # PE
        t = np.clip(dot(a-b, c-b)/dot(c-b, c-b), 0., 1.)
        w[:, 1], w[:, 2] = t-1., -t
        return w, ratio
    if primitive == 0:  # PT
        u, v, rhs = c-b, d-b, a-b
    else:  # EE
        u, v, rhs = b-a, c-d, c-a
        ra, rb, rc, rd = rest.transpose(1, 0, 2)
        cross = np.cross(u, v)
        ratio = dot(cross, cross) / (.001 * dot(rb-ra, rb-ra) * dot(rd-rc, rd-rc))
    uu, uv, vv = dot(u, u), dot(u, v), dot(v, v)
    du, dv = dot(u, rhs), dot(v, rhs)
    det = uu*vv - uv*uv
    singular = det <= 1e-13*uu*vv
    require(primitive == 1 or not singular.any(), "Singular triangle")
    det[singular] = 1.
    s, t = (vv*du-uv*dv)/det, (uu*dv-uv*du)/det
    if primitive == 0:
        w[:, 1], w[:, 2], w[:, 3] = s+t-1., -s, -t
    else:
        w[:, 0], w[:, 1], w[:, 2], w[:, 3] = 1.-s, s, t-1., -t
    outside = singular | (s < 0) | (t < 0) | (s > 1) | (t > 1)
    if primitive == 0:
        outside |= s+t > 1
    if outside.any():
        w[outside] = bounded_weights(p[outside], primitive)
    return w, ratio


def blend(weights, points):
    return np.einsum("ij,ijk->ik", weights, points)


def friction(du, normal, limit, scale):
    t = du - dot(normal, du)[:, None]*normal
    r = length(t)
    derivative = np.where(r >= scale, 1/np.maximum(r, scale), (2-r/scale)/scale)
    return -(limit*derivative)[:, None]*t


def by_step(step, values, count):
    if values.ndim == 1:
        return np.bincount(step, values, minlength=count)
    return np.column_stack([np.bincount(step, col, minlength=count) for col in values.T])


def check_features(trace, path, detail=None, log=None):
    resistance = effective_resistance(trace, path, log)
    p = trace.job["physics"]
    x = np.concatenate([trace.cloth, *trace.observed], axis=1)
    nc = trace.job["vertexCount"]
    sizes = [b["vertexCount"] for b in p["colliders"]]
    boundaries = nc + np.cumsum(sizes)
    count = len(x)
    nb = len(sizes)
    n = nb*count
    require(x.dtype == np.float64 and trace.info["recordStartSteps"] == count-1,
            "Use a full double precision load trace")
    raw = np.fromfile(path, RECORD)
    require(np.all((raw["step"] >= 1) & (raw["step"] < count))
            and np.all(np.isin(raw["kind"], [ord("N"), ord("F")]))
            and np.all(np.isin(raw["prim"], range(4))), "Unexpected contact record")
    mu = np.array([b["friction"] for b in p["colliders"]])
    second = p.get("secondMaterial")
    if second:
        require(second["thickness"] == p["material"]["thickness"], "Uniform thickness required")
        other_mu = np.array([b.get("secondFriction", b["friction"]) for b in p["colliders"]])
    xi = np.array([b["radius"] for b in p["colliders"]]) + .5*p["material"]["thickness"]
    result = {key: np.zeros((n, 3)) for key in ("normal", "check", "friction", "oldN", "oldF", "torqueN", "torqueF")}
    result.update({key: np.zeros(n) for key in ("cap", "positive", "activeF", "lastN", "mollified",
                                                 "sumNormal", "coneExcess", "assemblyError")})
    # A boolean per material vertex, never sum an entire pair once per vertex.
    touching = np.zeros((n, nc), dtype=bool)
    for start in range(0, len(raw), 64000):
        part = raw[start:start+64000]
        for kind in ("N", "F"):
            frozen = kind == "F"
            for prim in range(4):
                rows = part[(part["kind"] == ord(kind)) & (part["prim"] == prim)]
                if not len(rows):
                    continue
                k = rows["step"]
                initial = k-int(frozen)
                ids = rows["ids"]
                size = (4, 4, 3, 2)[prim]
                require(np.all((ids[:, :size] >= 0) & (ids[:, :size] < x.shape[1]))
                        and np.all(ids[:, size:] == -1), "Invalid contact vertex")
                body = np.searchsorted(boundaries, ids.max(axis=1), side="right")
                cloth = (ids >= 0) & (ids < nc)
                require(np.all(cloth.any(axis=1)) and np.all(ids.max(axis=1) >= nc)
                        and np.all(np.where(ids >= nc, np.searchsorted(boundaries, ids, side="right"),
                                            body[:, None]) == body[:, None]), "Mixed contact blocks")
                segment = body*count
                end = segment + k
                before = segment + initial
                prev = x[initial[:, None], ids]
                w, ratio = coefficients(prev, x[0, ids], prim)
                gap = blend(w, prev)
                distance = length(gap)
                force = barrier_force(distance, xi[body], resistance)
                sign = np.where(cloth[:, 0], 1., -1.)
                normal = gap/distance[:, None]
                moll = np.minimum(1., ratio)
                # The mollifier-gradient term sums to zero on either edge.
                # Its separate moment is included below.
                reaction = (sign*force*moll*(2-moll))[:, None]*normal
                result["old"+kind] += by_step(end, rows["f"], n)
                if frozen:
                    result["normal"] += by_step(before, reaction, n)
                    result["sumNormal"] += by_step(before, length(reaction), n)
                    result["positive"] += by_step(before, (force > 0).astype(float), n)
                    result["mollified"] += by_step(before, (ratio < 1).astype(float), n)
                    coefficient = mu[body]
                    if second:
                        other = cloth & (ids >= second["vertexBase"])
                        require(np.all(other.any(axis=1) == (other | ~cloth).all(axis=1)),
                                "Contact crosses the two material blocks")
                        coefficient = np.where(other.any(axis=1), other_mu[body], coefficient)
                    limit = coefficient*force*(ratio >= 1)
                    du = blend(w, x[k[:, None], ids]-prev)
                    shear = friction(du, normal, sign*limit, trace.info["frictionVelocity"]*trace.dt)
                    result["cap"] += by_step(end, limit, n)
                    result["friction"] += by_step(end, shear, n)
                    result["activeF"] += by_step(end, (length(shear) > 0).astype(float), n)
                    result["coneExcess"] += by_step(end, np.maximum(length(shear)-limit, 0.), n)
                    lever = (w*cloth)*sign[:, None]
                    result["torqueN"] += by_step(before, np.cross(blend(lever, prev), reaction), n)
                    near = ratio < 1
                    if near.any():
                        extra = extra_torque(prev[near], x[0, ids[near]], distance[near], xi[body[near]],
                                             ratio[near], sign[near], resistance)
                        result["torqueN"] += by_step(before[near], extra, n)
                    result["torqueF"] += by_step(end, np.cross(blend(lever, x[k[:, None], ids]), shear), n)
                    for j in range(size):
                        use = cloth[:, j] & (abs(w[:, j]) > 1e-10) & (force > 0) & (ratio > 0)
                        touching[before[use], ids[use, j]] = True
                    if detail is not None:
                        detail.append(dict(step=k, body=body, primitive=rows["prim"], ids=ids, weights=w,
                                           normal=normal, load=force, limit=limit, shear=shear, ratio=ratio,
                                           reaction=reaction,
                                           assembled=rows["f"], relative=du))
                else:
                    result["check"] += by_step(end, reaction, n)
                    result["lastN"] += by_step(end, (force > 0).astype(float), n)
                    result["assemblyError"] += by_step(end, length(reaction-rows["f"]), n)
    result["touching"] = touching
    return {name: value.reshape((nb, count)+value.shape[1:]) for name, value in result.items()}


def forces(trace, path, detail=None, log=None):
    p = trace.job["physics"]
    if p.get("secondMaterial"):
        require(p["secondMaterial"]["arealDensity"] == p["material"]["arealDensity"],
                "Uniform areal density required")
    require(not p.get("fixedWorldVertices") and not p.get("stitches")
            and p.get("initialVelocity") == "zero" and p.get("initialState") == "rest"
            and p.get("initialization", "rest") in ("contact-only", "rest")
            and p["solver"]["integrator"] == "bdf1", "Unsupported momentum balance")
    b = check_features(trace, path, detail, log)
    mass = trace.areas()*p["material"]["arealDensity"]
    x = trace.cloth
    gravity = np.zeros_like(x)
    gravity[:, :, 1] = mass*p["gravityY"]
    drive = np.zeros_like(x)
    for q, ids, w, strength, target in trace.drives():
        if not strength.any():
            continue
        require(q["kind"] == "grab", "Only quadratic Grab channels supported")
        coeff = w*mass[ids]*q.get("grabStiffness", 1.)*p["driveFrequencyRadPerSec"]**2
        drive[:, ids] += (strength[:, None]*coeff)[:, :, None]*(target-x[:, ids])
    speed = np.diff(x, axis=0, prepend=x[:1])/trace.dt
    inertia = np.diff(speed, axis=0, prepend=speed[:1])*mass[None, :, None]/trace.dt
    normal = b["normal"].sum(axis=0)
    normal[-1] = b["check"][:, -1].sum(axis=0)
    demand = inertia - gravity - drive
    residual = normal+b["friction"].sum(axis=0)-demand.sum(axis=1)
    assembled = (b["oldN"]+b["oldF"]).sum(axis=0)-demand.sum(axis=1)
    center = np.einsum("tij,i->tj", x, mass)/mass.sum()
    # About the moving centre, including the moment of the residual itself.
    moment = ((b["torqueN"]+b["torqueF"]).sum(axis=0) - np.cross(x, demand).sum(axis=1)
              - np.cross(center, residual))
    moment[-1] = np.nan
    whole = dict(center=center, gravity=gravity.sum(axis=1), drive=drive.sum(axis=1),
                 inertia=inertia.sum(axis=1), residual=residual, preResidual=assembled, torque=moment)
    return b, whole


def report(trace, bodies, totals, out):
    out.mkdir(parents=True, exist_ok=False)
    for name, table in (("bodies", bodies), ("balance", totals)):
        columns = {}
        for key, field in table.items():
            if key == "touching":
                field = field.sum(axis=-1)
            if name == "balance":
                field = field[None]
            if field.ndim == 3:
                for axis, values in zip(AXES, field.transpose(2, 0, 1)):
                    columns[key+"_"+axis] = values
            else:
                columns[key] = field
        with (out / (name+".csv")).open("x", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(["step", "frame", "body", *columns.keys()])
            for step in trace.steps[1:]:
                for i in range(len(next(iter(columns.values())))):
                    row = []
                    for key, field in columns.items():
                        missing = step == trace.steps[-1] and (key.startswith(("torque", "normal"))
                                                              or key in ("positive", "sumNormal", "touching", "mollified"))
                        row.append("" if missing else "%.12g" % field[i, step])
                    writer.writerow([step, trace.job["startFrame"]+step/trace.info["substeps"],
                                     i if name == "bodies" else "", *row])
    np.savez_compressed(out / "support.npz", touching=bodies["touching"][:, :-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("job_directory", "trace", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--features", action="store_true", help="Save frozen data for each pair")
    parser.add_argument("--log", type=Path, help="Full text stdout and stderr of this replay")
    a = parser.parse_args()
    z = capture(a.job_directory, a.trace)
    detail = [] if a.features else None
    by_body, totals = forces(z, a.trace/"features.bin", detail, a.log)
    report(z, by_body, totals, a.output)
    if detail:
        np.savez_compressed(a.output / "pairs.npz",
                            **{k: np.concatenate([d[k] for d in detail]) for k in detail[0]})


if __name__ == "__main__":
    main()
