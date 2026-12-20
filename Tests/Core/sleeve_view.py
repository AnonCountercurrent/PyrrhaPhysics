"""Separate normal-map error on fixed geometry from screen-space mismatch."""
from hashlib import sha256
from pathlib import Path
import json
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

from shading_study import error


def evaluate(root):
    meta = json.loads((root/"measure.json").read_bytes())
    def read(name):
        file = root/name
        assert sha256(file.read_bytes()).hexdigest()==meta["files"][name]
        p = np.asarray(Image.open(file))[:,:,:3]
        assert p.shape[:2]==(meta["height"],meta["width"])
        return p
    empty = read("empty.png")
    assert (empty==empty[:1,:1]).all(), "Expected a solid clear color"
    results = {}
    for view in meta["cameras"]:
        for light in meta["lights"]:
            key = view+"-"+light
            modes = ["plain","reference","mapped","gamma","high"]
            rgb = {k:read(key+"-"+k+".png") for k in modes}
            fg = {k:(v!=empty).any(axis=2) for k,v in rgb.items()}
            assert all(.035<m.mean()<.96 for m in fg.values()),[m.mean() for m in fg.values()]
            assert np.array_equal(fg["plain"],fg["mapped"])
            target = fg["plain"]
            common = ndimage.binary_erosion(fg["reference"]&target,iterations=2,border_value=0)
            visible = fg["high"]&target
            mismatch = fg["high"]^target
            ratio = 100*mismatch.sum()/(fg["high"]|target).sum()
            same = {k:error(rgb[k],rgb["reference"],common) for k in ("plain","mapped","gamma")}
            screen = {k:error(rgb[k],rgb["high"],visible) for k in modes[:-1]}
            assert same["mapped"]["mean"]<same["gamma"]["mean"]
            results[key] = dict(silhouettePct=float(ratio),mismatch=int(mismatch.sum()),
                                targetPixels=int(target.sum()),matchingPixels=int(common.sum()),
                                visible=int(visible.sum()),screen=screen,same=same,
                                refDiscrepancies=int((target^fg["reference"]).sum()))
            print(key,"outline",round(ratio,3),"MAE",*[round(same[k]["mean"],3) for k in same],
                  "P95",round(same["mapped"]["p95"],2),"screen",*[round(screen[k]["mean"],3)
                    for k in ("plain","mapped")])
    with (root/"errors.json").open("x",encoding="utf-8") as f:
        json.dump(results,f,indent=2,allow_nan=False)


if __name__=="__main__":
    evaluate(Path(sys.argv[1])/"shading")
