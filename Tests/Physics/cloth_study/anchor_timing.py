"""Time observation, logging and moving support on immutable private Worker copies.

All trials use a new process and an isolated project. Only the modes
'moving' and 'detail' apply experimental forces. 'watch' and 'events'
maintain history but send no anchor to either contact kernel.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

from force_audit import resistance_from_log
from static_plate import request_job, rows
from study_trace import capture, read_json, require
from worker_timing import one

TRIALS = ("stock", "off", "watch", "events", "moving", "detail")


def histories(folder, trial, steps):
    watch = trial in ("watch", "events")
    detail = trial in ("events", "detail")
    base = trial in ("stock", "off")
    summary = folder/("watch-anchors.csv" if watch else "accepted-anchors.csv")
    pairs = folder/("watch-pairs.csv" if watch else "anchor-pairs.csv")
    files = {p.name for p in folder.glob("*.csv")}
    expected = set() if base else {summary.name}
    if detail:
        expected.add(pairs.name)
    require(files == expected, "Unexpected or missing recording "+str(files))
    if base:
        return dict(selected=None, moves=None, lost=None, sliding=None, ambiguous=None, recordingBytes=0)
    table = rows(summary)
    require([int(x["step"]) for x in table] == list(range(1, steps+1)), "Missing history update")
    def total(key):
        return sum(int(x[key]) for x in table)
    n = total("selected")
    require(n > 0, "No observations in fixture")
    if detail:
        with pairs.open() as f:
            require(sum(1 for line in f) == 1+n, "Incomplete anchor stream")
    return dict(selected=n, moves=total("moved"), lost=total("lost"), sliding=total("sliding"),
                ambiguous=total("ambiguous"), recordingBytes=sum((folder/p).stat().st_size for p in expected))


def check(root, expected):
    z = capture(root)
    steps = z.steps[-1]
    activity = rows(root/"steps.csv")
    contacts = rows(root/"contact.csv")
    require([int(x["step"]) for x in activity] == list(range(1, steps+1)), "Missing step")
    require(len(contacts) == len(z.faces)*steps and
            {(int(x["step"]), int(x["collider"])) for x in contacts} ==
            {(k,j) for k in range(1,steps+1) for j in range(len(z.faces))}, "Contact stream mismatch")
    fixed = z.job["physics"]["fixedWorldVertices"]
    err = np.linalg.norm(z.cloth[:,fixed]-z.cloth[0,fixed], axis=-1).max(initial=0.)
    peak = max(float(x["fixed_error_m"]) for x in activity)
    proxy = 1.e3*min(float(x["proxy_margin_m"]) for x in contacts)
    target = 1.e3*min(float(x["target_margin_m"]) for x in contacts)
    track = 1.e3*max(float(x["tracking_m"]) for x in contacts)
    require(proxy > 0 and target > 0 and peak == err == 0., "Contact or fixed point check failed")
    require(sum(int(x["iterations"]) for x in activity) == expected, "Unexpected iteration count")
    shift = 1000*(z.cloth.astype(float).mean(axis=1)-z.cloth[0].astype(float).mean(axis=0))
    drift = None
    if z.cloth.shape == (140,49,3) and len(z.faces) == 2:
        center = np.mean([b.astype(float).mean(axis=1) for b in z.observed], axis=0)
        height = shift[:,1]-1.e3*center[:,1]
        drift = height[30]-height[120]
    return dict(proxyMinMm=proxy, targetMinMm=target, trackingMaxMm=track, fixedMm=peak*1.e3,
                records=len(contacts), drift3Mm=drift, outputHash=read_json(root/"result.json")["outputHash"])


def trial_run(build, modules, job, folder, stock, trial, delta):
    require(trial in TRIALS, "Unknown trial")
    folder.mkdir(parents=True)
    manifest = read_json(job/"job.json")
    steps = manifest["physics"]["substeps"]*(manifest["endFrame"]-manifest["startFrame"])
    if trial not in ("off", "stock"):
        request_job(folder, job, delta, detail=trial in ("events", "detail"), bridge=True,
                    moving=True, watch=trial in ("watch", "events"))
    r = one(build, job, folder, modules=modules if trial != "stock" else None, baseline=stock)
    require(r["code"] == 0, "Inspect "+str(folder))
    root = folder/"cache/pyrrha"/job.name
    r.update(histories(folder, trial, steps), **check(root, r["newton"]))
    r.update(kappa=resistance_from_log(folder/"process.txt"))
    return r


def times(build, modules, jobs, root, delta=.00005, rounds=6):
    require(rounds >= 0 and bool(jobs), "No jobs")
    root.mkdir(parents=True)
    writer = None
    with (root/"timing.csv").open("x", newline="", encoding="utf-8-sig") as f:
        for name, source in jobs.items():
            require(name and name not in (".","..") and Path(name).name == name, "Invalid case")
            job = Path(source).resolve()
            stock = root/name/"stock-0/cache/pyrrha"/job.name
            for i in range(rounds+1):
                for pos, j in enumerate([0,1,5,2,4,3] if i else range(6)):
                    trial = TRIALS[(j+max(0,i-1)) % 6]
                    work = root/name/(trial+"-"+str(i))
                    result = trial_run(build, modules, job, work, stock, trial, delta)
                    row = dict(scene=name, trial=trial, round=i, position=pos, yieldM=delta, **result)
                    if writer is None:
                        writer = csv.DictWriter(f, list(row))
                        writer.writeheader()
                    writer.writerow(row)
                    f.flush()
                    print(name, i, trial, result["newton"], result["selected"], result["workerS"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("build", "modules", "jobs", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--delta", type=float, default=.00005)
    a = parser.parse_args()
    times(a.build.resolve(), a.modules.resolve(), read_json(a.jobs), a.output.resolve(), a.delta, a.rounds)
