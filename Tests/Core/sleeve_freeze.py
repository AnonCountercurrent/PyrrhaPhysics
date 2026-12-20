"""Seal prediction assets, programs and the agreed comparison protocol before evaluation."""
import argparse
import ast
from copy import deepcopy
import json
from pathlib import Path
import platform
from uuid import uuid4

import numpy as np
import scipy

from sleeve_blend import MAX_ANGLES, FADE
from sleeve_blind import load_blind, verify_endpoint
from sleeve_catalog import require, SAMPLES, HOLDOUT
from sleeve_fields import Field
from sleeve_kinematics import checked, distances
from sleeve_selection import write
from sleeve_target import relative, sha, validate_frame, validate_mix
from sleeve_training import asset
from sleeve_world import read_basis, images, compare_frame


ROOT = Path(__file__).resolve().parents[2]
NATIVE = ("MeasureTarget.exe", "PyrrhaBakeWorker.exe")


def contract():
    return dict(method="torso", axes=["flex", "shoulder", "waist"], degrees=MAX_ANGLES.tolist(),
                fade=FADE.tolist(), referenceFrame="world-m", regionOrder=["Elbow", "Shoulder", "Trunk"],
                guard=dict(clearanceMm=1, budgetMm=120, projectedArea=.20, bindArea=.21,
                           bindEdge=.40, smooth=.20, steps=100, locked=[]),
                mixture="neutral+rg16-log", texture="RGB16-sequence", training=list(SAMPLES),
                heldOut=[dict(name=k, angles=list(a)) for k, a in HOLDOUT.items()],
                evaluation=dict(globalMm=5, globalDegrees=10, percentiles=[50, 95, 99, 100],
                    distance=["skin", "goal", "projected"],
                    angle=["skin", "geometry", "neutral", "mixed", "direct"],
                    zones=["whole", "shoulder", "elbow", "cuff", "trunk", "hem", "seam"]))


def dependencies():
    """Copy only the project-owned test modules recursively referenced by these entry points."""
    tests = ROOT/"Tests"
    modules = {}
    for directory in ("Core", "Maya"):
        for path in (tests/directory).glob("*.py"):
            modules.setdefault(path.stem, []).append(path)
    queue = ["sleeve_basis", "sleeve_freeze", "sleeve_blind"]
    seen = set()
    while queue:
        key = queue.pop()
        if key in seen or key not in modules:
            continue
        seen.add(key)
        paths = modules[key]
        require(len(paths) == 1, "Ambiguous module "+key)
        path, = paths
        yield path
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.ImportFrom):
                queue.append(node.module)
            if isinstance(node, ast.Import):
                queue.extend(n.name for n in node.names)


