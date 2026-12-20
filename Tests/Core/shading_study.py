"""Compare matching unscaled VP2 pixel captures, with and without silhouette change."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from scipy import ndimage


def frame(path, meta):
    assert sha256(path.read_bytes()).hexdigest() == meta["files"][path.name]
    pixels = np.asarray(Image.open(path))[:, :, :3]
    assert pixels.shape[:2] == (meta["height"], meta["width"])
    background = pixels[18, 18]
    fg = np.any(pixels != background, axis=2)
    parts, _ = ndimage.label(fg)
    counts = np.bincount(parts.ravel())
    mask = parts == (counts[1:].argmax()+1)
    assert .03 < mask.mean() < .8, (path.name, mask.mean(), background)
    # All modes are identically lit achromatic Lambert renders. Use displayed
    # RGB error, including the view transform. This is not an angular error.
    return (pixels, mask)


def error(image, reference, mask):
    change = abs(image[mask].astype(np.float32)-reference[mask])
    channels = change.mean(axis=1)
    return dict(mean=float(channels.mean()), rms=float(np.sqrt((change**2).mean())),
                p95=float(np.percentile(channels, 95)), p99=float(np.percentile(channels, 99)),
                peak=float(channels.max()), above20=int(np.count_nonzero(channels > 20)))


def compare(folder, meta, light):
    names = ("plain", "high", "mapped", "reference", "gamma")
    views = {name: frame(folder/(light+"-"+name+".png"), meta) for name in names}
    target = views["plain"][1]
    high = views["high"][1]
    static = np.logical_and.reduce([views[k][1] for k in ("plain", "mapped", "reference", "gamma")])
    geometry = high & static
    overlap = int(geometry.sum())
    reference = views["reference"][0]
    stable = ndimage.binary_erosion(static, iterations=2)
    same = {k: error(views[k][0], reference, stable) for k in ("plain", "mapped", "gamma")}
    screen = {k: error(views[k][0], views["high"][0], geometry) for k in ("plain", "mapped", "gamma", "reference")}
    difference = int((target ^ high).sum())
    ratio = 100 * difference / int((target | high).sum())
    print(light, "silhouette", difference, round(ratio, 4), "percent")
    for scope, table in (("matched", same), ("screen", screen)):
        for k, metrics in table.items():
            print(scope, k, *(round(metrics[f], 3) for f in ("mean", "rms", "p95", "p99")))
    return dict(matching=same, screen=screen, commonPixels=overlap,
                validPixels=int(stable.sum()), targetPixels=int(target.sum()),
                referenceMaskDifference=int((views["reference"][1] ^ target).sum()),
                textureMaskDifference=int((views["mapped"][1] ^ target).sum()),
                silhouettePixels=difference, silhouettePercent=ratio)


def verify_trio(images):
    for name in ("trio.png", "comparison.png"):
        pixels = np.asarray(Image.open(images/name))[:, :, :3]
        fg = np.any(pixels != pixels[2, 2], axis=2)
        parts, _ = ndimage.label(fg)
        counts = np.bincount(parts.ravel())
        boxes = [box for j, box in enumerate(ndimage.find_objects(parts), 1)
                 if counts[j] > fg.size*.05]
        assert len(boxes) == 3, (name, boxes)
        for j, (y, x) in enumerate(sorted(boxes, key=lambda item: item[1].start)):
            assert y.start > 0 and y.stop < fg.shape[0] and y.stop-y.start > .6*fg.shape[0]
            center = (x.start+x.stop)/2/fg.shape[1]
            assert abs(center-(j+.5)/3) < .06 and x.start > 0 and x.stop < fg.shape[1]
        print(name, "confirmed three separate garments")


if __name__ == "__main__":
    base = Path(sys.argv[1])/"shading"
    verify_trio(base.parents[2]/"images"/base.parent.name)
    report = json.loads((base/"measure.json").read_bytes())
    result = {direction: compare(base, report, direction) for direction in report["lights"]}
    for name, value in result.items():
        matched = value["matching"]
        assert value["textureMaskDifference"] == 0
        assert matched["mapped"]["mean"] < matched["plain"]["mean"] < matched["gamma"]["mean"]
        assert matched["mapped"]["p95"] <= 5
    with (base/"errors.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
