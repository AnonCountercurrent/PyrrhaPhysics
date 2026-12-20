"""Compare repeated paths, a reversed trajectory and the late tail on one material mesh."""
import argparse
from pathlib import Path
from uuid import uuid4

import numpy as np

from pose_decode import angle, stats
from sleeve_bank import masks
from sleeve_catalog import describe, require
from sleeve_drape import Pattern, import_bytes, load, read_rows, distances
from sleeve_fit import observations, normals
from sleeve_normals import Snapshot
from sleeve_rotation import unit
from sleeve_score import distribution
from sleeve_selection import write
from sleeve_target import relative, sha


FRAMES = [72, 120, 240, 360, 420, 480, 540, 600]


class PathStudy:
    def __init__(self, history, sample):
        history, sample = history.resolve(), sample.resolve()
        self.settings, ref = describe(history)
        self.ref, self.name, self.last = ref, ref["name"], ref["frame"]
        self.project = history.parents[5]
        self.known = load(history)
        require(history.parents[2] == sample.parent and sample.parent.name == self.name,
                "Wrong measured pose")
        pattern = Pattern(True)
        self.snapshot = snap = Snapshot(sample, pattern)
        frames = [k for k in FRAMES if k <= self.last]
        require(snap.meta["frames"] == sorted(set(frames+[self.last])) and
                snap.meta["source"]["outputHash"] == ref["outputHash"] and
                snap.meta["source"]["jobId"] == ref["job"], "Wrong frame set")
        job = self.project/"cache"/"pyrrha"/ref["job"]
        spec = load(job/"job.json")
        result = load(job/"result.json")
        self.positions = import_bytes(job, result["positions"])
        self.inputs = dict(cloth=import_bytes(job, spec["samples"]), body=import_bytes(job, spec["motion"]),
                           **{k: import_bytes(job, spec["driveStreams"][k]) for k in ("targets", "strengths")})
        self.hashes = result["frameHashes"]
        parent = history.parents[1]
        self.gaps = read_rows(parent/"geometry.csv")
        self.near = np.memmap(parent/"body-distance.f32", "<f4", "r", shape=self.positions.shape[:2])
        require([int(r["sample"]) for r in self.gaps] == list(range(self.last+1)), "Wrong contact frames")
        p = spec["physics"]
        self.cutoff = 1000*(p["material"]["thickness"]*.5+p["colliders"][0]["radius"])+.5
        require(self.cutoff == 1.5, "Different near-contact threshold")
        self.mesh = pattern.refine(7)[0]
        self.transfer = observations(pattern, self.mesh, snap.high.astype(float))[0]
        self.zones = masks(pattern, self.mesh, snap, self.transfer)
        self.zones.pop("right")
        self.zones["trunk"] = self.zones.pop("torso")
        self.proof = dict(sample=relative(self.project, sample), sampleSha256=sha(sample.read_bytes()),
                          history=ref["windows"], historySha256=sha(history.read_bytes()),
                          mapSha256=sha(self.near), gapsSha256=sha((parent/"geometry.csv").read_bytes()),
                          job=ref["job"], output=ref["outputHash"], end=self.last,
                          approved=ref["approved"], angles=ref["angles"], curve=ref["curve"],
                          speed=ref["velocities"]["body"]["peakMmSec"])
        self.windows = {w["end"]: w for w in self.known["windows"]}
        for t in snap.meta["frames"]:
            pts = snap.at(t)[0]
            require(distances(pts, self.positions[t]).max() < .001, "Cache and scene differ")
            require(np.isfinite(self.near[t]).all() and (self.near[t] > 0).all(), "Invalid distance map")
            if t in self.windows:
                for zone in ("elbow", "hem"):
                    v = self.windows[t]["regions"][zone]
                    count = int(self.contact(t)[self.zones[zone]].sum())
                    require(v["nearMin"] <= count <= v["nearMax"], "Distance map mismatch")

    def contact(self, frame):
        return self.near[frame]*1000 <= self.cutoff

    def state(self, t):
        window = self.windows.get(t)
        return dict(frame=t, gapMm=float(self.gaps[t]["gap_mm"]), selfMm=float(self.gaps[t]["garment_mm"]),
                    endPass=window["motionOK"] if window else None,
                    twoWindows=any(a+12 <= t <= b for a, b in self.known["summary"]["passIntervals"]))


