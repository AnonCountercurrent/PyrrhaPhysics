"""Compare Maya plug-in captures with separately evaluated corner data and textures."""
import argparse
import json
from pathlib import Path

import numpy as np
from pose_decode import Material, Pose, recover, angle, stats
from pose_rgb import rgb


def attributes(actual, reference, doc, index):
    sizes = []
    for part in ("source", "receiver"):
        sizes.extend([(doc[part]["vertices"]*3, "<f8"), (doc[part]["triangles"]*9, "<f4")])
    sizes.extend([sizes[-1]]*2)
    start = index*doc["sampleBytes"]
    off, delta = 4, {}
    for key, (size, dtype) in zip(("high", "highN", "low", "lowN", "T", "B"), sizes):
        a, b = [np.memmap(p / "poses.bin", dtype, "r", offset=start+off, shape=(size,))
                for p in (actual, reference)]
        delta[key] = float(np.abs(a-b).max())
        off += a.nbytes
    assert off == doc["sampleBytes"]
    assert delta["high"] == delta["low"] == 0
    assert max(delta.values()) < 1e-5, delta
    return delta


def compare(m, kind, actual, reference):
    doc, previous = [json.loads((p / "snapshot.json").read_bytes()) for p in (actual, reference)]
    for key in ("source", "receiver", "texture", "frames", "layoutSha256", "sampleBytes"):
        assert doc[key] == previous[key], key
    assert doc["texture"]["bits"] == 16 and not doc["texture"]["invertGreen"]
    results = []
    for index, t in enumerate(doc["frames"]):
        assert doc["samples"][index]["contact"] == previous["samples"][index]["contact"]
        diff = attributes(actual, reference, doc, index)
        a, b = [p / "textures" / ("frame-{}".format(t)) for p in (actual, reference)]
        for file in ("deviation.f32", "risk.png"):
            assert (a / file).read_bytes() == (b / file).read_bytes(), (kind, t, file)
        image = rgb(a)
        changes = np.abs(image.astype(np.int32) - rgb(b))
        maximum = int(changes.max())
        count = int(np.count_nonzero(changes.any(axis=2)))
        pose = Pose(m, t, kind)
        errors = []
        for y, x, hi, lo, weights, receiver in m.blocks():
            world, basis, _ = pose.at(hi, lo, weights, receiver)
            decoded = image[y, x].astype(float)*(2/65535)-1
            errors.append(angle(world, recover(decoded, basis)))
        degrees = stats(np.concatenate(errors))
        print(kind, t, max(diff.values()), maximum, count, round(degrees["max"], 7), flush=True)
        assert degrees["max"] < .01, degrees
        results.append(dict(frame=t, delta=diff, codeDelta=maximum, changed=count, degrees=degrees))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("take")
    parser.add_argument("audit")
    parser.add_argument("raster")
    parser.add_argument("low")
    parser.add_argument("skin")
    args = parser.parse_args()
    folder = args.project / "data" / args.take
    session = json.loads((folder / "take.json").read_bytes())
    root = args.project / "data" / "pyrrha" / "bakes"
    material = Material(args.project, args.audit, args.raster, 1024)
    result = {}
    for name in ("low", "skin"):
        current = root / session["cases"][name]["snapshot"]
        result[name] = compare(material, name, current, root / getattr(args, name))
    with (folder / "compared.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
