"""Check saved VP2 captures against single images, wrong-frame controls and actual high geometry."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image

from shading_study import error
from sleeve_catalog import require
from sleeve_comparison_view import outline
from sleeve_kinematics import checked
from sleeve_selection import write


SHOTS = [24, 35, 45, 54, 54.5, 55, 55.5, 58, 143]


def label(t):
    return ("%g" % t).replace(".", "p")


def validate(doc, project):
    proof = json.loads(checked(project/"data"/doc["stem"]/"applied.json", doc["receipt"]))
    require(proof["sceneSha256"] == doc["sceneSha256"] and
            proof["material"]["id"] == doc["motion"] and proof["material"]["batchSha256"] == doc["stamp"],
            "Different scene or texture source")
    checked(project/proof["scene"], doc["sceneSha256"])
    shots = project/"data"/"pyrrha"/"clipMaps"/doc["motion"]
    maps = json.loads(checked(shots/"motion.json", doc["stamp"]))
    audit = doc["audit"]
    require(doc["version"] == 1 and audit["completed"] == 953 and audit["midpoints"]["samples"] == 952
            and doc["source"] == maps["review"]["source"] and audit["job"] == doc["source"]["jobId"]
            and audit["id"] == doc["clip"] == maps["review"]["clipId"], "Missing audit")
    long_run = doc["suite"] in ("MotionFrames", "MotionNode", "MotionNumber")
    if doc["suite"] in ("MotionNode", "MotionNumber"):
        require({v["group"] for k, v in doc["samples"].items() if not k.endswith("-sequence")} ==
                {"ManualSG"}, "Manual controls changed group")
    require(long_run or doc["suite"] == "MotionShade", "Unknown measurement")
    times = list(range(24, 144)) if long_run else SHOTS
    poses = [["elbow", "grazing"]] if long_run else [
        [c, d] for c in ("front", "elbow", "inner") for d in ("front", "grazing")]
    modes = ["sequence", "single", "neighbor"]+([] if long_run else ["plain", "high"])
    require(doc["poses"] == poses and doc["times"] == times and doc["modes"] == modes
            and len(doc["samples"]) == len(times)*len(modes), "Incomplete measurement")
    for t in times:
        for mode in modes:
            k = int(t)
            obs = doc["samples"][label(t)+"-"+mode]
            if mode == "neighbor":
                k += -1 if k != 24 else 1
            image = maps["frames"][k-24]["normal"]["path"] if mode in modes[:3] else None
            require(obs["image"] == image and obs["errorMm"] < .001 and obs["time"] == t,
                    "Invalid control "+str(t)+mode)


class Images:
    def __init__(self, path, digest):
        self.doc = json.loads(checked(path, digest))
        project = path.parents[2]
        validate(self.doc, project)
        self.folder = project/"images"/path.parent.name
        self.used = set()
        blank = self.read("empty")
        self.bg = blank[0, 0]
        require(np.all(blank == self.bg) and np.array_equal(blank, self.read("last")),
                "Nonuniform or changed background")

    def settling(self):
        groups = self.doc.get("settling")
        if groups is None:
            return None
        require(set(groups) == set(self.doc["files"])-{"empty", "cold", "still", "shown", "last"},
                "Missing redraws")
        changes = {}
        for name, passes in groups.items():
            require(2 <= len(passes) <= 6 and passes[-1] == passes[-2] == self.doc["files"][name],
                    "Unstable draw "+name)
            for i, stamp in enumerate(passes):
                shot = self.folder/"passes"/(name+"-%d.png" % i)
                raw = checked(shot, stamp)
                if stamp == passes[-1]:
                    continue
                with Image.open(BytesIO(raw)) as im:
                    before = np.asarray(im.convert("RGB"))
                after = self.read(name)
                mask = self.mask(after)
                require(before.shape == after.shape, "Bad intermediate image")
                changes[shot.name] = dict(error=error(before, after, mask),
                                          different=int(np.sum(np.any(before != after, axis=-1))))
        return dict(n=len(groups), images=sum(len(x) for x in groups.values()), changes=changes)

    def read(self, key):
        raw = checked(self.folder/(key+".png"), self.doc["files"][key])
        self.used.add(key)
        with Image.open(BytesIO(raw)) as im:
            require(im.size == (self.doc["width"], self.doc["height"]), "Resized image")
            return np.asarray(im.convert("RGB"))

    def mask(self, im):
        mask = np.any(im != self.bg, axis=2)
        require(.005 < mask.mean() < .99, "Empty or filled image")
        return mask

    def compare(self, t, camera, light):
        prefix = "-".join((label(t), camera, light))+"-"
        images = {m: self.read(prefix+m) for m in self.doc["modes"]}
        if t in SHOTS and (camera, light) == ("elbow", "grazing"):
            images["seek"] = self.read("seek-"+label(t))
            if t == 55:
                images.update({m: self.read(m) for m in ("cold", "still", "shown")})
        masks = {m: self.mask(x) for m, x in images.items()}
        seq = images["sequence"]
        low = masks["sequence"]
        entry = dict(time=t, camera=camera, light=light, low=int(low.sum()), vsSequence={})
        for name, image in images.items():
            if name in ("high", "sequence"):
                continue
            mask = low & masks[name]
            result = error(image, seq, mask)
            delta = np.max(np.abs(image[mask].astype(np.int16)-seq[mask]), axis=1)
            result.update(maskDiff=int(np.sum(low ^ masks[name])), changed=int(np.count_nonzero(delta)),
                          above4=int((delta > 4).sum()), channelMax=int(delta.max()))
            entry["vsSequence"][name] = result
        if "high" in images:
            high = images["high"]
            overlap = low & masks["high"]
            require(overlap.mean() > .005, "Insufficient overlap")
            entry.update(outline=outline(low, masks["high"]), common=int(overlap.sum()),
                         high=int(masks["high"].sum()),
                         vsHigh={m: error(images[m], high, overlap) for m in self.doc["modes"][:-1]})
        return entry


def stats(rows):
    def location(row):
        return dict(time=row["time"], camera=row["camera"], light=row["light"])

    def peak(items, key):
        r = max(items, key=key)
        return dict(**location(r), value=key(r))

    result = {}
    for mode in sorted(set().union(*(r["vsSequence"] for r in rows))):
        items = [r for r in rows if mode in r["vsSequence"]]
        groups = [r["vsSequence"][mode] for r in items]
        result[mode] = dict(n=len(items), exact=sum(g["maskDiff"] == g["changed"] == 0 for g in groups),
                            maskDiff=sum(g["maskDiff"] for g in groups),
                            changed=sum(g["changed"] for g in groups),
                            above4=sum(g["above4"] for g in groups),
                            mean=sum(g["mean"] for g in groups)/len(groups),
                            peak=peak(items, lambda r:r["vsSequence"][mode]["mean"]),
                            channelMax=max(g["channelMax"] for g in groups))
    first = [r for r in rows if r["vsSequence"]["single"]["changed"]
             or r["vsSequence"]["single"]["maskDiff"]]
    result["firstDifference"] = location(first[0]) if first else None
    result["closerThanNeighbor"] = sum(r["vsSequence"]["single"]["mean"] <
                                       r["vsSequence"]["neighbor"]["mean"] for r in rows)
    if "vsHigh" in rows[0]:
        def gain(row):
            return row["vsHigh"]["plain"]["mean"]-row["vsHigh"]["sequence"]["mean"]
        result["vsHigh"] = dict(
            means={k:sum(r["vsHigh"][k]["mean"] for r in rows)/len(rows) for k in rows[0]["vsHigh"]},
            worstMean=peak(rows, lambda r:r["vsHigh"]["sequence"]["mean"]),
            worstP95=peak(rows, lambda r:r["vsHigh"]["sequence"]["p95"]),
            maxOutline=peak(rows, lambda r:r["outline"]),
            largestLoss=peak(rows, lambda r:-gain(r)), largestGain=peak(rows, gain),
            improved=sum(gain(r)>0 for r in rows))
    return result


def run(path, digest):
    path = path.resolve()
    images = Images(path, digest)
    rows = [images.compare(t, *pose) for t in images.doc["times"] for pose in images.doc["poses"]]
    # The continuous series contains only integer frames. Its separate
    # fractional seeks have no same-time rows in that series.
    seek_only = {}
    for t in SHOTS:
        if t not in images.doc["times"]:
            name = "seek-"+label(t)
            seek_only[name] = dict(time=t, sha256=images.doc["files"][name],
                                   pixels=int(images.mask(images.read(name)).sum()))
    require(images.used == set(images.doc["files"]), "Unaccounted image")
    result = stats(rows)
    result["redraws"] = images.settling()
    doc = dict(version=1, source=path.parent.name, sha256=digest, count=len(images.used),
               suite=images.doc["suite"], results=result, rows=rows, additionalSeeks=seek_only)
    folder = path.parents[1]/("sleeve-screen-"+uuid4().hex[:8])
    folder.mkdir()
    stamp = write(folder/"screen.json", doc)
    print(json.dumps(result))
    print(folder.name, stamp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    run(**vars(parser.parse_args()))
