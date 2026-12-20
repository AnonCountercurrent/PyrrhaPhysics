"""Pairwise stability study for standalone hem replays. Requires NumPy."""
import argparse
import csv
from itertools import combinations
import hashlib
import json
from pathlib import Path
import statistics

import numpy as np


def doc(path):
    return json.loads(path.read_text(encoding="utf-8"))


def actual_method(path):
    systems = doc(path/"engine"/"systems.json")["sim_systems"]
    methods = {"FEMDiagPreconditioner":"diag","FEMMASPreconditioner":"mas"}
    active = [s["name"].split("::")[-1] for s in systems]
    found = [methods[name] for name in active if name in methods]
    assert len(found)==1, found
    return found[0]


def iteration_counts(path):
    with (path/"steps.csv").open(newline="") as f:
        return [int(r["iterations"]) for r in csv.DictReader(f)]


def drive_quality(folder, grip):
    with (folder/"drives.csv").open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if 60 <= float(r["frame"]) <= 80]
    return {name:max(float(r["weighted_rms_m"])*1000 for r in rows if r["id"]==uid)
            for name,uid in (("collar_mm","follow"),("hand_mm",grip))}


def compare(a,b,anchors):
    x,y = a["data"],b["data"]
    n,v,_ = x.shape
    assert x.shape == y.shape and n == 121
    errors = np.empty((n,v),dtype=np.float64)
    for t in range(n):
        errors[t] = 1000*np.linalg.norm(x[t].astype(float)-y[t],axis=1)
    assert np.all(np.isfinite(errors)) and errors[0].max()==0
    when,peak = map(int,np.unravel_index(errors.argmax(),errors.shape))
    assert len(a["iterations"]) == len(b["iterations"])
    first = next((i for i,(s,t) in enumerate(zip(a["iterations"],b["iterations"]),1) if s!=t),None)
    frames = errors.max(axis=1)
    rms = np.sqrt((errors**2).mean(axis=1))
    hem = 1000*np.abs((x[:,anchors,1].astype(float)-y[:,anchors,1]).mean(axis=1))
    return dict(first_step_iteration_change=first, peak_mm=float(errors[when,peak]),
                peak_frame=when, vertex=peak, peak_frame_rms_mm=float(rms[when]),
                rest_position_m=x[0,peak].tolist(), first_peak_position_m=x[when,peak].tolist(),
                second_peak_position_m=y[when,peak].tolist(),
                first_above_1mm=next((i for i,q in enumerate(frames) if q>1),None),
                rms_mm=float(np.sqrt((errors**2).mean())),
                p95_mm=float(np.percentile(errors,95)), p99_mm=float(np.percentile(errors,99)),
                before_grip_mm=float(frames[:21].max()), holding_mm=float(frames[60:81].max()),
                release_mm=float(frames[81:96].max()), end_mm=float(frames[-1]),
                above_1mm=int((errors>1).sum()), above_10mm=int((errors>10).sum()),
                peak_hem_y_mm=float(hem.max()), frame_max_mm=frames.tolist(),
                frame_rms_mm=rms.tolist())


def run(project, demo, sweeps, output):
    info = doc(project/"data"/demo/"demo.json")
    job = project/"cache/pyrrha"/info["versions"]["lift"]["job"]
    result = doc(job/"result.json")
    assert info["verified"] and result["inputHash"] == info["versions"]["lift"]["reopened_hash"]
    shape = (121,result["vertexCount"],3)

    def positions(path, expected):
        assert path.stat().st_size == 4*shape[0]*shape[1]*3
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
        return np.memmap(path,"<f4","r",shape=shape)

    reference = dict(data=positions(job/"output/positions.bin",result["outputHash"]),
                     iterations=iteration_counts(job),settings="published")
    takes = {"published":reference}
    report = dict(samples={},groups={},pairs={},failures={})
    groups = {}
    for i,root in enumerate(sweeps):
        records = doc(root/"summary.json")
        for key, meta in records.items():
            name = "{}-{}".format(i,key)
            assert meta["input_hash"] == result["inputHash"]
            if meta["exit_code"]:
                report["failures"][name] = meta
                continue
            directory = root/key
            poses = positions(directory/"poses.bin",meta["sha256"])
            k = meta["settings"]
            meta["actual_method"] = actual_method(directory)
            parts = k.split(",")
            assert meta["actual_method"] == (parts[3] if len(parts)>3 else "diag")
            groups.setdefault(k,[]).append(name)
            assert meta["tracking_mm"] <= 0.5
            assert min(meta["proxy_margin_mm"],meta["visible_margin_mm"]) >= -0.001
            count = iteration_counts(directory)
            assert len(count) == 120*info["substeps"]
            takes[name] = dict(data=poses,iterations=count,settings=k)
            meta.update(drive_quality(directory,info["grip"]))
            report["samples"][name] = meta
    for a,b in combinations(takes,2):
        report["pairs"][a+" vs "+b] = compare(takes[a],takes[b],info["hem"])
    for k,names in groups.items():
        records = [report["samples"][name] for name in names]
        summary = dict(n=len(names),runs=names)
        for key in ("seconds","solve_seconds","peak_iterations","tracking_mm","visible_margin_mm",
                    "hand_mm","collar_mm"):
            summary[key] = statistics.median(r[key] for r in records)
        if all("timings" in r for r in records):
            summary["timings"] = {field:statistics.median(r["timings"][field] for r in records)
                                  for field in records[0]["timings"]}
        if all("0" in r.get("shared_device_mib",{}) for r in records):
            summary["max_sampled_device_delta_mib"] = max(r["shared_device_mib"]["0"]["delta"]
                                                         for r in records)
        within = [report["pairs"][a+" vs "+b] for a,b in combinations(names,2)]
        if within:
            for field in ("peak_mm","p95_mm","p99_mm","peak_hem_y_mm","before_grip_mm",
                          "holding_mm","release_mm","end_mm"):
                summary["max_pair_"+field] = max(r[field] for r in within)
        report["groups"][k] = summary
        print(k,summary)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("demo")
    parser.add_argument("output",type=Path)
    parser.add_argument("sweeps",nargs="+",type=Path)
    run(**vars(parser.parse_args()))
