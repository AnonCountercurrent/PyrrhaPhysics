"""Compare all rebuilds using reference material points, including edge midpoints."""
import argparse
import csv
from pathlib import Path

import numpy as np

from study_trace import capture, read_json, require, stream


def rows(path, table):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)


def norm(x):
    return np.linalg.norm(x, axis=-1)


def period(release):
    return dict(bind=(20, 20), lift=(21, 59), held=(60, 80), early=(release, release+15),
                late=(release+16, release+30), absolute=(90, 115), tail=(release, 120))


def expand(points, count, target_edges, current_edges):
    """Evaluate the reference endpoints on the same undeformed material."""
    lookup = {tuple(e): i+count for i, e in enumerate(target_edges)}
    require(len(lookup) == len(target_edges), "Repeated reference edge")
    require(points.shape[1] == count+len(current_edges), "Wrong sample size")
    ids = [lookup[tuple(e)] for e in current_edges]
    require(len(set(ids)) == len(ids), "Repeated edge in candidate mesh")
    y = np.concatenate((points[:, :count], .5*(points[:, target_edges[:, 0]]+
                                               points[:, target_edges[:, 1]])), axis=1)
    if ids:
        y[:, ids] = points[:, count:]
    return y


def sections(points, seeds, original_bottom, count, reference):
    distance = norm(points[:, None]-points[None, seeds]).min(axis=1)
    near = distance <= 65.
    bottom = set(original_bottom)
    boundary = np.array([v in bottom for v in range(count)]
                        + [a in bottom and b in bottom for a, b in reference])
    return dict(near=near, ring=(distance > 65.) & (distance <= 80.), far=distance > 80.,
                hem=boundary, outerHem=boundary & ~near, outside=~near)


def measure(reference, candidate, masks, angles):
    error = norm(reference-candidate)
    # Orthographic side view along X. Compare extremal support of the hem
    # in the YZ plane. This contour proxy does not capture interior folds.
    def side(x):
        return (x[:, masks["hem"], 1:]@angles).max(axis=1)
    values = {key: error[:, mask] for key, mask in masks.items()}
    values["side"] = abs(side(reference)-side(candidate))
    return values


def summarize(errors, selected):
    answer = {}
    for key, error in errors.items():
        x = error[selected]
        answer[key+"P95"] = np.percentile(x, 95)
        answer[key+"Max"] = np.max(x)
    return answer


def compare(root, output, trials):
    output.mkdir(parents=True)
    selection = read_json(root/"selection.json")
    base = len(selection["basePoints"])
    ref = np.array(read_json(root/"full-map.json"))
    cases = ["coarse", "core", "A", "B", "C", "full"]
    maps = {name: read_json(root/(name+"-map.json")) for name in cases}
    mem = root/"project/cache/pyrrha"
    angles = np.arange(72)*np.pi/36
    directions = np.stack((np.cos(angles), np.sin(angles)))
    metrics, frames, checks = [], [], []
    common = None
    for reps in trials:
        for release in (85, 90):
            positions, grab, shapes = {}, {}, {}
            for trial in reps:
                for name in cases:
                    key = "{}-{}-{}".format(name, release, trial)
                    record = read_json(root/(key+".json"))
                    p = mem/record["job"]
                    z = capture(p)
                    j = z.job
                    phys = j["physics"]
                    require(z.stride == 6 and j["fps"] == 30 and len(z.cloth) == 121
                            and phys["selfContact"] and phys["solver"]["newtonLimit"] == 320
                            and phys["material"]["bending"] == (2.e-5 if trial == "stiff" else 1.e-5),
                            "Liner settings mismatch")
                    # UUID ordering may swap the hand and torso. Compare the actual motion blocks.
                    blocks = np.split(stream(p, j["motion"]),
                                      np.cumsum([a["vertexCount"] for a in phys["colliders"]])[:-1], axis=1)
                    body = np.concatenate(sorted(blocks, key=lambda x: x.shape[1]), axis=1)
                    samples = stream(p, j["samples"])
                    if common is None:
                        common = body, samples[:, :base]
                    require(np.array_equal(body, common[0]) and np.array_equal(samples[:, :base], common[1]),
                            "Original animation changed")
                    edges = maps[name]
                    take = lambda x: expand(x.astype(float), base, ref, edges)*1000.
                    geometry = take(samples[:1])[0]
                    if not shapes:
                        masks = sections(geometry, selection["hem"], selection["bottom"], base, ref)
                        print("Region sizes", {k: int(v.sum()) for k, v in masks.items()}, flush=True)
                    shapes[key] = geometry
                    positions[key] = take(z.cloth)
                    rest = mem/record["restJob"]
                    drape = np.fromfile(rest/"output/positions.bin", "<f4").reshape(121, -1, 3)
                    prefix = norm(z.cloth[:21]-drape[:21])*1000
                    for q, ids, weights, strength, targets in z.drives():
                        if q["id"] != record["grip"]:
                            continue
                        require(np.all(strength[:21] == 0) and np.all(strength[60:81] == 1)
                                and np.all(strength[release:] == 0), "Wrong strength samples")
                        order = np.argsort(ids)
                        old = order[ids[order] < base]
                        grab[key] = ids[old], targets[:, old].astype(float)*1000.
                        break
                    contacts = list(record["contacts"].values())
                    checks.append(dict(tag=key, job=record["job"], drape=record["restJob"],
                                       vertices=record["vertices"], triangles=record["triangles"], uv=record["uv"],
                                       split=len(edges), beforeFallback=record["splits"]["initial"],
                                       removed=record["splits"]["removed"], minAltitudeMm=record["minimumMm"],
                                       maxNewton=record["max_iterations"], points=record["points"],
                                       areaCm2=record["areaCm2"], bindPrefixMm=prefix.max(),
                                       buildS=record["buildSeconds"], bindS=record["bindSeconds"],
                                       riseCm=record["riseCm"], fallCm=record["fallCm"], visibleMm=record["visibleMm"],
                                       trackingMm=max(a["max_tracking_mm"] for a in contacts),
                                       visibleGapMm=min(a["min_visible_margin"]["mm"] for a in contacts),
                                       proxyGapMm=min(a["min_proxy_margin"]["mm"] for a in contacts),
                                       bytes=sum(f.stat().st_size for f in (p/"output").glob("*.bin"))))
            for name in cases:
                for trial in reps:
                    tag = "{}-{}-{}".format(name, release, trial)
                    for anchor in reps:
                        target = "full-{}-{}".format(release, anchor)
                        if target == tag:
                            continue
                        require(np.array_equal(grab[tag][0], grab[target][0]), "Wrong original brush")
                        diff = norm(grab[tag][1]-grab[target][1])
                        support = dict(name=name, release=release, trial=trial, reference=anchor)
                        errors = measure(positions[target], positions[tag], masks, directions)
                        for label, (a,b) in period(release).items():
                            span = slice(a, b+1)
                            metrics.append(dict(**support, window=label, first=a, last=b,
                                                restMaxMm=norm(shapes[tag]-shapes[target]).max(),
                                                targetMaxMm=diff[span].max(), **summarize(errors, span)))
                        for frame in range(20, 121):
                            frames.append(dict(**support, frame=frame, **summarize(errors, frame)))
    rows(output/"metrics.csv", metrics)
    rows(output/"frames.csv", frames)
    rows(output/"checks.csv", checks)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--base-only", action="store_true")
    a = p.parse_args()
    compare(a.root, a.output, [("a","b")] if a.base_only else [("a","b"), ("stiff",)])
