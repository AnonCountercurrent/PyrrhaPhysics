"""Run inclined single-face swatches with the local anchor overlay."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import time

import numpy as np

from force_audit import resistance_from_log
from incline import build_input
from study_trace import stream


def request(directory, geometry, steps, delta, detail=False, bridge=False, moving=False, watch=False):
    if not math.isfinite(delta) or delta <= 0:
        raise ValueError("Yield displacement must be positive in metres")
    with (directory/"anchor.in").open("x", encoding="ascii") as dest:
        print("ANCHOR_WATCH1" if watch else "ANCHOR2", delta, int(detail), int(bridge), int(moving), steps, len(geometry), file=dest)
        for points, mu, reach in geometry:
            print(len(points), mu, reach, file=dest)
            np.savetxt(dest, points, fmt="%.17g")


def request_job(directory, job, delta, detail=False, bridge=False, moving=False, watch=False):
    manifest = json.loads((job/"job.json").read_bytes())
    p = manifest["physics"]
    if (p.get("secondMaterial") or p.get("initialState") != "rest"
            or p["restFrame"] != manifest["startFrame"] or not p.get("colliders")):
        raise ValueError("Use uniform material, colliders and an initial rest sample")
    x = stream(job, manifest["samples"])[0]
    motion = stream(job, manifest["motion"])[0]
    parts = [(x, 0., .0015)]
    offset = 0
    for b in p["colliders"]:
        m = b["vertexCount"]
        parts.append((motion[offset:offset+m], b["friction"], .0005+.5*p["material"]["thickness"]+b["radius"]))
        offset += m
    request(directory, parts, (manifest["endFrame"]-manifest["startFrame"])*p["substeps"],
            delta, detail, bridge, moving, watch)


def swatch(directory, slope, n):
    build_input(directory, slope, n)
    plane = np.array([[-.14, 0., -.1], [0., 0., .14], [.14, 0., -.1]])
    plane[:, 0] /= math.hypot(1., slope)
    plane[:, 1] = plane[:, 0]*slope
    plane.astype("<f4").tofile(directory/"body0.xyz")
    np.array([0, 1, 2], dtype="<u4").tofile(directory/"body0.tri")
    return [np.fromfile(directory/(k+".xyz"), "<f4").reshape(-1, 3) for k in ("cloth", "body0")]


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def single(build, modules, folder, slope=.175, mu=.35, n=7, sub=8, frames=120,
           delta=.00005, detail=False, tol=.00001, eps=.005, kappa=None):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True)
    inputs = folder/"source"
    cloth, plate = swatch(inputs, slope, n)
    if delta:
        request(folder, [(cloth, 0., .0015), (plate, mu, .0015)], sub*frames, delta, detail)
    paths = (build/"runtime.txt").read_text(encoding="utf-8-sig").splitlines()
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules)]+paths+[env["PATH"]])
    dest = folder/"output"
    cmd = [build/"Release/PyrrhaSagFreeProbe.exe", modules, dest, inputs,
           "ordinary", frames*sub, sub, mu, tol, eps]
    if kappa is not None:
        cmd.append(kappa)
    start = time.perf_counter()
    with (folder/"log.txt").open("xb") as f:
        rc = subprocess.run(list(map(str, cmd)), cwd=folder, env=env, stdout=f, stderr=subprocess.STDOUT,
                            timeout=600, creationflags=subprocess.CREATE_NO_WINDOW).returncode
    wall = time.perf_counter()-start
    result = dict(tag=folder.name, slope=slope, mu=mu, n=n, sub=sub, frames=frames,
                  yieldMm=delta*1000, tol=tol, eps=eps, code=rc, wallS=wall)
    if rc:
        result["error"] = (folder/"log.txt").read_text(errors="replace")[-480:]
    else:
        requested = 1.e8 if kappa is None else kappa
        result.update(requested=requested, kappa=resistance_from_log(folder/"log.txt", requested))
        it = rows(dest/"steps.csv")
        assert len(it) == frames*sub
        pose = np.fromfile(dest/"frames.bin", "<f4").reshape(frames, n*n, 3).astype(float)
        assert np.all(np.isfinite(pose))
        downhill = np.array([-1., -slope, 0.])/math.hypot(1., slope)
        normal = np.array([-slope, 1., 0.])/math.hypot(1., slope)
        disp = (pose-cloth)@downhill*1000
        central = disp.mean(axis=1)
        t = np.arange(1, len(central)+1)/30.
        margin = pose@normal*1000.-1.
        assert margin.min() > 0.
        # Triangle is [-140,140] at z=-100 and zero width at z=140 (mm).
        assert np.all((pose[:, :, 2] >= -.1)
                      & (abs(pose@downhill) < .14*(.14-pose[:, :, 2])/.24))
        result.update(iterations=sum(int(r["newton"]) for r in it), peak=max(int(r["newton"]) for r in it),
                      advanceS=sum(float(r["seconds"]) for r in it),
                      minGapMm=margin.min(), initialMm=central[0], maxAbsMm=abs(central).max(),
                      endMm=central[-1], accelMmS2=2*np.polyfit(t, central, 2)[0] if frames > 2 else None)
        if frames >= 120:
            result.update(v3=(central[119]-central[29])/3., vLast=central[-1]-central[-31],
                          peakPointV3=np.max(abs(disp[119]-disp[29]))/3.,
                          worstAfterF30=np.max(abs(central[29:]-central[29])))
        if delta:
            accepted = rows(folder/"accepted-anchors.csv")
            assert [int(r["step"]) for r in accepted] == list(range(1, frames*sub+1))
            def nums(key):
                return np.array([float(r[key]) for r in accepted])
            assert np.all(nums("maxElasticM") <= delta*(1+1.e-10))
            result.update(selectedPairs=int(nums("selected").sum()), peakSelected=int(nums("selected").max()),
                          otherPairs=int((nums("ee")+nums("pe")+nums("pp")).sum()),
                          peakSlide=int(nums("sliding").max()), lost=int(nums("lost").sum()),
                          maxTrialMm=nums("maxTrialM").max()*1000,
                          maxElasticMm=nums("maxElasticM").max()*1000, lossJ=nums("dissipationJ").sum(),
                          migrated=int(nums("moved").sum()), duplicate=int(nums("ambiguous").sum()))
    (folder/"summary.json").write_text(json.dumps(result, allow_nan=False, indent=2))
    print(folder.name, rc, result.get("v3"), result.get("endMm"), result.get("error","")[:160], flush=True)
    return result


def matrix(build, modules, root, kappa=None):
    cases = []
    for n in (7, 11):
        for sub in (4, 8, 16):
            for name, slope in (("half", .175), ("near", .3325), ("over", .3675), ("reverse", -.175)):
                for enabled in (False, True):
                    tag = "{}-{}-{}-{}".format(name, n, sub, "anchor" if enabled else "smooth")
                    cases.append(single(build, modules, root/tag, n=n, sub=sub, slope=slope,
                                        delta=.00005 if enabled else 0., frames=15 if name=="over" else 120,
                                        detail=enabled and n == 7 and sub == 8, kappa=kappa))
    for name, args in (("long", dict(frames=600)), ("level", dict(slope=0.)),
                       ("frictionless", dict(mu=0., frames=7))):
        cases.append(single(build, modules, root/name, kappa=kappa, **args))
    with (root/"matrix.csv").open("x", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in cases for k in row)))
        writer.writeheader()
        writer.writerows(cases)
    if any(row["code"] for row in cases):
        raise RuntimeError("A study run failed. Inspect matrix.csv.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("build", "modules", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--kappa", type=float, help="Requested contact resistance for all cases")
    args = parser.parse_args()
    matrix(args.build.resolve(), args.modules.resolve(), args.output.resolve(), args.kappa)
