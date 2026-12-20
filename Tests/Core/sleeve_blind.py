"""Pre-register the blind set and emit predictions without opening its source meshes."""
import argparse
from pathlib import Path
from uuid import uuid4

from sleeve_catalog import HOLDOUT, SAMPLES, require
from sleeve_selection import write
from sleeve_sweep import model_from
from sleeve_target import load_pair, paired, sha


def verify_endpoint(reference, stamp, bank, data, mixed):
    training, _, source, baseline, _ = load_pair(reference, stamp)
    require(training.key == bank.key and training.project == bank.project and
            all(source[k] == data[k] for k in ("studySha256", "atlasSha256", "layoutSha256",
                "probeSha256", "workerSha256", "deliverySha256")), "Different reference model")
    k = list(SAMPLES).index("Flex90")
    j = list(HOLDOUT).index("Return90")
    a, b = source["rows"][k], data["rows"][j]
    require(a["angles"] == b["angles"] and a["coefficients"] == b["coefficients"] and
            all(a["geometry"][key] == b["geometry"][key] for key in ("inputSha256", "pointSha256")) and
            all(baseline["outputs"][k][key]["decodedSha256"] == mixed["outputs"][j][key]["decodedSha256"]
                for key in ("normal", "risk")), "Static prediction changed with path label")


def load_blind(path, digest):
    require(tuple(HOLDOUT.values()) == ((22.5, 0, 0), (67.5, 0, 0), (105, 0, 0),
                                         (75, 24, 22), (90, 0, 0)), "Changed held-out angles")
    values = load_pair(path, digest, False, "blind", HOLDOUT)
    bank, _, data, mixed, _ = values
    require(bank.complete and list(bank.names) == list(SAMPLES) and mixed["version"] == 2 and
            all(not r["outside"] and r["support"] == 1. for r in data["rows"]),
            "Incomplete training data, legacy mix or extrapolation")
    return values


def run(study, digest, delivery, expected, probe, exe, reference, stamp):
    project, bank, model = model_from(study, digest, False, "torso")
    folder = project/"data"/("sleeve-pair-"+uuid4().hex[:8])
    folder.mkdir()
    pinned = [sha(p.read_bytes()) for p in (probe, exe)]
    result = paired(folder, study, digest, delivery, expected, probe, exe, bank, model, HOLDOUT, "blind")
    require([result["probeSha256"], result["workerSha256"]] == pinned, "Programs changed during run")
    path = folder/"pair.json"
    token = write(path, result)
    _, _, data, mixed, _ = load_blind(path, token)
    verify_endpoint(reference, stamp, bank, data, mixed)
    print(folder.name, token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("study", "digest", "delivery", "expected", "probe", "exe", "reference", "stamp"):
        parser.add_argument(key, type=str if key in ("digest", "expected", "stamp") else Path)
    run(**vars(parser.parse_args()))
