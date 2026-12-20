"""Bake the withheld high surface on a *copy* of the already sealed low prediction."""
import argparse
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from maya import cmds, standalone

from sleeve_basis import checked, load_pair, require
from sleeve_correct import run as install


def create(project, experiment, digest, evaluation, expected, names):
    require(re.fullmatch("sleeve-freeze-[0-9a-f]{8}", experiment) and
            re.fullmatch("sleeve-evaluation-[0-9a-f]{8}", evaluation), "Invalid experiment names")
    report = json.loads(checked(project/"data"/evaluation/"evaluation.json", expected))
    freeze = json.loads(checked(project/"data"/experiment/"freeze.json", digest))
    require(report["freezeSha256"] == digest and report["version"] == freeze["version"] == 1,
            "Unrelated evaluation")
    pair = freeze["pair"]
    folder, doc = load_pair(project, Path(pair["file"]).parent.name, pair["sha256"])
    require(doc["stage"] == "blind" and doc["complete"] and len(set(names)) == len(names),
            "Incomplete prediction")
    for name in names:
        test = report["results"][name]
        audit = test["input"]
        source = json.loads(checked(project/audit["sample"], audit["sampleSha256"]))
        row, = [r for r in doc["rows"] if r["name"] == name]
        item, = [r for r in freeze["predictions"] if r["name"] == name]
        info = row["geometry"]
        require(info["pointSha256"] == item["sha256"] == test["prediction"] and
                source["cache"] == audit["job"] and source["pose"] == name and
                source["frames"] == [audit["frame"]] and source["snapshot"] == audit["snapshot"] and
                source["sha256"] == audit["snapshotSha256"] and info["final"]["ok"] and
                info["skin"]["ok"] and info["final"]["reversed"] == 0, "Wrong geometry or sample")
        desc = json.loads(checked(project/"data"/"pyrrha"/"bakes"/source["snapshot"]/"snapshot.json",
                                  source["sha256"]))
        case = (project/audit["sample"]).parent/("comparison-"+uuid4().hex[:8])
        require(case.parent.name == name and case.parents[2] == project/"data", "Different project")
        case.mkdir()
        data = checked(folder/info["folder"]/"points.bin", test["prediction"])
        with (case/"Receiver.f32").open("xb") as stream:
            stream.write(data)
        proof = dict(version=1, experiment=experiment, freezeSha256=digest,
                     evaluation=evaluation, evaluationSha256=expected,
                     receiverId=desc["receiver"]["shapeId"], label="Receiver", source=source, points=test["prediction"], snapshot=None,
                     skin=dict(opposite=info["skin"]["reversed"]), contact=info["final"]["body"],
                     self=info["final"]["self"])
        file = case/"proof.json"
        with file.open("x", encoding="utf8") as stream:
            json.dump(proof, stream, indent=2, allow_nan=False)
        install(project, file)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("experiment", "digest", "evaluation", "expected"):
        p.add_argument(arg)
    p.add_argument("names", nargs="+")
    args = p.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        create(Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve(), **vars(args))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