def common(a, b):
    require(a.project == b.project and a.settings == b.settings and
            a.snapshot.meta["layoutSha256"] == b.snapshot.meta["layoutSha256"],
            "Different physical inputs")
    same_curve = a.name == b.name
    end = min(a.last, b.last)
    for field, x in a.inputs.items():
        y = b.inputs[field]
        n = 1 if field == "cloth" else 8
        require(np.array_equal(x[:24*n+1], y[:24*n+1]), "Different initial hold "+field)
        require(np.array_equal(x[72*n:end*n+1], y[72*n:end*n+1]), "Different terminal hold "+field)
        if same_curve:
            require(np.array_equal(x[:end*n+1], y[:end*n+1]), "Different forward drive "+field)
    mismatch = [t for t, (x, y) in enumerate(zip(a.hashes, b.hashes)) if x != y]
    position = []
    for start in range(0, end+1, 8):
        stop = min(start+8, end+1)
        mm = distances(a.positions[start:stop], b.positions[start:stop])
        position.extend(mm.max(axis=1).tolist())
    gap = np.abs(np.array([float(l["gap_mm"])-float(r["gap_mm"]) for l, r in zip(a.gaps, b.gaps)]))
    peaks = {str(v): next((i for i, d in enumerate(position) if d > v), None)
             for v in (.001, .01, .1, 1., 5., 10.)}
    return dict(matchingInput=same_curve, through=end, firstDifferent=mismatch[0] if mismatch else None,
                different=len(mismatch), firstAboveMm=peaks, maxMm=max(position), peakFrame=int(np.argmax(position)),
                firstStepMm=position[1], maxAbsGapChangeMm=float(gap.max()), maxGapFrame=int(gap.argmax()))

def compare(a, b, t, u):
    """Vertex scores use material vertices. Face scores use triangle centroids."""
    snap = a.snapshot
    x, nx, skin, *_ = snap.at(t)
    y, ny, same, *_ = b.snapshot.at(u)
    require(distances(skin, same).max() < .001, "Changed low reference")
    delta = distances(x, y)
    fx, fy = (unit(normals(p, snap.hf)) for p in (x, y))
    center = angle(unit(unit(nx).sum(axis=1)), unit(unit(ny).sum(axis=1)))
    flat = angle(fx, fy)
    corners = angle(nx.reshape(-1, 3).astype(float), ny.reshape(-1, 3).astype(float)).reshape(-1, 3)
    ca, cb = a.contact(t), b.contact(u)
    changes = ca != cb
    zones = {}
    for key, subset in a.zones.items():
        face = subset[snap.hf].sum(axis=1) >= 2
        if key == "seam":
            face = subset[snap.hf].any(axis=1)
        zones[key] = dict(vertices=int(subset.sum()), faces=int(face.sum()),
                          mm=distribution(delta, subset, 10.), centerDeg=distribution(center, face, 20.),
                          faceDeg=distribution(flat, face, 20.), cornerDeg=stats(corners[face]),
                          nearA=int(ca[subset].sum()), nearB=int(cb[subset].sum()),
                          changed=int(changes[subset].sum()), changedPct=float(100*changes[subset].mean()))
    return dict(a=a.state(t), b=b.state(u), zones=zones)


def run(entries):
    require(__debug__ and len(entries) == 4, "Expected four verified pose histories")
    cases = [PathStudy(Path(a), Path(b)) for a, b in entries]
    require([(v.name, v.last, v.ref["approved"]) for v in cases] ==
            [("Flex90", 420, False), ("Flex90", 720, False), ("Flex90", 1000, True),
             ("Return90", 600, True)], "Unexpected pose group")
    result = dict(version=1, histories=[v.proof for v in cases], comparisons={})
    for label, i, j in [("short", 0, 2), ("medium", 1, 2), ("other", 0, 1), ("reverse", 2, 3)]:
        a, b = cases[i], cases[j]
        inputs = common(a, b)
        frames = [t for t in FRAMES if t <= min(a.last, b.last)]
        rows = [compare(a, b, t, t) for t in frames]
        result["comparisons"][label] = dict(first=i, second=j, inputs=inputs, rows=rows)
        print(label, inputs["firstDifferent"], inputs["firstStepMm"], inputs["maxMm"],
              rows[-1]["zones"]["elbow"]["mm"]["p95"], flush=True)
    a, b = cases[2:]
    result["settling"] = compare(a, a, 600, 1000)
    result["endpoints"] = compare(a, b, 1000, 600)
    root = a.project/"data"/("sleeve-history-"+uuid4().hex[:8])
    root.mkdir()
    print(root.name, write(root/"history.json", result))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--entry", nargs=2, action="append", dest="entries", required=True)
    run(**vars(p.parse_args()))
