"""Reconstruct the frozen restart marker from trial histories, without fitting.

The "extra" decision concerns the proposed update, not substep initialization.
Under skip the flagged proposals are counted separately, with no inferred
counterfactual gain or rejection. Energies use the solver's objective scale.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from compare_recovery import csv_rows
from study_trace import require


def classify(current, previous, gain):
    comparable = all(math.isfinite(x) and x > 0. for x in (current, previous, gain))
    return comparable, comparable and current <= .25*previous and gain <= .10*previous


def legacy(rows):
    """Legacy 'j' is zero-based. Rejections stored no transferable history."""
    pairs = []
    previous = None
    for r in rows:
        adjacent = (previous and r["step"] == previous["step"]
                    and int(r["j"]) == int(previous["j"])+1 and int(previous["accepted"]))
        comparable, flag = classify(float(r["previousGain"]), float(previous["previousGain"]),
                                    float(previous["gain"])) if adjacent else (False, False)
        pairs.append(dict(step=int(r["step"]), iteration=int(r["j"])+1, attempt=1,
                          marked=int(flag), comparable=int(comparable),
                          reason="accepted" if int(r["accepted"]) else "energy",
                          gain=float(r["gain"]) if int(r["accepted"]) else 0.))
        previous = r
    return pairs


def checked(rows):
    prev, regular = None, None
    for r in rows:
        kind = r["kind"]
        if kind in ("line", "cubic"):
            continue
        i = int(r["iteration"])
        step = int(r["step"])
        start, raw, kept = [float(r[v]) for v in ("start", "raw", "kept")]
        if kind == "newton":
            adjacent = (prev and prev["step"] == step and prev["iteration"]+1 == i
                        and prev["ratio"] == float(r["ratio"]) and start == prev["kept"])
            drop = start-kept
            comparable, flag = classify(drop, prev["drop"], prev["gain"]) if adjacent else (False, False)
            regular = (step, i, comparable, flag, drop)
            continue
        require(kind in ("initial", "extra"), "Unknown trial")
        code = r["reason"]
        attempt = int(r["attempt"])
        comparable = flag = False
        drop = math.nan
        if kind == "extra":
            require(regular and regular[:2] == (step, i), "Missing Newton update")
            comparable, flag, drop = regular[2:]
            require(int(r["comparable"]) == comparable and int(r["marked"]) == flag,
                    "Marker does not follow consecutive accepted updates")
            if comparable:
                require(float(r["priorNewtonDrop"]) == prev["drop"]
                        and float(r["priorExtraDrop"]) == prev["gain"]
                        and float(r["newtonDrop"]) == drop, "Incorrect predictors")
        else:
            require(i == 0 and not int(r["marked"]), "Unexpected initial marker")
        approved = code == "accepted"
        if attempt:
            require(attempt == 1 and code in ("energy", "accepted", "nonfinite")
                    and 0 < float(r["alpha"]) <= 1. and math.isfinite(start), "Invalid trial")
            require(approved == (math.isfinite(raw) and raw < start), "Acceptance mismatch")
            require((code == "nonfinite") == (not math.isfinite(raw)), "Wrong finite flag")
            require(math.isfinite(kept), "Nonfinite accepted energy")
            if approved:
                require(raw == kept, "Accepted objective not retained")
        else:
            require(code in ("skip", "motion", "feasible", "bounded", "baseline")
                    and (code != "skip" or flag), "Wrong cancellation reason")
        trial = dict(step=step, iteration=i, kind=kind, ratio=float(r["ratio"]),
                     attempt=attempt, comparable=int(comparable), marked=int(flag),
                     reason=code, start=start, raw=raw, kept=kept, drop=drop,
                     gain=start-raw if approved else 0.,
                     rollback=abs(start-kept) if attempt and not approved else 0.)
        yield trial
        prev = trial if kind == "extra" and approved else None


def ratio(n, d):
    return n/d if d else None


def measure(extra):
    obs = [x for x in extra if x["attempt"]]
    bad = [x for x in obs if x["reason"] != "accepted"]
    reject = [x for x in bad if x["marked"]]
    ok = [x for x in obs if x["marked"] and x["reason"] == "accepted"]
    flagged = len(reject)+len(ok)
    gain = math.fsum(x["gain"] for x in obs)
    lost = math.fsum(x["gain"] for x in ok)
    result = dict(attempts=len(obs), accepted=len(obs)-len(bad), rejected=len(bad),
                  markedRejected=len(reject), markedAccepted=len(ok), unmarkedRejected=len(bad)-len(reject),
                  unpaired=sum(not x["comparable"] for x in obs), precision=ratio(len(reject),flagged),
                  coverage=ratio(len(reject),len(bad)), totalGain=gain, flaggedGain=lost,
                  gainShare=ratio(lost,gain), markedRejectSteps=len({x["step"] for x in reject}))
    if ok:
        r = max(ok, key=lambda x:x["gain"])
        result.update(largestAcceptedStep=r["step"], largestAcceptedIteration=r["iteration"],
                      largestAcceptedGain=r["gain"])
    return result


def summarize(extra):
    result = measure(extra)
    by_step = Counter(x["step"] for x in extra if x["marked"] and x["attempt"] and x["reason"] != "accepted")
    if by_step:
        k = max(by_step, key=lambda t:(by_step[t],-t))
        left = measure([x for x in extra if x["step"] != k])
        result.update(peakStep=k, peakCount=by_step[k], peakShare=by_step[k]/result["markedRejected"],
                      remainingMarkedRejections=left["markedRejected"], remainingPrecision=left["precision"],
                      remainingCoverage=left["coverage"])
    return result


def audit(rows):
    trials = list(checked(rows))
    extra = [x for x in trials if x["kind"] == "extra"]
    initial = [x for x in trials if x["kind"] == "initial"]
    r = summarize(extra)
    r.update(initialAttempts=sum(x["attempt"] for x in initial),
             initialRejected=sum(x["attempt"] and x["reason"] != "accepted" for x in initial),
             peakRollbackError=max((x["rollback"] for x in trials),default=None))
    for key, group in (("initial",initial),("extra",extra)):
        counts = Counter(x["reason"] for x in group)
        for label in ("motion","skip","feasible","bounded","baseline","nonfinite","energy"):
            r[key+label.title()] = counts[label]
    return r, [x for x in extra if x["marked"]]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file", type=Path)
    cli.add_argument("--old", action="store_true")
    args = cli.parse_args()
    source = csv_rows(args.file)
    summary = summarize(legacy(source)) if args.old else audit(source)[0]
    print(json.dumps(summary, allow_nan=False, indent=2))
