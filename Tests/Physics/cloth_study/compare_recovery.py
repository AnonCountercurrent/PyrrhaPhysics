"""Compare a resumed CUDA research trajectory to its uninterrupted counterpart."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from study_trace import read_json, require


def csv_rows(path):
    with path.open(encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        # Early per-step logs repeated the same CSV header.
        return [r for r in reader if list(r.values()) != reader.fieldnames]


def first(delta, cut, eps=0.):
    where = np.flatnonzero(np.abs(delta) > eps)
    return cut+1+int(where[0]) if len(where) else None


def compare(job, full, other, cut, restored=True):
    j = read_json(job/"job.json")
    n = j["vertexCount"]
    count = n+sum(c["vertexCount"] for c in j["physics"]["colliders"])
    skip = 0 if restored else cut
    a = full/"trace"
    b = other/"trace"
    s = read_json(a/"study.json")
    t = read_json(b/"study.json")
    require(s["inputHash"] == j["inputHash"] == t["inputHash"], "Incompatible input")
    if restored:
        prefix = (cut+1)*(count*2-n)*3*4
        require((a/"accepted.bin").read_bytes()[:prefix] == (b/"accepted.bin").read_bytes()[:prefix],
                "Replay prefix changed")

    def points(trace, offset):
        return np.fromfile(trace/"coordinates64.bin", "<f8").reshape(-1, count, 3)[offset:]

    x, y = points(a, cut), points(b, skip)
    require(x.shape == y.shape == (s["steps"]-cut, count, 3), "Incomplete trace")
    error = np.linalg.norm(x-y, axis=-1)*1000
    require(np.isfinite(error).all(), "Non-finite trace")
    maximum = error.max(axis=1)
    result = dict(cut=cut, restored=int(restored), firstPosition=first(maximum, cut),
                  firstAboveNm=first(maximum, cut, .000001), firstStepMm=maximum[0],
                  peakMm=maximum.max(), peakStep=cut+1+int(maximum.argmax()),
                  clothMaxMm=error[:, :n].max(), bodyMaxMm=error[:, n:].max(),
                  peakSlipMm=np.linalg.norm((x[:, :n]-y[:, :n]).mean(axis=1)-
                                            (x[:, n:]-y[:, n:]).mean(axis=1), axis=1).max()*1000,
                  lastMm=maximum[-1], p95Mm=np.percentile(error, 95),
                  newtonDelta=t["newton"]-s["newton"])
    active = []
    for root, offset in ((full, cut), (other, skip)):
        mat = np.loadtxt(root/"accepted-anchors.csv", delimiter=",", skiprows=1, ndmin=2)[offset:]
        require(np.array_equal(mat[:, 0], np.arange(cut+1, s["steps"]+1)), "Missing or repeated commits")
        active.append(mat)
    z, w = active
    count_change = np.any(z[:, 1:13] != w[:, 1:13], axis=1)
    force_gap = np.linalg.norm(z[:, 16:19]-w[:, 16:19], axis=1)
    first_force = force_gap[0]
    result.update(firstCounts=first(count_change, cut), countChanges=int(count_change.sum()),
                  firstForceDeltaN=first_force, peakForceDeltaN=force_gap.max(),
                  peakElasticDeltaM=abs(z[:, 13]-w[:, 13]).max(), committed=int(z[0, 12]),
                  lastSupported=int(z[:, 0][z[:, 6] > 0].max(initial=0)),
                  lastSupportedOther=int(w[:, 0][w[:, 6] > 0].max(initial=0)))

    def anchors(root):
        with (root/"anchor-pairs.csv").open() as f:
            rows = [line for line in f if line.split(",")[0].isdigit() and int(line.split(",")[0]) > cut]
        if not rows:
            return np.empty((0, 20))
        vals = np.loadtxt(rows, delimiter=",", ndmin=2)
        return vals[np.lexsort(vals[:, [2, 1, 0]].T)]

    u, v = anchors(full), anchors(other)
    o, p = u[u[:, 0] == cut+1], v[v[:, 0] == cut+1]
    labels = [0, 1, 2, 3, 4, 5, 8, 9]
    same = np.array_equal(o[:, labels], p[:, labels])
    result.update(firstMatchingKeys=int(same), allMatchingKeys=int(np.array_equal(u[:, labels], v[:, labels])),
                  firstStateErrorM=abs(o[:, 11:13]-p[:, 11:13]).max(initial=0.) if same else None,
                  firstBetaError=abs(o[:, 6:8]-p[:, 6:8]).max(initial=0.) if same else None)
    decisions, normals = [], []
    for path in (full, other):
        records = [row for row in csv_rows(path/"trials.csv") if int(row["step"]) > cut]
        normal = [row for row in records if row["kind"] == "newton"]
        require(len(normal) > 0, "Missing energy trace")
        actions = [(int(r["step"]), int(r["iteration"]), r["kind"], r["reason"], float(r["alpha"]))
                   for r in records if r["kind"] in ("initial", "extra", "newton")]
        decisions.append(actions)
        normals.append(normal[0])
    aa, bb = decisions
    diff = next((min(a[0], b[0]) for a, b in zip(aa, bb) if a != b), None)
    if diff is None and len(aa) != len(bb):
        diff = (aa if len(aa)>len(bb) else bb)[min(len(aa), len(bb))][0]
    r0, r1 = normals
    result.update(firstDecision=diff, firstAlpha=float(r0["alpha"]), resumedAlpha=float(r1["alpha"]),
                  firstStartDelta=abs(float(r0["start"])-float(r1["start"])),
                  firstKeptDelta=abs(float(r0["kept"])-float(r1["kept"])))
    contact = []
    for path in (a, b):
        rows = [r for r in csv_rows(path/"contact.csv") if int(r["step"]) > cut]
        contact.append(np.array([float(r["proxy_margin_m"]) for r in rows]))
    require(contact[0].shape == contact[1].shape and len(contact[0]), "Missing gap")
    result.update(minMarginMm=1000*contact[1].min(), maxMarginChangeMm=1000*abs(contact[1]-contact[0]).max())
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("job", "reference", "candidate"):
        cli.add_argument(key, type=Path)
    cli.add_argument("cut", type=int)
    cli.add_argument("--fresh", action="store_true")
    opt = cli.parse_args()
    print(json.dumps(compare(opt.job, opt.reference, opt.candidate, opt.cut, not opt.fresh),
                     default=float, allow_nan=False, indent=2))
