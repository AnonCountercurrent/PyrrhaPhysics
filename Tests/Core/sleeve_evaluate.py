"""Pre-registered evaluation. Never trains, resamples poses or changes prediction assets."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from sleeve_catalog import HOLDOUT, SAMPLES, require
from sleeve_freeze import reopen
from sleeve_kinematics import checked
from sleeve_reference import admit, match_take, read_catalog
from sleeve_score import score
from sleeve_selection import write
from sleeve_target import relative, sha, validate_mix
from sleeve_training import asset
from sleeve_world import images


def rejections(name, ref, sample, bank, doc, mixed):
    def blocked(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError("Invalid experiment accepted")
    for key, value in (("frames", [ref["frame"]-1]), ("pose", "Flex90"), ("cache", "0"*32)):
        blocked(match_take, name, ref, dict(sample, **{key: value}))
    blocked(match_take, name, dict(ref, approved=False), sample)
    changed = deepcopy(ref)
    changed["summary"]["consecutiveWindows"] = False
    blocked(match_take, name, changed, sample)
    blocked(match_take, name, dict(ref, angles=[1, 2, 3]), sample)
    changed = deepcopy(mixed)
    changed["request"]["layers"].reverse()
    blocked(validate_mix, bank, doc, changed)
    blocked(checked, asset(bank.project, doc["textureFile"]), "0"*64)
    return 8


def calibration(world, expected, freeze, bank, model, field, samples, mixed, textures):
    # The return label receives exactly the same prediction as the forward pose.
    # Its high reference here is the original training sample, not the return sample.
    baseline = json.loads(checked(world, expected))
    require(baseline["complete"] and baseline["bankSha256"] == bank.key and
            baseline["pairSha256"] == freeze["reference"]["sha256"], "Wrong training reference")
    index = list(SAMPLES).index("Flex90")
    output = mixed["outputs"][list(HOLDOUT).index("Return90")]
    normal = images(field, textures, output)
    goal, *_ = model.at(SAMPLES["Flex90"])
    report = score(field, field.views[index], samples["Return90"], goal, normal)
    original = baseline["tests"]["Flex90"]["regions"]
    entry = bank.entries["Flex90"]
    for zone in freeze["protocol"]["evaluation"]["zones"]:
        observed = report["shading"]["regions"][zone]
        target = original[zone]
        require(observed["count"] == target["count"] and observed["predictedBack"] == target["back"]
                and observed["direct"]["p95"] < .01, "Wrong signed normal or coverage")
        for mode in ("skin", "geometry", "neutral", "mixed"):
            for metric in ("median", "p95", "p99", "max"):
                require(abs(observed[mode][metric]-target[mode][metric]) < .01,
                        "Calibration drift in "+zone+"/"+mode)
        before = entry["residual"]["torso" if zone == "trunk" else zone]["final"]
        after = report["material"][zone]["projected"]
        require(all(abs(after[k]-before[k]) < .001 for k in ("median", "p95", "p99", "max")),
                "Different physical correspondence")
    print("Forward calibration", report["material"]["whole"]["projected"]["p95"],
          report["shading"]["regions"]["whole"]["mixed"]["p95"], flush=True)
    return report


def run(seal, key, catalog, stamp, world, expected, files, partial):
    start = perf_counter()
    require(__debug__, "Snapshot validation requires assertions")
    freeze, bank, model, field, doc, mixed, samples, textures = reopen(seal, key)
    library = read_catalog(catalog, stamp, bank, partial)
    root = bank.project
    tests = {}
    for file in files:
        path = file.resolve()
        name = path.parent.name
        require(name in HOLDOUT and name not in tests and name in library["poses"], "Unexpected pose file")
        tests[name] = path
    available = [name for name in HOLDOUT if name in library["poses"]]
    require(list(tests) == available and (partial or available == list(HOLDOUT)), "Missing or reordered trial")
    folder = root/"data"/("sleeve-evaluation-"+uuid4().hex[:8])
    folder.mkdir()
    proof = calibration(world, expected, freeze, bank, model, field, samples, mixed, textures)
    report = dict(version=1, complete=not partial, freeze=relative(root, seal), freezeSha256=key,
                  reference=relative(root, catalog), catalogSha256=stamp, world=relative(root, world),
                  worldSha256=expected, calibration=proof, results={})
    report["programs"] = {name: sha(Path(__file__).with_name(name).read_bytes()) for name in
                          ("sleeve_reference.py", "sleeve_evaluate.py", "sleeve_score.py")}
    for row, out in zip(doc["rows"], mixed["outputs"]):
        name = row["name"]
        if name not in tests:
            continue
        path = tests[name]
        ref = library["poses"][name]
        negative = rejections(name, ref, json.loads(path.read_bytes()), bank, doc, mixed)
        truth, audit = admit(name, path, library, bank, samples[name])
        goal, *_ = model.at(row["angles"])
        normal = images(field, textures, out)
        first = field.views[bank.names.index("Flex90")] if name == "Return90" else None
        values = score(field, truth, samples[name], goal, normal, first)
        values.update(input=audit, negative=negative, prediction=row["geometry"]["pointSha256"])
        whole = values["shading"]["regions"]["whole"]
        require(whole["count"] == 865616 and whole["predictedBack"] == out["nonPositiveZ"] and
                whole["direct"]["p95"] < .01, "Bad signed reference or coverage")
        report["results"][name] = values
        print(name, "mm", *(round(values["material"]["whole"][k]["p95"], 5) for k in
               ("skin", "goal", "projected")), "degrees", *(round(whole[k]["p95"], 5)
               for k in ("skin", "geometry", "neutral", "mixed", "direct")), flush=True)
    require(list(report["results"]) == available, "Incomplete scores")
    report["elapsed"] = perf_counter()-start
    output = folder/"evaluation.json"
    token = write(output, report)
    require(json.loads(checked(output, token)) == report, "Changed output")
    print(folder.name, token, report["complete"], round(report["elapsed"], 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("seal", "key", "catalog", "stamp", "world", "expected"):
        parser.add_argument(key, type=str if key in ("key", "stamp", "expected") else Path)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--partial", action="store_true")
    run(**vars(parser.parse_args()))
