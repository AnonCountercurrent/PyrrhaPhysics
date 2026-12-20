"""Read calibrated VP2 capture bytes without changing the render or its color space."""
import json
from pathlib import Path
from hashlib import sha256
import sys

import numpy as np
from PIL import Image


def measure(folder):
    meta = json.loads((folder/"measure.json").read_bytes())
    w, h = meta["width"], meta["height"]
    step = 1/meta["unitsPerPixel"]
    half = max(2, int(.15*step))
    samples = {}
    for light in meta["lights"]:
        path = folder/(light+".png")
        assert sha256(path.read_bytes()).hexdigest() == meta["files"][light]
        pixels = np.asarray(Image.open(path))
        assert pixels.shape[:2] == (h, w)
        color = pixels[:, :, :3]
        rows = {}
        for name, row in meta["rows"].items():
            read = []
            for tile in row:
                x, y = tile["center"]
                cx, cy = round(w*.5+x*step), round(h*.5-y*step)
                block = color[cy-half:cy+half, cx-half:cx+half]
                assert block.shape == (half*2, half*2, 3)
                read.append(np.median(block, axis=(0, 1)).tolist())
            rows[name] = read
        samples[light] = rows
    return samples


def compare(samples):
    names = list(samples)
    first = samples[names[0]]
    matrix = {key: np.array([samples[light][key] for light in names]) for key in first}
    target = matrix["reference"]
    assert np.ptp(target) > 40, "Reference samples are dark or missing"
    result = {}
    for key, data in matrix.items():
        if key == "reference":
            continue
        expected = target.copy()
        if key == "bottom":
            expected = expected[:, ::-1]
        if key in ("mirrorU", "mirrorV", "green"):
            directions = ("east", "west") if key == "mirrorU" else ("south", "north")
            i, j = map(names.index, directions)
            expected[[i, j]] = expected[[j, i]]
            if key == "mirrorU" and "grazingE" in names:
                i, j = map(names.index, ("grazingE", "grazingW"))
                expected[[i, j]] = expected[[j, i]]
        error = abs(data-expected)
        positive = slice(2, None) if key == "bottom" else slice(0, -2)
        nonpositive = slice(0, 2) if key == "bottom" else slice(-2, None)
        result[key] = dict(frontMax=float(error[:, positive].max()),
                           frontMean=float(error[:, positive].mean()),
                           nonpositiveMax=float(error[:, nonpositive].max()),
                           perPatch=error.max(axis=(0, 2)).tolist())
    return result


if __name__ == "__main__":
    root = Path(sys.argv[1])/"calibration"
    samples = measure(root)
    report = compare(samples)
    for key, values in report.items():
        print(key, values)
        if key not in ("sRGB", "raw8"):
            assert max(values["perPatch"]) <= 1, (key, values)
    assert max(report["raw8"]["perPatch"]) <= 5
    assert report["sRGB"]["frontMax"] >= 20
    if "grazingE" in samples:
        assert samples["grazingE"]["reference"][6][1] > 30
    with (root/"colors.json").open("x", encoding="utf-8") as f:
        json.dump(dict(samples=samples, results=report), f, indent=2)
