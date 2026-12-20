"""Compare matched 8/12-substep sleeve inputs and common-duration states."""
from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import json

import numpy as np

from sleeve_catalog import describe, digest, require
from sleeve_drape import import_bytes, load, distances, Pattern, masks
from pose_decode import stats


def read(path, count):
    path = path.resolve()
    project = path.parents[5]
    common, info = describe(path)
    config = common["physical"]
    strength = config["colliders"][0]["strength"]
    require(info["name"] == "Flex120" and config["substeps"] == count, "Unexpected reference")
    normalized = deepcopy(common)
    params = normalized["physical"]
    params.pop("substeps")
    params["colliders"][0]["strength"] *= (30 * count)**2
    folder = project/"cache"/"pyrrha"/info["job"]
    spec = load(folder/"job.json")
    result = load(folder/"result.json")
    x = import_bytes(folder, result["positions"])
    arrays = dict(body=import_bytes(folder, spec["motion"]), cloth=import_bytes(folder, spec["samples"]))
    for k in ("targets", "strengths"):
        arrays[k] = import_bytes(folder, spec["driveStreams"][k])
    payload = dict(substeps=count, bodyRatio=strength, driveRatio=(config["driveFrequencyRadPerSec"]/(30*count))**2,
                   job=info["job"], output=info["outputHash"], source=info["inputHash"], approved=info["approved"],
                   windows=info["windows"], windowsSha256=digest(path.read_bytes()), end=info["frame"],
                   metrics=info["metrics"], geometry=info["geometry"], cost=info["cost"], summary=info["summary"],
                   lastOver1Mm=info["lastOver1Mm"], regions=info["regions"])
    return project, normalized, payload, x, arrays, load(path)["windows"]


def compare(first, second):
    base, a, coarse, x, keys, w = read(first, 8)
    dest, b, fine, y, dense, z = read(second, 12)
    require(base == dest and a == b and coarse["end"] == 360 <= fine["end"], "Different physical inputs")
    end = coarse["end"]
    shared = {}
    for name, values in keys.items():
        a_step, b_step = (1, 1) if name == "cloth" else (2, 3)
        old = values[::a_step]
        new = dense[name][::b_step][:len(old)]
        require(old.shape == new.shape and np.array_equal(old, new), "Changed target "+name)
        shared[name] = dict(count=len(old), sha256=digest(old.tobytes()))
    pattern = Pattern(True)
    areas = masks(pattern, pattern.refine(7)[0])

    def metrics(u, v):
        d = distances(u, v)
        return {key:stats(d[mask]) for key, mask in areas.items()}

    matched = []
    for t in range(end+1):
        d = distances(x[t], y[t])
        row = dict(frame=t, maximum=float(d.max()), vertex=int(d.argmax()))
        for name in ("global", "elbow", "hem"):
            row[name] = float(np.percentile(d[areas[name]], 95))
        matched.append(row)
    report = dict(version=1, common=a, first=coarse, second=fine, shared=shared, frames=matched,
                  matched={k:next(v for v in history if v["end"] == end) for k, history in
                           (("first", w), ("second", z))}, sameTime=metrics(x[end], y[end]),
                  longerHold=metrics(y[end], y[-1]), differentTime=metrics(x[end], y[-1]))
    out = dest/"data"/("sleeve-rate-"+uuid4().hex[:8])
    out.mkdir()
    blob = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode()
    with (out/"rate.json").open("xb") as stream:
        stream.write(blob)
    for key in ("global", "elbow", "hem"):
        print(key, max(matched, key=lambda row:row[key]))
    print(out.name, digest(blob))


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("first", type=Path)
    p.add_argument("second", type=Path)
    compare(**vars(p.parse_args()))
