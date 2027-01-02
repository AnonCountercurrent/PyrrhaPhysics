"""Change just one Grab binding in a new copy of a study input.

Fit the rigid transform of every target sample to its bind pose, verify
the fit, then transport the displacement at bind time with that rotation.
Refuse singular, non-rigid or already active binding windows.
"""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np

from study_trace import capture, read_json, require, stream


def transport(targets, step, updated, tolerance=2.e-7):
    q = np.asarray(targets, dtype=float)
    require(0 <= step < len(q) and q.ndim == 3 and q.shape[2] == 3 and updated.shape == q[step].shape,
            "Bad target block")
    require(np.isfinite(q).all() and np.isfinite(updated).all(), "Non-finite point")
    rel = q-q.mean(axis=1, keepdims=True)
    u, s, vh = np.linalg.svd(rel[step].T@rel)
    rotation = u@vh
    require(np.all(s[:,2] > 1.e-7*s[:,0]) and np.all(np.linalg.det(rotation) > .999999),
            "Ambiguous or reflected grip")
    fit = np.linalg.norm(rel[step]@rotation-rel, axis=2)
    require(fit.max() < tolerance, "Grip motion was not rigid enough")
    result = (q+(updated-q[step])@rotation).astype("<f4")
    # At the bind sample the transform is known exactly. An SVD roundoff
    # in an otherwise zero coordinate must not perturb that stored sample.
    result[step] = updated
    require(np.isfinite(result).all(), "Cannot represent bind targets")
    return result, float(fit.max())


def rebind(exe, job, trace, root):
    old = capture(job, trace)
    require(old.stride == 1, "Use all accepted substeps")
    active = [(c,i,w,g,t) for c,i,w,g,t in old.drives() if c["kind"] == "grab" and g.max() > 0]
    require(len(active) == 1, "Use one moving Grab per input")
    channel, ids, weights, strength, target = active[0]
    at = (channel["bindFrame"]-old.job["startFrame"])*old.job["physics"]["substeps"]
    step = int(at)
    require(0 <= step < len(strength)-1 and at == step and not strength[:step+1].any()
            and np.all(weights > 0), "Expected an unloaded positive brush at bind time")
    points = old.cloth[step,ids]
    updated, err = transport(target, step, points)
    streams = old.job["driveStreams"]
    arr = stream(job, streams["targets"])
    first = 0
    for c in old.job["physics"]["drives"]:
        if c["id"] == channel["id"]:
            break
        first += c["pointCount"]
    block = arr[:,first:first+len(ids)]
    require(np.array_equal(block,target), "Unexpected Grab layout")
    block[:] = updated
    root.mkdir(parents=True)
    blob = root/"targets.bin"
    arr.tofile(blob)
    dest = root/"rebound"
    subprocess.run([exe,"targets",job/"job.json",blob,dest], check=True, cwd=root)
    new = read_json(dest/"job.json")
    require(new["physics"] == old.job["physics"] and new["topologyHash"] == old.job["topologyHash"],
            "Retargeting changed the rest of the configuration")
    name = streams["targets"]["path"]
    for f in (job/"input").glob("*.bin"):
        rel = f.relative_to(job)
        actual = (dest/rel).read_bytes()
        wanted = blob if rel.as_posix()==name else f
        require(actual == wanted.read_bytes(), "Unexpected change in "+str(rel))
    record = dict(inputHash=old.job["inputHash"], outputInputHash=new["inputHash"], channel=channel["id"],
                  step=step, painted=len(ids), maxFitMm=err*1.e3,
                  maxChangeMm=float(np.linalg.norm(updated.astype(float)-target,axis=2).max()*1.e3))
    with (root/"rebind.json").open("x", encoding="utf-8") as f:
        json.dump(record, f, allow_nan=False, indent=2)
    return record


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("exe","job","trace","output"):
        cli.add_argument(key, type=Path)
    a = cli.parse_args()
    print(rebind(a.exe.resolve(), a.job.resolve(), a.trace.resolve(), a.output.resolve()))
