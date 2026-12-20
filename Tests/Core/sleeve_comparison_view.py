"""Compare unscaled VP2 captures on common foreground and on silhouette separately."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image

from shading_study import error
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_selection import write
from sleeve_target import sha


def outline(a, b):
    return 100*int((a ^ b).sum())/int((a | b).sum())


def compare(images, bg):
    masks = {k: np.any(v != bg, axis=2) for k, v in images.items()}
    require(all(.01 < a.mean() < .98 for a in masks.values()), "Empty or cut-off screen")
    low = masks["plain"]
    require(all(np.array_equal(low, masks[n]) for n in ("mixed", "neutral", "direct")),
            "Unexpected silhouette change with texture alone")
    high, skin = masks["high"], masks["skin"]
    visible = low & high
    common = visible & skin
    target = images["high"]
    require(common.mean() > .01, "Insufficient common screen coverage")
    compared = {k: v for k, v in images.items() if k != "high"}
    low_images = {k: v for k, v in compared.items() if k != "skin"}
    light = target.mean(axis=2)
    cutoff = float(np.percentile(light[visible], 90))
    bright = visible & (light >= cutoff)
    output = dict(common=int(common.sum()), visible=int(visible.sum()), high=int(high.sum()),
                  skinOutline=outline(skin, high), projectedOutline=outline(low, high),
                  commonError={k: error(v, target, common) for k, v in compared.items()},
                  screen={k: error(v, target, visible) for k, v in low_images.items()},
                  brightCutoff=cutoff, brightCount=int(bright.sum()),
                  brightError={k: error(v, target, bright) for k, v in low_images.items()},
                  vsDirect={k: error(v, images["direct"], low) for k, v in low_images.items() if k != "direct"})
    return output


def run(root):
    data = root/"comparison"
    raw = (data/"measure.json").read_bytes()
    doc = json.loads(raw)
    def read(name):
        path = data/(name+".png")
        checked(path, doc["files"][name])
        with Image.open(path) as image:
            pixels = np.asarray(image.convert("RGB"))
        require(pixels.shape[:2] == (doc["height"], doc["width"]), "Resized view")
        return pixels
    empty = read("empty")
    bg = empty[0, 0]
    require(np.all(empty == bg) and np.array_equal(empty, read("last")), "Nonempty background")
    results = {}
    for view in ("front", "elbow", "inner"):
        for light in ("front", "grazing"):
            label = view+"-"+light
            modes = ("skin", "plain", "neutral", "mixed", "direct", "high")
            row = compare({k: read(label+"-"+k) for k in modes}, bg)
            results[label] = row
            print(label, round(row["skinOutline"], 3), round(row["projectedOutline"], 3),
                  *(round(row["screen"][k]["mean"], 3) for k in modes[1:-1]), flush=True)
    report = dict(version=1, captureSha256=sha(raw), pose=doc["pose"], receipt=doc["receipt"],
                  snapshot=doc["snapshot"], complete=doc["complete"], results=results)
    file = data/("metrics-"+uuid4().hex[:8]+".json")
    print(file.name, write(file, report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    run(**vars(parser.parse_args()))
