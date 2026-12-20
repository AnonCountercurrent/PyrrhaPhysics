"""Pin the real return motion and sample the already-frozen static approximation."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from sleeve_catalog import require
from sleeve_drape import import_bytes
from sleeve_freeze import reopen
from sleeve_kinematics import checked, distances
from sleeve_normals import Snapshot
from sleeve_selection import write
from sleeve_sweep import check_one
from sleeve_target import coefficients, relative, sha, validate_frame


TIMES = list(range(24, 144))


class Clip:
    def __init__(self, path, digest, seal, key):
        require(__debug__, "Use assertions in the reference programs")
        freeze, bank, model, field, *_ = reopen(seal, key)
        project = bank.project
        doc = json.loads(checked(path, digest))
        self.project, self.model, self.field = project, model, field
        self.source, self.contract = doc, freeze
        self.provenance = dict(clip=relative(project, path), clipSha256=digest,
                               freeze=relative(project, seal), freezeSha256=key)
        score = json.loads(checked(project/"data"/doc["score"]/"evaluation.json", doc["scoreSha256"]))
        ref = score["results"]["Return90"]["input"]
        require(score["freezeSha256"] == key and doc["pose"] == "Return90" and
                doc["cache"] == ref["job"] and path.resolve().parent == (project/ref["sample"]).parent and
                doc["frames"] == TIMES and len(doc["controls"]) == len(TIMES), "Wrong motion source")
        checked(project/doc["scene"], doc["sceneSha256"])
        self.snapshot = snap = Snapshot(path.resolve(), field.pattern)
        common = bank.common
        meta = snap.meta
        require(snap.n == 7 and meta["frames"] == TIMES and meta["fps"] == 30 and
                meta["layoutSha256"] == common["layout"] and meta["texture"] == common["texture"] and
                meta["receiver"]["topologyHash"] == common["receiverTopology"] and
                meta["source"]["topologyHash"] == common["sourceTopology"], "Incompatible layout")
        job = project/"cache"/"pyrrha"/doc["cache"]
        result = json.loads((job/"result.json").read_bytes())
        spec = json.loads((job/"job.json").read_bytes())
        require(spec["startFrame"] == 0 and spec["endFrame"] == 600 and
                spec["physics"]["substeps"] == 8 and
                (meta["source"]["inputHash"], meta["source"]["outputHash"]) ==
                (spec["inputHash"], result["outputHash"]), "Changed physical cache")
        self.body = import_bytes(job, spec["motion"])
        self.high = import_bytes(job, result["positions"])
        require(np.array_equal(import_bytes(job, spec["colliderTriangles"]), model.rig.body.faces)
                and np.array_equal(import_bytes(job, spec["triangles"]), snap.hf), "Changed topology")
        self.angles = dict(zip(TIMES, doc["controls"]))
        for t, a in self.angles.items():
            start, end, u, v = (24, 55, 0., 120.) if t < 55 else (55, 72, 120., 90.)
            f = min(1., (t-start)/(end-start))
            expected = u+(v-u)*f*f*(3.-2.*f)
            require(np.max(np.abs(np.array(a)-[expected, 0, 0])) < 1.e-7, "Unexpected key curve")

    def truth(self, t):
        x, hn, y, *_ = self.snapshot.at(t)
        low, _, body = self.model.rig.at(self.angles[t])
        drift = dict(skin=float(distances(y, low).max()), high=float(distances(x, self.high[t]).max()),
                     body=float(distances(self.body[t*8], body).max()))
        require(max(drift.values()) < .001, "Different motion at frame "+str(t))
        return x, hn, y, drift


def run(path, digest, seal, key, probe):
    clip = Clip(path, digest, seal, key)
    model = clip.model
    stamp = sha(probe.read_bytes())
    require(stamp == clip.contract["programs"]["MeasureTarget.exe"], "Different projection program")
    folder = clip.project/"data"/("sleeve-static-"+uuid4().hex[:8])
    folder.mkdir()
    unique = {}
    mapping = [unique.setdefault(tuple(a), t) for t, a in clip.angles.items()]
    def solve(t):
        angles = clip.angles[t]
        goal, raw, body, blend = model.at(angles)
        table = coefficients(model, angles, blend)
        report, result = check_one(probe, folder/("frame-%04d" % t), model.rig, raw, body, goal, "api")
        row = dict(frame=t, angles=angles, name="Time%d" % t, support=blend.support,
                   outside=list(blend.outside), coefficients=table, geometry=report)
        if result is not None:
            validate_frame(folder, model, row)
        return row
    start = perf_counter()
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(solve, unique.values()))
    failures = [v["frame"] for v in rows if not v["geometry"]["final"]]
    report = dict(version=1, **clip.provenance, probeSha256=stamp, frames=TIMES, samples=mapping, rows=rows,
                  failed=failures, seconds=perf_counter()-start)
    print("Distinct control values", len(rows), "failed", failures, "seconds", report["seconds"])
    print(folder.name, write(folder/"forecast.json", report))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    p.add_argument("seal", type=Path)
    p.add_argument("key")
    p.add_argument("probe", type=Path)
    run(**vars(p.parse_args()))
