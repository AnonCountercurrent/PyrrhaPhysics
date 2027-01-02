"""Isolate low-speed IPC friction on a free square on an inclined plate.

Run with Python and NumPy. Use a new output directory on each invocation.
All probe arguments are in SI. Summary lengths are in millimetres.
"""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sag_free import grid


def build_input(directory, slope, n=7):
    directory.mkdir()
    c = 1 / math.hypot(1, slope)
    s = slope * c

    def point(u, v, h):
        return c*u - s*h, s*u + c*h, v

    grid(directory, "body0", 9, 7, lambda i, j: point(.025*(i-4)+.0017, .025*(j-3)+.0021, 0))
    grid(directory, "cloth", n, n, lambda i, j: point(.03*(i/(n-1)-.5), .03*(j/(n-1)-.5), .00149))


def read_output(folder, inputs, slope, mu, sub, eps, frames):
    with (folder/"steps.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [int(r["step"]) for r in rows] == list(range(1, frames*sub+1))
    assert all(float(r["tracking_m"]) == 0 for r in rows)
    q = np.fromfile(folder/"frames.bin", "<f4").reshape(frames, -1, 3).astype(float)
    assert np.isfinite(q).all() and q.shape[1] == 49
    norm = np.hypot(1., slope)
    along = 1000*(q @ np.array([-1., -slope, 0.])) / norm
    assert (abs(-along-1.7) < 100).all() and (abs(q[:, :, 2]*1000-2.1) < 75).all()
    clearance = (q @ np.array([-slope, 1., 0.]))*1000/norm-1
    assert clearance.min() > 0
    initial = np.fromfile(inputs/"cloth.xyz", "<f4").reshape(-1, 3).astype(float)
    travel = along - 1000*(initial @ np.array([-1., -slope, 0.]))/norm
    displacement = travel.mean(axis=1)
    iters = np.array([int(r["newton"]) for r in rows])
    advances = np.array([float(r["seconds"]) for r in rows])
    result = dict(minGapMm=clearance.min(), spreadMm=np.ptp(travel, axis=1).max(),
                  advanceS=advances.sum(), stepP95Ms=1000*np.percentile(advances, 95),
                  iterations=int(iters.sum()), peakNewton=int(iters.max()))
    if mu and abs(slope) < mu:
        ratio = abs(slope)/mu
        expected = math.copysign(eps*1000*(1-math.sqrt(1-ratio)), slope)
        v = (displacement[119]-displacement[29])/3
        last = displacement[119]-displacement[89]
        result.update(predictionMmS=expected, speedMmS=v, lastMmS=last,
                      errorMmS=abs(v-expected), windowDiffMmS=abs(v-last))
    else:
        # The unsupported or over-limit sheet accelerates. Do not extrapolate
        # the steady branch or let the sample run off the finite support.
        t = np.arange(1, frames+1)/30
        a = 2*np.polyfit(t, displacement, 2)[0]
        result.update(accelMmS2=a, theoryAccelMmS2=9810*(slope-mu)/norm)
    return result


def run(build, out, timing):
    out.mkdir(parents=True)
    paths = (build/"runtime.txt").read_text(encoding="utf-8-sig").splitlines()
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(paths+[env["PATH"]])
    exe = build/"Release"/"PyrrhaSagFreeProbe.exe"
    rows = []
    failures = []

    def test(name, slope=.175, mu=.35, eps=.005, tol=.00001, sub=8, omit=False, invalid=None):
        inputs = out/("plate-"+str(slope))
        if not inputs.exists():
            build_input(inputs, slope)
        dest = out/name
        frames = 120 if abs(slope) < mu else (7 if mu == 0 else 15)
        args = [exe, paths[0], dest, inputs, "ordinary", frames*sub, sub, mu, tol]
        if not omit:
            args.append(eps if invalid is None else invalid)
        start = time.perf_counter()
        with (out/(name+".log")).open("xb") as log:
            proc = subprocess.run(list(map(str, args)), env=env, timeout=240, stdout=log,
                                  stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        wall = time.perf_counter()-start
        report = (out/(name+".log")).read_text(errors="replace")
        if invalid is not None:
            assert proc.returncode and "friction velocity" in report and not (dest/"engine").exists()
            return
        row = dict(case=name, slope=slope, mu=mu, fps=30, substeps=sub, frames=frames,
                   epsilonMS=eps, newtonTolMS=tol, wallS=wall, success=not proc.returncode)
        if proc.returncode:
            row["failure"] = report.strip().splitlines()[-1][:300]
            failures.append(name)
        else:
            assert "friction_m_s" in report and "velocity_tol_m_s" in report
            row.update(read_output(dest, inputs, slope, mu, sub, eps, frames))
            row["poseHash"] = hashlib.sha256((dest/"frames.bin").read_bytes()).hexdigest()
        (dest/"reading.json").write_text(json.dumps(row, allow_nan=False, indent=2))
        rows.append(row)
        print(name, row.get("speedMmS", row.get("accelMmS2", row.get("failure"))), flush=True)

    if timing:
        for e in [5, 2, 1]:
            test("warm-"+str(e), eps=e/1000)
        for i, order in enumerate([(5,2,1),(2,1,5),(1,5,2),(1,2,5),(2,5,1),(5,1,2)]):
            for e in order:
                test(f"trial-{i}-{e}", eps=e/1000)
    else:
        for i, token in enumerate(["0", "-0.001", "nan", "inf", "0.001mm"]):
            test(f"invalid-{i}", invalid=token)
        test("implicit", omit=True)
        for e in [5, 2, 1]:
            for label, slope in [("half",.175), ("high",.28), ("near",.3325),
                                 ("level",0), ("reverse",-.175), ("over",.3675)]:
                test(f"{label}-{e}", slope, eps=e/1000)
            for label, tol in [("normal",.005), ("strict",.00025)]:
                test(f"{label}-{e}", eps=e/1000, tol=tol)
            test(f"free-{e}", mu=0, eps=e/1000)
        test("again")
    header = dict.fromkeys(k for r in rows for k in r)
    with (out/"matrix.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, list(header))
        writer.writeheader()
        writer.writerows(rows)
    if failures:
        raise RuntimeError("Solver failure in "+", ".join(failures))
    if not timing:
        def points(name):
            return np.fromfile(out/name/"frames.bin","<f4").reshape(-1,3)
        assert np.allclose(points("implicit"), points("half-5"), rtol=0, atol=1.e-7)
        for r in rows:
            if "speedMmS" in r and r["newtonTolMS"] == .00001:
                assert max(r["errorMmS"],r["windowDiffMmS"]) < .01, r
            if "accelMmS2" in r:
                assert r["accelMmS2"] > 0, r


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--timing", action="store_true")
    options = parser.parse_args()
    run(options.build.resolve(), options.output.resolve(), options.timing)
