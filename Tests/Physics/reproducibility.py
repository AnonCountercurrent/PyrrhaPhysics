"""Compare two non-published replays. Statistics are world-space millimeters."""
import argparse
import csv
import json
import math
from pathlib import Path
import statistics
import struct


def compare(first, second, spec, anchors=()):
    n = spec["vertexCount"]
    start = spec["startFrame"]
    assert all(0 <= i < n for i in anchors)
    size = n*12
    frames = []
    with (first/"poses.bin").open("rb") as a, (second/"poses.bin").open("rb") as b:
        for frame in range(start, spec["endFrame"]+1):
            left, right = a.read(size), b.read(size)
            assert len(left)==len(right)==size
            deltas = [tuple(1000*(x-y) for x,y in zip(p,q)) for p,q in
                      zip(struct.iter_unpack("<fff", left), struct.iter_unpack("<fff", right))]
            lengths = [math.sqrt(sum(x*x for x in d)) for d in deltas]
            assert all(math.isfinite(v) for v in lengths)
            peak = max(lengths)
            value = dict(frame=frame, rms_mm=math.sqrt(sum(v*v for v in lengths)/n),
                         max_mm=peak, vertex=lengths.index(peak),
                         over_1mm=sum(v>1 for v in lengths), over_10mm=sum(v>10 for v in lengths))
            if anchors:
                value["anchor_dy_mm"] = statistics.mean(deltas[i][1] for i in anchors)
            frames.append(value)
        assert not a.read(1) and not b.read(1)

    def counts(folder):
        with (folder/"steps.csv").open(newline="") as f:
            return [int(r["iterations"]) for r in csv.DictReader(f)]

    a,b = counts(first), counts(second)
    assert len(a)==len(b)==(len(frames)-1)*spec["physics"]["substeps"]
    stats = dict(first_iteration_change=next((i for i,(x,y) in enumerate(zip(a,b),1) if x!=y),None),
                 first_over_1mm=next((d["frame"] for d in frames if d["max_mm"]>1),None),
                 median_rms_mm=statistics.median(d["rms_mm"] for d in frames),
                 peak_rms_mm=max(d["rms_mm"] for d in frames),
                 peak=max(frames, key=lambda v:v["max_mm"]))
    if anchors:
        stats["max_anchor_dy_mm"] = max(abs(d["anchor_dy_mm"]) for d in frames)
    return dict(summary=stats,frames=frames)


def compare_sweeps(first, second, job, output, anchors):
    spec = json.loads((job/"job.json").read_text(encoding="utf-8"))
    a, b = [json.loads((folder/"summary.json").read_text(encoding="utf-8")) for folder in (first,second)]
    results = {}
    for case in sorted(set(a).intersection(b)):
        one, two = a[case], b[case]
        if one["settings"] != two["settings"]:
            raise ValueError("Mismatched replay parameters.")
        for entry in (one,two):
            if entry.get("input_hash", spec["inputHash"]) != spec["inputHash"]:
                raise ValueError("Different physical input.")
        key = one["settings"]
        if one["exit_code"] or two["exit_code"]:
            results[key] = {"completed":False}
            continue
        data = compare(first/case,second/case,spec,anchors)
        print(key,data["summary"])
        results[key] = data
    with output.open("x",encoding="utf-8") as f:
        json.dump(results, f, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("first","second","job","output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--anchors", type=int, nargs="+", default=[])
    args = parser.parse_args()
    compare_sweeps(args.first,args.second,args.job,args.output,args.anchors)
