"""Re-evaluate repeated Worker outputs against every repeated fine reference."""
import argparse
import csv
from pathlib import Path
import numpy as np

from material_metrics import capture, expand, measure, norm, period, read_json, require, rows, sections, stream, summarize


def repeated(root, timings, output):
    with (timings/"timing.csv").open(encoding="utf-8-sig") as f:
        runs = [x for x in csv.DictReader(f) if int(x["round"]) != 0]
    selection = read_json(root/"selection.json")
    n = len(selection["basePoints"])
    fine = np.array(read_json(root/"full-map.json"))
    angles = np.arange(72)*np.pi/36
    directions = np.stack((np.cos(angles),np.sin(angles)))
    mats = {}
    masks = None
    samples, output_rows = [], []
    for run in runs:
        name, trial = run["case"], int(run["round"])
        rec = read_json(root/(name+"-85-a.json"))
        old = root/"project/cache/pyrrha"/rec["job"]
        directory = timings/(name+"-"+str(trial))/"cache/pyrrha"/rec["job"]
        a, b = capture(old), capture(directory)
        require(a.job["inputHash"] == b.job["inputHash"] == run["inputHash"], "Changed timing input")
        edges = read_json(root/(name+"-map.json"))
        if masks is None:
            xyz = expand(stream(old,a.job["samples"])[:1].astype(float), n, fine, edges)[0]*1000.
            masks = sections(xyz,selection["hem"],selection["bottom"],n,fine)
        diff = norm((a.cloth.astype(float)-b.cloth)*1000)
        k,v = np.unravel_index(diff.argmax(), diff.shape)
        with (directory/"contact.csv").open(encoding="utf-8-sig") as f:
            cells = list(csv.DictReader(f))
        samples.append(dict(name=name, round=trial, peakMm=diff[k,v], peakFrame=int(k), peakVertex=int(v),
                            heldMaxMm=diff[60:81].max(), earlyMaxMm=diff[85:101].max(),
                            lateMaxMm=diff[101:].max(), proxyGapMm=min(float(x["proxy_margin_m"]) for x in cells)*1000,
                            targetGapMm=min(float(x["target_margin_m"]) for x in cells)*1000))
        mats[name,trial] = expand(b.cloth.astype(float), n, fine, edges)*1000.
    require(len(runs) == len(mats) == 36, "Expected six repeats each")
    for (name,trial), candidate in mats.items():
        for anchor in range(1,7):
            if name == "full" and anchor >= trial:
                continue
            errs = measure(mats["full",anchor], candidate, masks, directions)
            for window in ["held", "early", "late", "absolute", "tail"]:
                a,b = period(85)[window]
                output_rows.append(dict(name=name, trial=trial, reference=anchor, window=window,
                                        **summarize(errs,slice(a,b+1))))
    output.mkdir(parents=True)
    rows(output/"pairs.csv",output_rows)
    rows(output/"spread.csv",samples)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("scene", "timings", "output"):
        p.add_argument(k, type=Path)
    opts = p.parse_args()
    repeated(opts.scene, opts.timings, opts.output)
