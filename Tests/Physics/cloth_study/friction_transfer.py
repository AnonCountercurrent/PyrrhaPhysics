"""Leave out one complete fabric at a time. Never emit the input tables.

This small-sample benchmark asks whether measuring one or two known
surfaces helps predict another known surface for a new cloth. The target
surface and its load schedule are inseparable in the primary comparison.
"""
import argparse
import csv
from itertools import combinations
from pathlib import Path

import numpy as np

from friction_supplement import read_tables, calibrated, ANGLES
from study_trace import require

MODELS = ("constant", "trainMean", "trainMedian", "oneProxy", "twoProxies", "samePair")


def predict_one(train, y, query):
    """Unpenalized intercept and unit ridge penalty on standardized slopes."""
    require(train.ndim == 2 and train.shape == (len(y), len(query)) and len(y) > 1,
            "Unexpected training panel")
    mean = train.mean(axis=0)
    scale = train.std(axis=0)
    scale = np.where(scale > 1.e-12, scale, 1.)
    x = (train-mean)/scale
    slopes = np.linalg.solve(x.T@x+np.eye(x.shape[1]), x.T@(y-y.mean()))
    return max(0., float(y.mean()+((query-mean)/scale)@slopes))


def holdout(panel, surface, proxies, low=None):
    """Rows are fabrics. Last column of the returned model set is a separate reference."""
    require(panel.ndim == 2 and len(panel) >= 3 and np.isfinite(panel).all() and (panel >= 0).all(),
            "Expected a nonnegative complete matrix")
    require(len(proxies) == 2 and len({surface, *proxies}) == 3 and
            all(0 <= x < panel.shape[1] for x in (surface, *proxies)), "Bad proxy or target")
    require(low is None or low.shape == panel.shape, "Bad load-change matrix")
    target = panel[:, surface] if low is None else low[:, surface]
    require(np.isfinite(target).all() and (target >= 0).all(), "Missing target values")
    answers = []
    x = panel[:, proxies]
    for i in range(len(panel)):
        # No measurement of the target on the held-out fabric enters training.
        other = np.arange(len(panel)) != i
        y = target[other]
        answers.append([.35, y.mean(), np.median(y),
                        predict_one(x[other, :1], y, x[i, :1]),
                        predict_one(x[other], y, x[i]),
                        panel[i, surface]])
    return np.array(answers)


def compare(mu, proxies=(0, 1), held=2, low=None):
    """Use two of three trials as inputs and keep fabric IDs intact across directions."""
    require(mu.ndim == 4 and mu.shape[2:] == (3, 3) and np.isfinite(mu).all() and (mu >= 0).all(),
            "Expected fabric / condition / angle / replicate")
    require(held in (0, 1, 2), "Bad trial")
    targets = [j for j in range(mu.shape[1]) if j not in proxies]
    require(bool(targets), "No target surface")
    if low is not None:
        require(low.shape == mu.shape[:2] and np.isfinite(low).all() and (low >= 0).all(),
                "Bad load-change sample")
    columns = np.delete(mu, held, axis=3).mean(axis=3)
    errors, hits, keys = [], [], []
    for j in targets:
        for d in (range(3) if low is None else [1]):
            pred = holdout(columns[:, :, d], j, proxies, low)
            observations = mu[:, j, d]
            actual = observations[:, held] if low is None else low[:, j]
            errors.append(pred-actual[:, None])
            if low is None:
                hits.append((pred >= observations.min(axis=1, keepdims=True)) &
                            (pred <= observations.max(axis=1, keepdims=True)))
            keys.append((j, ANGLES[d]))
    return keys, np.stack(errors, axis=1), np.stack(hits, axis=1) if hits else None


def metrics(error, hits, **tags):
    abs_err = np.abs(error)
    for col, name in enumerate(MODELS):
        e = abs_err[:, :, col]
        gap = e-abs_err[:, :, 1]
        yield dict(**tags, method=name, n=e.size, mae=e.mean(),
                   rmse=np.sqrt((e**2).mean()), median=np.median(e),
                   p95=np.percentile(e, 95), maximum=e.max(),
                   withinThree=int(hits[:, :, col].sum()) if hits is not None and name != 'samePair' else None,
                   fabrics=len(e), betterThanMean=int((gap.mean(axis=1) < -1.e-12).sum()))


def evaluate(mu, low):
    overall, details, repeats, pairs = [], [], [], []
    for sweep in (None, low):
        task = "repeat" if sweep is None else "load50"
        keys, error, hits = compare(mu, low=sweep)
        overall.extend(metrics(error, hits, task=task))
        for i in range(len(mu)):
            chunk = hits[i:i+1] if hits is not None else None
            details.extend(metrics(error[i:i+1], chunk, task=task, split="fabric", id=i+1))
        for split, axis in (("condition", 0), ("degrees", 1)):
            for value in sorted(set(k[axis] for k in keys)):
                mask = np.array([k[axis] == value for k in keys])
                chunk = hits[:, mask] if hits is not None else None
                details.extend(metrics(error[:, mask], chunk, task=task, split=split,
                                       id=value+1 if axis == 0 else value))
        for held in (0, 1, 2):
            _, e, h = compare(mu, held=held, low=sweep)
            repeats.extend(metrics(e, h, task=task, omitted=held+1))
        for i, j in combinations(range(mu.shape[1]), 2):
            _, e, h = compare(mu, proxies=(i, j), low=sweep)
            pairs.extend(metrics(e, h, task=task, proxy1=i+1, proxy2=j+1))
    return dict(overall=overall, details=details, repeats=repeats, choices=pairs)


def analyze(path):
    signal, mu, cart, extra, tail, low = read_tables(path)
    physical, dp, match = calibrated(signal, mu, (cart+extra)[None, :, None, None])
    sweep, ds, other = calibrated(tail, low, (cart+50.)[None, :])
    require(match.all() and other.all(), "Signal and coefficient disagree beyond printed precision")
    result = evaluate(mu, low)
    result["signals"] = evaluate(physical, sweep)["overall"]
    checks = []
    for j in range(len(cart)):
        spread = mu[:, j].std(axis=-1, ddof=1)
        avg = mu[:, j].mean(axis=-1)
        contrast = (avg.max(axis=1)-avg.min(axis=1))/avg.max(axis=1)
        checks.append(dict(condition=j+1, fixedTable=2*j+1, loadTable=2*j+2, cartG=cart[j],
                           fixedAdditionalG=extra[j], transferAdditionalG=50,
                           fixedReadings=dp[:, j].size, transferReadings=ds[:, j].size,
                           peakFixedDifference=dp[:, j].max(), peakTransferDifference=ds[:, j].max(),
                           medianWithinSD=np.median(spread), peakWithinSD=spread.max(),
                           aboveFivePercent=int((contrast > .05).sum())))
    result["checks"] = checks
    # Express the 50 g test in force units, using actual cart masses.
    columns, error, _ = compare(mu, low=low)
    weight = np.array([(cart[j]+50.)*9.81 for j, _ in columns])  # g * m/s^2 gives mN
    result["force"] = list(metrics(error*weight[None, :, None], None, task="dragMilliN"))
    return result


def run(source, out):
    results = analyze(source)
    out.mkdir(parents=True)
    for table, rows in results.items():
        with (out/(table+".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    for r in results["overall"]:
        print(r["task"], r["method"], r["n"], "MAE", round(r["mae"], 5))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("supplement", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    run(a.supplement, a.output)
