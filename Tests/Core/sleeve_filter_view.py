"""Group identical draws and measure file/sequence differences on a fixed pose."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image

from shading_study import error
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_selection import write


def compare(a, b, bg):
    fg = np.any(a != bg, axis=2)
    other = np.any(b != bg, axis=2)
    mask = fg & other
    require(.01 < mask.mean() < .99, "Bad overlap")
    delta = np.max(np.abs(a.astype(np.int16)-b), axis=2)
    delta[~mask] = 0
    y, x = np.unravel_index(delta.argmax(), delta.shape)
    return dict(**error(a, b, mask), maskDiff=int((fg ^ other).sum()), changed=int((delta > 0).sum()),
                above4=int((delta > 4).sum()), channelMax=int(delta.max()),
                xy=[int(x), int(y)] if delta.max() else None)


def measure(images, bg):
    groups = {}
    for name, im in images.items():
        match = next((n for n in groups if np.array_equal(im, images[n])), name)
        groups.setdefault(match, []).append(name)
    table = {}
    for n in groups:
        table[n] = {ref:compare(images[n], images[ref], bg) for ref in ("seek", "single")}
    return dict(groups=groups, differences=table)


def run(path, digest):
    path = path.resolve()
    project = path.parents[2]
    doc = json.loads(checked(path, digest))
    proof = json.loads(checked(project/"data"/doc["stem"]/"applied.json", doc["receipt"]))
    checked(project/proof["scene"], doc["scene"])
    require(proof["sceneSha256"] == doc["scene"] and proof["material"]["id"] == doc["motion"]
            and proof["material"]["batchSha256"] == doc["stamp"], "Changed proof")
    root = project/"data"/"pyrrha"/"clipMaps"/doc["motion"]
    source = json.loads(checked(root/"motion.json", doc["stamp"]))
    folder = project/"images"/path.parent.name
    used = set()

    def read(name):
        used.add(name)
        stamp = doc["files"][name]
        passes = doc["settling"][name]
        require(2 <= len(passes) <= 6 and passes[-2:] == [stamp, stamp], "Unstable image")
        for k, sha in enumerate(passes):
            checked(folder/"passes"/(name+"-%d.png" % k), sha)
        raw = checked(folder/(name+".png"), stamp)
        with Image.open(BytesIO(raw)) as im:
            require(im.size == (doc["width"], doc["height"]), "Wrong size")
            return np.asarray(im.convert("RGB"))

    blank = read("empty")
    bg = blank[0, 0]
    require(np.all(blank == bg), "Invalid background")
    frames = {}
    for t in (55, 54, 98):
        prefix = "t%d-" % t
        tests = {k[len(prefix):]:v for k, v in doc["tests"].items() if k.startswith(prefix)}
        base = tests["first"]["geometry"]
        require(len(tests) >= 20, "Missing controls")
        geometry = {}
        for key, result in tests.items():
            require(result["time"] == t, "Pose changed")
            changes = [k for k in base if result["geometry"][k] != base[k]]
            if changes:
                geometry[key] = changes
            params = result["params"]
            if key == "plain":
                require(not params, "Expected untextured control")
                continue
            frame = t-1 if key in ("neighbor", "fixedPrior") else t
            item = source["frames"][frame-24]
            require(item["frame"] == frame and item["normal"]["path"] == params["resolved"],
                    "Unexpected image")
            checked(root/params["resolved"], item["normal"]["sha256"])
        views = {}
        for camera in doc["specs"]:
            draws = {name:read(prefix+name+"-"+camera) for name in tests}
            result = measure(draws, bg)
            views[camera] = result
            print(t, camera, list(result["groups"]), "geometry", len(geometry), flush=True)
        frames[t] = dict(geometry=geometry, views=views)
    require(used == set(doc["files"]) == set(doc["settling"]), "Unknown images")
    extra = {k:len(v) for k, v in doc["settling"].items() if len(v) > 2}
    report = dict(version=1, source=path.parent.name, sha256=digest, frames=frames, images=len(used),
                  extra=extra, passes=sum(len(x) for x in doc["settling"].values()))
    out = path.parents[1]/("sleeve-display-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name, write(out/"display.json", report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    run(**vars(parser.parse_args()))
