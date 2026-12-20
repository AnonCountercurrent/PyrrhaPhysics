"""Separate VP2 texture sequencing from geometry, shading and pixel motion."""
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


class Capture:
    def __init__(self, directory):
        self.directory = directory
        data = (directory/"measure.json").read_bytes()
        self.doc = json.loads(data)
        self.digest = sha(data)
        empty = self.read("empty")
        self.blank = empty[0, 0].copy()
        require(np.all(empty == self.blank), "Background is not empty")
        self.count = self.doc["cycle"]

    def read(self, name):
        path = self.directory/(name+".png")
        checked(path, self.doc["files"][name])
        with Image.open(path) as image:
            p = np.asarray(image.convert("RGB"))
        require(p.shape[:2] == (self.doc["height"], self.doc["width"]), "Window changed")
        return p

    def mask(self, p):
        mask = np.any(p != self.blank, axis=2)
        require(.02 < mask.mean() < .98, "Bad object coverage")
        return mask

    def entry(self, mode, t):
        return self.read("%s-%02d" % (mode, t))

    def equals(self, first, second, mask):
        require(np.array_equal(self.mask(second), mask), "Silhouette changed without geometry")
        return error(first, second, mask)

    def cycle(self):
        rows = []
        previous = {}
        for t in range(1, self.count+1):
            p = self.entry("animated", t)
            fg = self.mask(p)
            row = dict(frame=t, covered=int(fg.sum()), change={})
            for k in ("static", "seek", "reverse"):
                if "%s-%02d" % (k, t) in self.doc["files"]:
                    row[k] = self.equals(p, self.entry(k, t), fg)
            if t < self.doc["apex"]:
                row["return"] = self.equals(p, self.entry("animated", self.count+1-t), fg)
            for k in ("animated", "neutral", "plain"):
                q = p if k == "animated" else self.entry(k, t)
                if k != "animated":
                    row[k] = self.equals(p, q, fg)
                if k in previous:
                    # Screen-space change includes motion. Never label it a pure flicker metric.
                    before, mask = previous[k]
                    shared = fg & mask
                    row["change"][k] = error(q, before, shared)
                    row["change"][k]["brightness"] = float(q[shared].mean()-before[shared].mean())
                previous[k] = q, fg
            rows.append(row)
        maxima = {k: max(row[k]["mean"] for row in rows if k in row)
                  for k in ("static", "seek", "reverse", "return", "neutral", "plain")}
        changes = {}
        for k in previous:
            peak = max(rows[1:], key=lambda r: r["change"][k]["mean"])
            changes[k] = dict(frame=peak["frame"], **peak["change"][k])
        print("cycle", maxima, "peak step", changes["animated"]["mean"], flush=True)
        return dict(rows=rows, maxima=maxima, peakStep=changes,
                    synchronized=all(maxima[k] < .1 for k in ("static", "seek", "reverse", "return")))

    def endpoints(self):
        results = {}
        for name, info in self.doc["endpoints"].items():
            for cam in info["cameras"]:
                for light in info["lights"]:
                    key = "-".join((name, cam, light))
                    p = {k: self.read(key+"-"+k) for k in ("mixed", "plain", "neutral", "baked", "high")}
                    fg, high = self.mask(p["mixed"]), self.mask(p["high"])
                    same = {k: self.equals(p["baked"], p[k], fg) for k in ("mixed", "plain", "neutral")}
                    overlap = fg & high
                    visible = {k: error(p[k], p["high"], overlap) for k in ("mixed", "baked", "plain", "neutral")}
                    outline = float(100*np.count_nonzero(fg ^ high)/np.count_nonzero(fg | high))
                    results[key] = dict(same=same, screen=visible, silhouettePct=outline,
                                        covered=int(fg.sum()), shared=int(overlap.sum()))
                    print(key, "direct", round(same["mixed"]["mean"], 4),
                          "high", round(visible["mixed"]["mean"], 3),
                          "plain", round(visible["plain"]["mean"], 3), "outline", round(outline, 3), flush=True)
        return results


def analyze(root):
    capture = Capture(root/"preview")
    summary = dict(version=1, captureSha256=capture.digest, receipt=capture.doc["receipt"],
                   cycle=capture.cycle(), endpoints=capture.endpoints())
    file = root/"preview"/("metrics-"+uuid4().hex[:8]+".json")
    print(file.name, write(file, summary))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("root", type=Path)
    analyze(**vars(args.parse_args()))