def save_programs(folder, doc, probe, exe):
    root = folder/"programs"
    root.mkdir()
    result = {}
    for path in sorted(dependencies()):
        result[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    for name, path, field in zip(NATIVE, (probe, exe), ("probeSha256", "workerSha256")):
        require(path.name == name, "Unexpected executable")
        result[name] = checked(path, doc[field])
    for name, buf in result.items():
        target = root/name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(buf)
    return {n: sha(b) for n, b in result.items()}


def verify_programs(folder, hashes, live):
    root = (folder/"programs").resolve()
    require(set(hashes) == {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
            and set(NATIVE).issubset(hashes), "Incomplete program set")
    if live:
        require(set(hashes)-set(NATIVE) == {p.relative_to(ROOT).as_posix() for p in dependencies()},
                "Different script dependencies")
    for name, digest in hashes.items():
        path = (root/name).resolve()
        require(path.is_relative_to(root) and (name in NATIVE or path.suffix == ".py"),
                "Unexpected program path")
        checked(path, digest)
        if live and name not in NATIVE:
            checked(ROOT/name, digest)


def pin(project, path, digest):
    rel = relative(project, path)
    checked(asset(project, rel), digest)
    return dict(file=rel, sha256=digest)


def audit_name_order(doc):
    require(doc["stage"] == "blind" and doc["complete"] and
            [r["name"] for r in doc["rows"]] == list(HOLDOUT) and
            [r["angles"] for r in doc["rows"]] == [list(a) for a in HOLDOUT.values()],
            "Changed held-out names, angles or order")


def negative_tests(pair, data, bank, model, mixed):
    def blocked(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError("Malformed experiment accepted")
    for key, value in (("name", "Flex45"), ("name", "Return90"), ("angles", [23, 0, 0])):
        doc = deepcopy(data)
        doc["rows"][0][key] = value
        blocked(audit_name_order, doc)
    blocked(audit_name_order, dict(data, rows=data["rows"][:-1]))
    blocked(audit_name_order, dict(data, rows=data["rows"][::-1]))
    blocked(audit_name_order, dict(data, stage="training"))
    row = deepcopy(data["rows"][0])
    row["geometry"]["pointSha256"] = "0"*64
    blocked(validate_frame, pair.parent, model, row)
    row = deepcopy(data["rows"][0])
    row["coefficients"][0][0] += .01
    blocked(validate_frame, pair.parent, model, row)
    broken = deepcopy(mixed)
    broken["request"]["layers"].reverse()
    blocked(validate_mix, bank, data, broken)
    broken = deepcopy(mixed)
    broken["outputs"][0]["fileFrame"] += 1
    blocked(validate_mix, bank, data, broken)
    return 10

def model_identity(bank, model, field, doc):
    project = bank.project
    study = json.loads(checked(asset(project, doc["study"]), doc["studySha256"]))
    delivery = json.loads(checked(asset(project, doc["delivery"]), doc["deliverySha256"]))
    layers = delivery["catalog"]+"/layers.bin"
    raw = checked(asset(project, layers), delivery["report"]["archiveSha256"])
    require(model.method == "torso" and field.count == 865616 and not field.green and
            doc["regions"] == contract()["regionOrder"] and len(raw) == delivery["report"]["archiveBytes"],
            "Wrong projection, map or layer package")
    samples = {}
    for name in SAMPLES:
        item = bank.entries[name]
        record = {k: item[k] for k in ("frame", "job", "inputHash", "outputHash", "id", "points",
                                       "snapshot", "originalSnapshot", "receipt", "maps", "bodyHash")}
        record["localSha256"] = sha(bank.local[name].astype("<f8").tobytes())
        samples[name] = record
    return dict(common=bank.common, samples=samples, rigSha256=study["rigSha256"], bankSha256=bank.key,
                studySha256=doc["studySha256"], deliverySha256=doc["deliverySha256"],
                atlasSha256=doc["atlasSha256"], layersSha256=sha(raw), coverageSha256=field.coverage,
                masksSha256=sha(model.regions.astype("<f8").tobytes()))


def inspect(pair, digest, basis, stamp, reference, baseline):
    bank, model, doc, mixed, textures = load_blind(pair, digest)
    verify_endpoint(reference, baseline, bank, doc, mixed)
    audit_name_order(doc)
    field = Field(bank, model)
    samples = read_basis(basis, stamp, digest, doc["rows"], field.s)
    result = []
    for row, out in zip(doc["rows"], mixed["outputs"]):
        name = row["name"]
        points = validate_frame(pair.parent, model, row)
        skin, _, _ = model.rig.at(row["angles"])
        require(distances(points, samples[name][0][0]).max() < .001 and
                distances(skin, samples[name][1][0]).max() < .001, "Changed Maya receiver")
        normal = images(field, textures, out)
        entry = dict(name=name, angles=row["angles"], sha256=row["geometry"]["pointSha256"],
                     normal=out["normal"]["decodedSha256"], risk=out["risk"]["decodedSha256"])
        result.append(entry)
    return bank, model, field, doc, mixed, samples, textures, result


def seal(pair, digest, basis, stamp, reference, baseline, probe, exe):
    bank, model, field, doc, mixed, samples, textures, rows = inspect(
        pair, digest, basis, stamp, reference, baseline)
    rejected = negative_tests(pair, doc, bank, model, mixed)
    root = bank.project
    folder = root/"data"/("sleeve-freeze-"+uuid4().hex[:8])
    folder.mkdir()
    saved = save_programs(folder, doc, probe, exe)
    audits = {}
    for row, out in zip(rows, mixed["outputs"]):
        normal = images(field, textures, out)
        audit = compare_frame(field, samples[row["name"]], normal)
        require(audit["invalid"] == 0 and audit["covered"] == 865616, "Uncovered pixels")
        audits[row["name"]] = audit
        whole = audit["regions"]["whole"]
        print(row["name"], whole["count"], whole["back"], whole["minimumDeterminant"], flush=True)
    result = dict(version=1, protocol=contract(), training=model_identity(bank, model, field, doc),
                  predictions=rows, sampling=audits, programs=saved, rejections=rejected,
                  tools=dict(maya=2022, python=platform.python_version(), scipy=scipy.__version__,
                             numpy=np.__version__), pair=pin(root, pair, digest), basis=pin(root, basis, stamp),
                  reference=pin(root, reference, baseline))
    path = folder/"freeze.json"
    key = write(path, result)
    print("Saved", folder.name, key, flush=True)
    reopen(path, key)
    print("Verified", folder.name, key, len(saved))


def reopen(path, key, live=True):
    path = path.resolve()
    root = path.parents[2]
    require(path.name == "freeze.json" and path.parents[1].name == "data", "Invalid experiment")
    freeze = json.loads(checked(path, key))
    require(freeze["version"] == 1 and freeze["protocol"] == contract(), "Changed protocol")
    verify_programs(path.parent, freeze["programs"], live)
    args = []
    for field in ("pair", "basis", "reference"):
        pinning = freeze[field]
        args.extend([asset(root, pinning["file"]), pinning["sha256"]])
    bank, model, field, doc, mixed, samples, textures, rows = inspect(*args)
    require(freeze["training"] == model_identity(bank, model, field, doc) and
            rows == freeze["predictions"] and
            freeze["programs"][NATIVE[0]] == doc["probeSha256"] and
            freeze["programs"][NATIVE[1]] == doc["workerSha256"], "Different sealed model or predictions")
    return freeze, bank, model, field, doc, mixed, samples, textures


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_subparsers(dest="mode", required=True)
    new = modes.add_parser("seal")
    for name in ("pair", "digest", "basis", "stamp", "reference", "baseline", "probe", "exe"):
        new.add_argument(name, type=str if name in ("digest", "stamp", "baseline") else Path)
    test = modes.add_parser("verify")
    test.add_argument("path", type=Path)
    test.add_argument("key")
    args = vars(parser.parse_args())
    if args.pop("mode") == "seal":
        seal(**args)
    else:
        saved, *_ = reopen(**args)
        print("Intact", len(saved["predictions"]), len(saved["programs"]))
