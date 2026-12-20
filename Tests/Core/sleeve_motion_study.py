"""Separate geometric fit, configuration-only prediction and temporal errors on a real clip."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from pose_decode import angle
from sleeve_bank import masks
from sleeve_catalog import require
from sleeve_clip import Clip, TIMES
from sleeve_fit import observations
from sleeve_kinematics import checked, distances
from sleeve_receipts import TESTS
from sleeve_rotation import unit
from sleeve_selection import write
from sleeve_target import relative, sha, validate_frame
from sleeve_verify import distance, self_distance, shape_stats


def verify_examples(clip, directory, fit, proof):
    require(proof["version"] == 1 and proof["clipSha256"] == clip.provenance["clipSha256"]
            and [v["frame"] for v in proof["rows"]] == list(TESTS), "Missing control frames")
    selected = {r["frame"]: r for r in fit["frames"]}
    for record in proof["rows"]:
        frame = record["frame"]
        folder = clip.project/"data"/"pyrrha"/"fits"/record["id"]
        doc = json.loads(checked(folder/"fit.json", record["stamp"]))
        row = selected[frame]
        require(doc["accepted"] == row["accepted"] and doc["snapshotSha256"] == fit["snapshotSha256"] and
                doc["request"] == dict(clip.contract["training"]["common"]["criterion"], frame=frame)
                and doc["method"] == clip.contract["training"]["common"]["method"] and
                doc["targets"][0]["step"] == row["step"] and doc["targets"][0]["targetSha256"] ==
                sha(clip.body[row["step"]].tobytes()), "Wrong fit setting or body")
        if row["accepted"]:
            raw = checked(folder/"points.bin", doc["arrays"]["fittedSha256"])
            require(raw == (directory/(str(frame)+".f32")).read_bytes(), "Single and batch positions differ")
        values = doc["report"]
        require(values["after"]["p95Mm"] == row["p95Mm"] and
                values["after"]["maximumMm"] == row["maxMm"] and
                values["refinement"]["selectedStep"] == row["selected"] and
                values["final"]["self"]["mm"] == row["selfMm"] and
                values["final"]["targets"][0]["mm"] == row["bodyMm"], "Different single-frame metrics")


def verification(points, base, faces, body, other, initial, expected):
    target = distance(points[faces], body[other].astype(float))[0]*1000
    own = self_distance(points, faces)[0]*1000
    check = shape_stats(points, base, faces)
    require(min(target, own) >= 1 and check["projectedMin"] >= .19999 and check["opposite"] == 0,
            "Invalid discrete contact or faces")
    movement = float(distances(points, base).max())
    require(movement <= 120.001 and max(abs(a-b) for a, b in zip(
        (target, own, check["projectedMin"], movement), expected)) < .001, "Different limits")
    return dict(body=target, self=own, projected=check["projectedMin"], movement=movement,
                bind=shape_stats(points, initial, faces)["edge"])


def summarize(values, region):
    group = values[region]
    require(len(group) and np.isfinite(group).all(), "Invalid region values")
    return dict(p95=float(np.percentile(group, 95)), maximum=float(group.max()),
                vertex=int(np.flatnonzero(region)[group.argmax()]))


def scores(array, zones):
    return {name: summarize(array, mask) for name, mask in zones.items()}


class Change:
    def __init__(self, zones):
        self.zones = {k: zones[k] for k in ("whole", "elbow", "shoulder", "hem")}
        self.previous = {}
        self.first = {}
        self.normals = None

    def at(self, surfaces, normals):
        row = {}
        current = {k: v for k, v in surfaces.items()}
        current.update({k+"Error": v-surfaces["high"] for k, v in surfaces.items() if k != "high"})
        first = {}
        for k, x in current.items():
            if k in self.previous:
                delta = first[k] = x-self.previous[k]
                part = {"step": scores(np.linalg.norm(delta, axis=1)*1000, self.zones)}
                if k in self.first:
                    part["second"] = scores(distances(delta, self.first[k]), self.zones)
                row[k] = part
        if self.normals is not None:
            turn = angle(normals, self.normals)
            row["highCenterDeg"] = dict(p95=float(np.percentile(turn, 95)), peak=float(turn.max()),
                                        face=int(turn.argmax()))
        self.previous, self.first, self.normals = current, first, normals
        return row


def report_frames(clip, path, forecast, fitted, doc):
    require(forecast["frames"] == TIMES and len(forecast["samples"]) == len(TIMES) and
            all(forecast[k] == v for k, v in clip.provenance.items()) and
            forecast["probeSha256"] == clip.contract["programs"]["MeasureTarget.exe"],
            "Different static study")
    require(doc["version"] == 1 and doc["snapshotSha256"] == clip.source["sha256"] and
            [r["frame"] for r in doc["frames"]] == TIMES, "Different fit study")
    snap, rig = clip.snapshot, clip.model.rig
    pattern = clip.field.pattern
    mesh = pattern.refine(7)[0]
    transfer = observations(pattern, mesh, snap.high.astype(float))[0]
    zones = masks(pattern, mesh, snap, transfer)
    change = Change(zones)
    lookup = {r["frame"]: r for r in forecast["rows"]}
    body_faces, faces = rig.body.faces, snap.lf
    initial = snap.low.astype(float)
    for t, link, fitted_row in zip(TIMES, forecast["samples"], doc["frames"]):
        high, hn, skin, drift = clip.truth(t)
        src = lookup[link]
        require(src["angles"] == clip.angles[t] and fitted_row["step"] == t*8, "Wrong control mapping")
        target = clip.body[t*8]
        record = dict(frame=t, angles=clip.angles[t], drift=drift, sample=link, checks={}, hashes={},
                      failures={}, metrics={})
        points = dict(skin=skin)
        g = src["geometry"]
        if g["final"]:
            p = points["static"] = validate_frame(path.parent, clip.model, src).astype(float)
            rec = g["final"]
            expected = [rec["body"]["mm"], rec["self"]["mm"], rec["area"], rec["movementMm"]]
            # Projection used the independently recomputed single-precision kinematic target.
            raw, _, body = rig.at(src["angles"])
            checks = verification(p, raw.astype("<f4").astype(float), faces, body.astype("<f4"),
                                  body_faces, initial, expected)
            checks["visibleBody"] = distance(p[faces], target[body_faces].astype(float))[0]*1000
            require(checks["visibleBody"] >= 1., "Disagreement on the evaluated target")
            record["checks"]["static"] = checks
        else:
            record["failures"]["static"] = g["status"]
        binary = fitted.parent/(str(t)+".f32")
        require(fitted_row["accepted"] == binary.is_file(), "Rejected fit left positions")
        if fitted_row["accepted"]:
            p = points["fit"] = np.fromfile(binary, "<f4").astype(float).reshape(skin.shape)
            limits = [fitted_row[k] for k in ("bodyMm", "selfMm", "area", "movementMm")]
            record["checks"]["fit"] = verification(p, skin.astype("<f4").astype(float), faces,
                                                    target, body_faces, initial, limits)
        else:
            record["failures"]["fit"] = fitted_row.get("reason", "P95 above budget")
        lifted = {"high": high.copy()}
        for name, p in points.items():
            q = lifted[name] = transfer @ p
            record["hashes"][name] = sha(p.astype("<f4").tobytes())
            err = record["metrics"][name] = scores(distances(q, high), zones)
            if name == "fit":
                require(abs(err["whole"]["p95"]-fitted_row["p95Mm"]) < .001 and
                        abs(err["whole"]["maximum"]-fitted_row["maxMm"]) < .001,
                        "Wrong correspondence")
        record["change"] = change.at(lifted, unit(unit(hn).sum(axis=1)))
        yield record

def run(path, digest, seal, key, forecast, prediction, fitted, stamp, receipts, signed):
    start = perf_counter()
    clip = Clip(path, digest, seal, key)
    inputs = json.loads(checked(forecast, prediction))
    batch = json.loads(checked(fitted, stamp))
    proof = json.loads(checked(receipts, signed))
    verify_examples(clip, fitted.parent, batch, proof)
    print("Single-frame checks passed", TESTS, flush=True)
    output = clip.project/"data"/("sleeve-temporal-"+uuid4().hex[:8])
    output.mkdir()
    rows = []
    for row in report_frames(clip, forecast, inputs, fitted, batch):
        rows.append(row)
        if row["frame"] in TESTS:
            print(row["frame"], "P95", *(round(data["whole"]["p95"], 5) for data in row["metrics"].values()),
                  row["failures"], flush=True)
    require(len(rows) == len(TIMES), "Missing frames")
    report = dict(version=1, **clip.provenance, forecast=relative(clip.project, forecast),
                  forecastSha256=prediction, fitted=relative(clip.project, fitted), fitSha256=stamp,
                  receipts=relative(clip.project, receipts), receiptsSha256=signed, frames=rows,
                  complete=not any(v["failures"] for v in rows), seconds=perf_counter()-start)
    print(output.name, write(output/"measurement.json", report), report["complete"], report["seconds"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("path", "digest", "seal", "key", "forecast", "prediction", "fitted", "stamp", "receipts", "signed"):
        parser.add_argument(name, type=Path if name in ("path", "seal", "forecast", "fitted", "receipts") else str)
    run(**vars(parser.parse_args()))
