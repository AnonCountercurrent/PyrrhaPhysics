"""Generate paired geometry and wrinkle samples using only approved training assets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from sleeve_catalog import require
from sleeve_kinematics import SAMPLES, checked
from sleeve_mix import mix
from sleeve_selection import write
from sleeve_sweep import binary, check_one, model_from, surface
from sleeve_training import asset


REGIONS = ["Elbow", "Shoulder", "Trunk"]
SYNTHETIC = {"Half": (60., 16., 16.)}


def relative(project, path):
    return path.resolve().relative_to(project).as_posix()


def sha(data):
    return sha256(data).hexdigest()


def atlas_for(bank, model, delivery, expected):
    info = json.loads(checked(delivery, expected))
    path = asset(bank.project, info["catalog"]+"/atlas.json")
    atlas = json.loads(checked(path, info["atlasSha256"]))
    report = atlas["report"]
    poses = report["poses"]
    require(info["complete"] == bank.complete and info["bankSha256"] == bank.key and
            report == info["report"] and report["regions"] == REGIONS and
            report["material"]["layoutSha256"] == bank.common["layout"] and
            report["material"]["texture"] == bank.common["texture"] and
            [p["name"] for p in poses] == list(bank.names), "Changed atlas, material or layer order")
    selection = json.loads(checked(path.parents[1]/"selection.json", report["selectionSha256"]))
    require(selection["weights"] == model.regions.ravel().tolist() and
            selection["regions"] == REGIONS, "Different regional masks")
    for name, pose in zip(bank.names, poses):
        entry = bank.entries[name]
        require(pose["frame"] == entry["frame"] and pose["snapshotId"] == entry["snapshot"] and
                pose["jobId"] == entry["job"] and pose["batchSha256"] == entry["maps"]["batch"],
                "Mismatched source "+name)
    return path, info["atlasSha256"]


def coefficients(model, angles, blend):
    table = model.driver.blend(angles, np.eye(3))
    require(not blend.outside and not table.outside and
            np.allclose(model.regions @ table.factors, blend.factors, rtol=0, atol=1.e-12),
            "Different geometry and texture weights")
    return table.factors[:, 1:].tolist()


def predict(probe, folder, model, name, angles, frame):
    goal, raw, body, blend = model.at(angles)
    table = coefficients(model, angles, blend)
    report, final = check_one(probe, folder/("frame-%04d" % frame), model.rig, raw, body, goal, "api")
    require(final is not None and report["final"]["ok"], "No checked geometry for "+name)
    if name in SAMPLES:
        require(report["status"] == "unchanged", "Training pose was projected")
    return dict(frame=frame, name=name, angles=list(angles), coefficients=table,
                support=blend.support, outside=list(blend.outside), geometry=report)


def validate_frame(folder, model, row):
    name, angles = row["name"], row["angles"]
    goal, raw, body, blend = model.at(angles)
    require(row["coefficients"] == coefficients(model, angles, blend) and
            row["support"] == blend.support and row["outside"] == list(blend.outside),
            "Changed coefficient table or driver coverage")
    doc, rig = row["geometry"], model.rig
    require(doc["folder"] == "frame-%04d" % row["frame"] and doc["final"]["ok"],
            "Unexpected geometry folder or failure")
    directory = folder/doc["folder"]
    buf = checked(directory/"input.bin", doc["inputSha256"])
    require(buf == surface(raw, rig.low.faces)+surface(body, rig.body.faces)+
            binary(rig.low.bind)+binary(goal), "Input is for a different pose or topology")
    final = np.frombuffer(checked(directory/"points.bin", doc["pointSha256"]), "<f4").reshape(raw.shape)
    require(np.isfinite(final).all() and
            ((doc["status"] == "unchanged" and binary(goal) == final.tobytes()) or
             (doc["status"] == "adjusted" and name not in SAMPLES and not doc["goal"]["ok"])),
            "Unexpected change to projected points")
    return final


def expected_frames(bank):
    return {**{k: SAMPLES[k] for k in bank.names}, **SYNTHETIC}


def paired(folder, study, digest, delivery, expected, probe, exe, bank, model, frames, stage):
    atlas, stamp = atlas_for(bank, model, delivery, expected)
    project = bank.project
    rows = []
    for t, (name, angles) in enumerate(frames.items(), 1):
        row = predict(probe, folder, model, name, angles, t)
        validate_frame(folder, model, row)
        print(name, row["geometry"]["status"], row["geometry"]["correction"]["peakMm"], flush=True)
        rows.append(row)
    textures, receipt, timing = mix(exe, project, atlas, stamp, bank.names, REGIONS,
                                    [(v["frame"], v["coefficients"]) for v in rows], sequence=True)
    return dict(version=1, stage=stage, complete=bank.complete, study=relative(project, study),
                studySha256=digest, delivery=relative(project, delivery), deliverySha256=expected,
                bankSha256=bank.key, atlasSha256=stamp, controls=list(bank.names), regions=REGIONS,
                textureFile=relative(project, textures/"mixed.json"), mixSha256=receipt["mixSha256"],
                probeSha256=sha(probe.read_bytes()), workerSha256=sha(exe.read_bytes()), timing=timing,
                layoutSha256=bank.common["layout"], rows=rows)


def validate_mix(bank, report, doc):
    request = doc["request"]
    expected = [dict(frame=v["frame"], coefficients=v["coefficients"]) for v in report["rows"]]
    require(doc["version"] == request["version"] and
            (doc["version"] == 1 or (doc["version"] == 2 and request["naming"] == "sequence" and
             [o["fileFrame"] for o in doc["outputs"]] == list(range(1, len(expected)+1)))) and
            request["samples"] == expected and request["atlasSha256"] == report["atlasSha256"] and
            [request["neutral"]]+request["layers"] == report["controls"] == list(bank.names) and
            request["regions"] == report["regions"] == REGIONS and
            doc["layoutSha256"] == report["layoutSha256"] == bank.common["layout"] and
            [p["frame"] for p in doc["outputs"]] == [p["frame"] for p in expected] and
            doc["covered"] == 865616 and doc["padded"] == 62300 and (doc["width"], doc["height"]) == (1024, 1024),
            "Mixed image order, controls, geometry or layout differs")


def load_pair(file, digest, partial=False, stage="training", poses=None):
    file = file.resolve()
    project = file.parents[2]
    doc = json.loads(checked(file, digest))
    require(file.name == "pair.json" and file.parents[1].name == "data" and
            doc["version"] == 1 and doc["stage"] == stage, "Invalid paired study")
    _, bank, model = model_from(asset(project, doc["study"]), doc["studySha256"], partial, "torso")
    _, stamp = atlas_for(bank, model, asset(project, doc["delivery"]), doc["deliverySha256"])
    require(bank.complete == doc["complete"] and bank.key == doc["bankSha256"] and
            stamp == doc["atlasSha256"], "Different bank or package")
    if poses is None:
        require(stage == "training", "Unknown evaluation poses")
        poses = expected_frames(bank)
    require([(r["frame"], r["name"], r["angles"]) for r in doc["rows"]] ==
            [(t, name, list(angles)) for t, (name, angles) in enumerate(poses.items(), 1)],
            "Changed test poses")
    path = asset(project, doc["textureFile"])
    mixed = json.loads(checked(path, doc["mixSha256"]))
    validate_mix(bank, doc, mixed)
    for row in doc["rows"]:
        validate_frame(file.parent, model, row)
    return bank, model, doc, mixed, path.parent


def run(study, digest, delivery, expected, probe, exe, partial=False):
    project, bank, model = model_from(study, digest, partial, "torso")
    folder = project/"data"/("sleeve-pair-"+uuid4().hex[:8])
    folder.mkdir()
    report = paired(folder, study, digest, delivery, expected, probe, exe, bank, model,
                    expected_frames(bank), "training")
    require(report["rows"][-1]["geometry"]["status"] == "adjusted", "Need an adjusted sample")
    stamp = write(folder/"pair.json", report)
    load_pair(folder/"pair.json", stamp, partial)
    print(folder.name, stamp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("study", "digest", "delivery", "expected", "probe", "exe"):
        parser.add_argument(key, type=str if key in ("digest", "expected") else Path)
    parser.add_argument("--partial", action="store_true")
    run(**vars(parser.parse_args()))
