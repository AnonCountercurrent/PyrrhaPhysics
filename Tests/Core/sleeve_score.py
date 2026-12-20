"""Score frozen low geometry and RGB16 predictions against an independent Maya sample."""
import numpy as np

from pose_decode import angle, quantize, recover, stats
from sleeve_bank import masks
from sleeve_catalog import require
from sleeve_decode import axes
from sleeve_fit import observations
from sleeve_kinematics import distances
from sleeve_rotation import decode, unit
from sleeve_world import sample_basis


def distribution(error, mask, threshold, pixels=None):
    indices = np.flatnonzero(mask)
    sample = error[indices]
    require(len(indices) and np.isfinite(sample).all(), "Missing or invalid material data")
    worst = int(indices[sample.argmax()])
    return dict(**stats(sample), worst=worst if pixels is None else pixels[worst].tolist(),
                over=int(np.count_nonzero(sample > threshold)), overPct=float(100*np.mean(sample > threshold)),
                limit=threshold)


def geometry(field, truth, rows, reference=None):
    pattern = field.pattern
    mesh = pattern.refine(truth.n)[0]
    transfer = observations(pattern, mesh, truth.high.astype(float))[0]
    regions = masks(pattern, mesh, truth, transfer)
    regions["trunk"] = regions.pop("torso")
    high = truth.at(truth.meta["frames"][0])[0]
    values = {name: distances(transfer @ points, high) for name, points in rows.items()}
    if reference is not None:
        earlier = reference.at(reference.meta["frames"][0])[0]
        values["path"] = distances(earlier, high)
    require(len(high) == 80806 and all(len(e) == len(high) for e in values.values()),
            "Incomplete high density surface")
    result = {}
    for name, mask in regions.items():
        result[name] = dict(count=int(mask.sum()), **{
            key: distribution(err, mask, 5.) for key, err in values.items()})
        if reference is not None:
            result[name]["pathBeyondDouble"] = distribution(values["path"], mask, 10.)
    return result


def sampled(data, triangles, weights):
    return np.einsum("ij,ijk->ik", weights, data[triangles])


def per_block(field, block, samples, mixed, truth, first):
    y, x, lo, b, hi, a = block
    pos, frame, det = sample_basis(samples[0], field.s.lf, lo, b)
    _, raw, initial_det = sample_basis(samples[1], field.s.lf, lo, b)
    require(np.array_equal(np.signbit(det), np.signbit(initial_det)), "Changed frame parity")
    n = unit(sampled(truth[1], hi, a))
    hi_p = sampled(truth[0], hi, a)
    ts = unit(np.einsum("ni,nij->nj", n, np.linalg.inv(frame)))
    direct = recover(quantize(ts, 16), frame)
    neutral = recover(decode(field.images[0][y, x], field.green), frame)
    code = decode(mixed[y, x], field.green)
    output = recover(code, frame)
    values = dict(skin=angle(n, raw[:, 2]), geometry=angle(n, frame[:, 2]), neutral=angle(n, neutral),
                  mixed=angle(n, output), direct=angle(n, direct), surfaceMm=distances(pos, hi_p))
    if first is not None:
        baseline = unit(sampled(first[1], hi, a))
        values.update(path=angle(n, baseline), pathMm=distances(sampled(first[0], hi, a), hi_p),
                      firstMixed=angle(baseline, output))
    return values, (ts[:, 2] <= 0), (code[:, 2] <= 0), np.abs(det)


def pixels(field, truth, samples, mixed, reference=None):
    """Score only covered pixel centers. Coordinates in reports are [x,y] from top left."""
    def surface(s):
        require(s.meta["layoutSha256"] == field.s.meta["layoutSha256"], "Different material layout")
        return axes(s, s.meta["frames"][0])[:2]

    current = surface(truth)
    first = surface(reference) if reference else None
    seen = np.zeros(len(field.s.hf), bool)
    trunk = np.array([s == 0 for s, _, _ in field.pattern.tags])[field.s.lf]
    parts, zone_parts = {}, {}
    for block in field.chunks():
        y, x, lo, b, hi, a = block
        seen[hi] = True
        values, back, predicted, det = per_block(field, block, samples, mixed, current, first)
        values.update(back=back, forecast=predicted, det=det, xy=np.column_stack([x, y]))
        zones = field.masks(lo, b)
        zones["trunk"] = np.einsum("ij,ij->i", b, trunk[lo]) >= .5
        for key, array in values.items():
            parts.setdefault(key, []).append(array)
        for name, mask in zones.items():
            zone_parts.setdefault(name, []).append(mask)
    require(seen.all(), "Missing source triangles")
    data = {key: np.concatenate(arrays) for key, arrays in parts.items()}
    xy = data.pop("xy")
    require(len(xy) == field.count and np.array_equal(xy[:, ::-1], np.argwhere(field.valid)),
            "Missing, repeated or misordered pixel centers")
    back, predicted, det = (data.pop(key) for key in ("back", "forecast", "det"))
    regions = {}
    for name, arrays in zone_parts.items():
        m = np.concatenate(arrays)
        group = dict(count=int(m.sum()), referenceBack=int(back[m].sum()), predictedBack=int(predicted[m].sum()),
                     missedBack=int((m & back & ~predicted).sum()), extraBack=int((m & predicted & ~back).sum()),
                     minDet=float(det[m].min()))
        for key, values in data.items():
            group[key] = distribution(values, m, 5. if key.endswith("Mm") else 10., xy)
        if reference is not None:
            group["pathBeyondDouble"] = distribution(data["path"], m, 20., xy)
        regions[name] = group
    return dict(regions=regions, covered=field.count, invalid=0, sourceFaces=int(seen.sum()),
                outside=int(field.valid.size-field.count), coverage=field.coverage)


def score(field, truth, samples, goal, normal, reference=None):
    low = dict(skin=samples[1][0], goal=goal, projected=samples[0][0])
    distances_mm = geometry(field, truth, low, reference)
    shading = pixels(field, truth, samples, normal, reference)
    whole = shading["regions"]["whole"]
    return dict(material=distances_mm, shading=shading,
                within5=distances_mm["whole"]["projected"]["p95"] <= 5.,
                within10=whole["mixed"]["p95"] <= 10.,
                betterThanNeutral=whole["mixed"]["p95"] < whole["neutral"]["p95"])
