"""Check anchor timing runs against the matching scene, round and material region.

Every comparison uses published frame positions from a private Worker copy.
Profile windows use inclusive absolute frames. Indices use the joint cloth
array. Per-member rows report local vertex numbers as well.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

from anchor_timing import TRIALS
from prediction_geometry import length, read
from study_trace import capture, read_json, require

# Test minus reference. A suffix of zero denotes the same mode's warm-up.
PAIRS = (("stock", "stock0"), ("off", "off0"), ("off", "stock"),
         ("watch", "off"), ("events", "watch"), ("moving", "off"),
         ("moving", "moving0"), ("detail", "moving"))


def members(job, z):
    if job.name != "simulation":
        return []
    ids = read_json(job.parent/"mapping.json")
    require(ids["combinedInputHash"] == z.job["inputHash"]
            and ids["combinedTopologyHash"] == z.job["topologyHash"], "Wrong joint capture")
    result, base = [], 0
    for body in ids["members"]:
        count = body["vertexCount"]
        require(count > 0 and body["vertexBase"] == base, "Invalid member mapping")
        result.append((body["clothId"], base, base+count))
        base += count
    require(base == z.job["vertexCount"], "Incomplete mapping")
    return result


def samples(z, profile):
    frames = np.arange(z.job["startFrame"], z.job["endFrame"]+1)
    windows = {"all": [int(frames[0]), int(frames[-1])]}
    for name, pair in profile.get("windows", {}).items():
        start, end = pair
        require(name not in windows and frames[0] <= start <= end <= frames[-1], "Invalid window")
        windows[name] = pair
    drives = [(ids[w>0],g,t[:,w>0]) for c,ids,w,g,t in z.drives()
              if c["kind"] == "grab" and g.max()>0.]
    require(len(drives) <= 1, "Use one active Grab for this comparison")
    brush = drives[0][0] if drives else None
    local = profile.get("vertices", brush)
    if local is not None:
        ids = np.asarray(local)
        require(ids.ndim == 1 and ids.dtype.kind in "iu" and len(ids) > 0
                and len(np.unique(ids)) == len(ids) and ids.min() >= 0 and ids.max() < z.cloth.shape[1],
                "Invalid local region")
        local = ids
    center = profile.get("center")
    if center is not None:
        require(drives and center in brush, "Center is not a painted point")
    return frames, windows, local, drives, center


def compare(a, b, profile, groups):
    require(a.job["inputHash"] == b.job["inputHash"] and a.dt == b.dt and a.stride == b.stride
            and a.cloth.shape == b.cloth.shape and np.array_equal(a.cloth[0],b.cloth[0])
            and len(a.target) == len(b.target) and all(np.array_equal(x,y) for x,y in zip(a.target,b.target)),
            "Different captures")
    frames, windows, local, drives, center = samples(a, profile)
    require(len(frames) == len(a.cloth), "Use published frames")
    delta = length(a.cloth.astype(float)-b.cloth)*1000
    regions = [("all", 0, None)]
    regions.extend((cid, base, slice(base,end)) for cid,base,end in groups)
    if local is not None:
        regions.append(("local", 0, local))
    if center is not None:
        regions.append(("center", 0, [center]))
    if drives:
        ids, strength, target = drives[0]
        errors = [length(z.cloth[:,ids].astype(float)-target)*1000 for z in (a,b)]
    for name, (start,end) in windows.items():
        frame_mask = (frames >= start) & (frames <= end)
        at = frames[frame_mask]
        for region, base, ids_in_region in regions:
            values = delta[frame_mask]
            if ids_in_region is not None:
                values = values[:,ids_in_region]
            k,v = np.unravel_index(values.argmax(), values.shape)
            point = v+base if region not in ("local","center") else int(ids_in_region[v])
            r = dict(window=name, first=start, last=end, region=region, peakMm=values[k,v],
                     peakFrame=at[k], vertex=point, localVertex=point-base,
                     p95Mm=np.percentile(values,95), endPeakMm=values[-1].max())
            if drives and region == "all":
                mask = frame_mask & (strength > 0.)
                if mask.any():
                    for label,err in zip(("test","ref"),errors):
                        r[label+"BrushMm"] = err[mask].max()
                        if center is not None:
                            r[label+"CenterMm"] = err[mask][:,ids==center].max()
            yield r


def contacts(folder, z, profile, groups, watch, expected):
    """Count selected PTs. A zero here does not imply all contact is absent."""
    name = "watch-pairs.csv" if watch else "anchor-pairs.csv"
    records = np.loadtxt(folder/name, delimiter=",", usecols=(0,1,2), dtype=int, skiprows=1, ndmin=2)
    require(len(records) == expected > 0, "Incomplete pair log")
    step, body, point = records.T
    count = z.cloth.shape[1]
    require(step.min() > 0 and step.max() <= z.steps[-1] and body.min() >= 0
            and body.max() < len(z.observed) and point.min() >= 0 and point.max() < count,
            "Invalid point, surface or step")
    keys = (step.astype(np.int64)*len(z.observed)+body)*count+point
    require(len(np.unique(keys)) == len(records), "Duplicate selected pair")
    _, _, local, _, center = samples(z, profile)
    blocks = groups or [(z.job["clothId"],0,count)]
    for i, collider in enumerate(z.job["physics"]["colliders"]):
        for cid, begin, end in blocks:
            mask = (body == i) & (point >= begin) & (point < end)
            subset = point[mask]
            yield dict(body=i, collider=collider["id"], cloth=cid, pairs=len(subset),
                       firstStep=step[mask].min() if len(subset) else None,
                       lastStep=step[mask].max() if len(subset) else None,
                       vertices=len(np.unique(subset)),
                       localPairs=np.isin(subset,local).sum() if local is not None else None,
                       centerPairs=(subset==center).sum() if center is not None else None)


def scene_report(root, name, job, profile, records):
    require(Path(name).name == name and name not in ("", ".", ".."), "Invalid scene path")
    times = {(int(v["round"]),v["trial"]): v for v in records}
    rounds = max(k for k,m in times)
    manifest = read_json(job/"job.json")
    require(rounds >= 1 and len(times) == len(records) == (rounds+1)*len(TRIALS)
            and all(v["code"] == "0" and v["inputHash"] == manifest["inputHash"] for v in records)
            and len({v["kappa"] for v in records}) == 1, "Incomplete or different timing inputs")
    cases, observations, pairs, warm = [], [], [], {}
    for i in range(rounds+1):
        runs = {}
        require({int(times[i,m]["position"]) for m in TRIALS} == set(range(len(TRIALS))),
                "Incomplete round")
        for trial in TRIALS:
            directory = root/name/(trial+"-"+str(i))
            path = directory/"cache/pyrrha"/job.name
            shot = capture(path)
            row = times[i,trial]
            require(shot.job["inputHash"] == row["inputHash"]
                    and read_json(path/"result.json")["outputHash"] == row["outputHash"], "Wrong result")
            runs[trial] = shot
            if trial == "stock" and i == 0:
                groups = members(job, shot)
            if trial in ("events","detail"):
                values = list(contacts(directory,shot,profile,groups,trial=="events",int(row["selected"])))
                require(sum(v["pairs"] for v in values) == int(row["selected"]), "Incomplete regions")
                observations.extend(dict(scene=name,round=i,trial=trial,**v) for v in values)
        if not i:
            warm = {m+"0": runs[m] for m in ("stock","off","moving")}
            continue
        runs.update(warm)
        for test,ref in PAIRS:
            tag = dict(scene=name, round=i, test=test, reference=ref)
            cases.extend({**tag,**r} for r in compare(runs[test],runs[ref],profile,groups))
            if ref.endswith("0"):
                continue
            x,y = times[i,test],times[i,ref]
            row = dict(tag)
            for field in ("workerS","advanceS","wallS","newton","stepPeakS","frameP95S"):
                before, after = float(y[field]), float(x[field])
                require(before > 0. and after > 0., "Expected positive measurement")
                row[field+"Delta"] = after-before
                row[field+"Percent"] = (after/before-1.)*100.
            pairs.append(row)
    return cases, observations, pairs


def report(root, jobs, profiles, output):
    records = read(root/"timing.csv")
    output.mkdir(parents=True)
    collected = [[],[],[]]
    for name, path in jobs.items():
        rows = [v for v in records if v["scene"] == name]
        tables = scene_report(root, name, Path(path).resolve(), profiles.get(name,{}), rows)
        for target, table in zip(collected,tables):
            target.extend(table)
        print(name, *(len(t) for t in tables), flush=True)
    for title, rows in zip(("geometry","contacts","paired"), collected):
        fields = list(dict.fromkeys(k for row in rows for k in row))
        with (output/(title+".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("timing", "jobs", "profiles", "output"):
        parser.add_argument(key, type=Path)
    a = parser.parse_args()
    report(a.timing, read_json(a.jobs), read_json(a.profiles), a.output)
