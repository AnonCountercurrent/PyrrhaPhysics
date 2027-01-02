"""Check one line-search history against the seam probe and device stopping test."""
import argparse
from collections import Counter
import csv
import math
from pathlib import Path

import numpy as np

from force_audit import resistance_from_log
from seam_metrics import export, keep, load


def rows(path, step=None):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if step is None or int(r["step"]) == step]


def verify_residual(r, dt, points):
    v = [float(r[k]) for k in ("dx", "dy", "dz")]
    m, h, threshold, speed = (float(r[k]) for k in ("residualM", "hostMaxM", "limitM", "velocityMS"))
    i, axis, outside = (int(r[k]) for k in ("point", "axis", "exceedingPoints"))
    keep(all(math.isfinite(x) for x in [m,h,threshold,speed]+v) and threshold > 0.,
         "Non-finite direction or invalid threshold")
    keep(0 <= i < points and 0 <= axis < 3 and 0 <= outside <= points, "Bad peak index")
    keep(m == h == abs(v[axis]) == max(map(abs, v)), "Host and solver translation differ")
    keep(math.isclose(m/dt, speed, rel_tol=1.e-12), "Expected a velocity in m/s")
    keep(int(r["converged"]) == int(m <= threshold) == int(outside == 0), "Inconsistent stopping test")
    return dict(point=i, axis="xyz"[axis], mmS=speed*1000, limitMmS=threshold/dt*1000,
                ratioToLimit=m/threshold, stepMicrometres=m*1.e6, axisMetres=v[axis],
                exceedingPoints=outside, passed=int(r["converged"]))


def verify_rest(root, scene):
    rest = rows(root/"residual-rest.csv")
    x = np.array([[float(d[k]) for k in "xyz"] for d in rest])
    expected = (np.asarray(scene["pointsMm"], float)*.001).astype("<f4")
    keep([int(d["point"]) for d in rest] == list(range(len(expected))) and np.array_equal(x,expected),
         "Trace vertex order does not agree with the submitted rest buffer")


def analyze(root, step):
    scene = load(root/"scene.json")
    settings = scene["substeps"]
    steps = rows(root/"result/steps.csv")
    keep([int(r["step"]) for r in steps] == list(range(1,len(steps)+1)), "Broken accepted prefix")
    failed = not (root/"result/summary.json").exists()
    if failed:
        msg = (root/"probe.log").read_text(errors="replace")
        keep("Invalid CUDA world at step {} (Newton limit ".format(len(steps)+1) in msg,
             "Expected a documented failing step")
    else:
        keep(len(steps) == settings*scene["frames"], "Missing expected final frame")
    keep(1 <= step <= len(steps)+int(failed), "Step not present")

    trials = rows(root/"trials.csv",step)
    regular = [r for r in trials if r["kind"] == "newton"]
    keep(bool(regular), "No Newton iterations")
    trace = rows(root/"residuals.csv")
    require_steps = [int(r["step"]) for r in trace if int(r["iteration"]) == 1]
    keep(require_steps == list(range(1,len(steps)+1+int(failed))), "Missing or invalid residual step")
    residual = [r for r in trace if int(r["step"]) == step]
    verify_rest(root,scene)
    expected = list(range(1,len(regular)+1))
    for items in [regular,residual]:
        keep([int(r["iteration"]) for r in items] == expected, "Unmatched Newton iterations")
    accepted = step <= len(steps)
    if accepted:
        keep(len(regular) == int(steps[step-1]["iterations"]), "Accepted iteration count differs")
    keep(accepted == (regular[-1]["reason"] == "stop"), "Termination mismatch")
    keep(all(r["kind"] in ("newton","line","cubic") for r in trials),
         "Use plain Newton without prediction")
    att = Counter(int(r["iteration"]) for r in trials if r["kind"] in ("line","cubic"))
    keep(set(att) == set(expected), "Missing line search trial")
    dt = 1./(30*settings)
    size = len(scene["pointsMm"])
    seam = set(scene["a"]+scene["b"])
    result = []
    for a,b in zip(regular,residual):
        c = verify_residual(b,dt,size)
        i = c["point"]
        it = int(a["iteration"])
        component = int(i >= scene["secondVertex"])
        point = i-component*scene["secondVertex"]
        uv = scene["panels"][component]["uv"][point]
        take = {k:float(a[k]) for k in ("feasible","toi","bounded","alpha","start","kept","newtonDrop")}
        keep(all(math.isfinite(v) for v in take.values()) and
             take["start"]-take["kept"] == take["newtonDrop"], "Bad line-search energy")
        result.append(dict(case=root.name,step=step,frame=step/settings,accepted=int(accepted),
                           iteration=it,trials=att[it],reason=a["reason"],**take,**c,
                           panel="AB"[component],localPoint=point,uMm=uv[0],vMm=uv[1],
                           onSeam=int(i in seam),fixed=int(i in scene["fixed"])))
    totals = dict(case=root.name,step=step,frame=step/settings,accepted=int(accepted),
                  kappa=resistance_from_log(root/"probe.log",scene.get("resistance",1.e8)),
                  substeps=settings,iterations=len(result),trials=sum(att.values()),
                  fullSteps=sum(r["alpha"]==1. for r in result),
                  decreases=sum(r["newtonDrop"]>0. for r in result),
                  finalMmS=result[-1]["mmS"],limitMmS=result[-1]["limitMmS"],
                  minRatio=min(r["ratioToLimit"] for r in result),
                  lastPoint=result[-1]["point"],lastPanel=result[-1]["panel"],
                  exceedingPoints=result[-1]["exceedingPoints"])
    return totals,result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run",type=Path)
    cli.add_argument("step",type=int)
    cli.add_argument("output",type=Path)
    args = cli.parse_args()
    summary,history = analyze(args.run,args.step)
    export(args.output,history)
    print(summary)
