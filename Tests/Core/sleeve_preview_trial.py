"""Build a reversible synthetic angle path, followed by isolated training views."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import SAMPLES, checked
from sleeve_selection import write
from sleeve_sweep import model_from
from sleeve_target import SYNTHETIC, paired, load_pair, relative


HALF = 12
LENGTH = 2*HALF+1


def poses(names):
    def angles(k):
        t = min(k, 2*HALF-k)/HALF
        return [a*t*t*(3-2*t) for a in SYNTHETIC["Half"]]
    return {**{"Curve%02d" % k: angles(k) for k in range(LENGTH)},
            **{n: SAMPLES[n] for n in names}}


def verify_cycle(doc, textures):
    samples = doc["rows"][:LENGTH]
    require(len(samples) == LENGTH and samples[HALF]["angles"] == list(SYNTHETIC["Half"]),
            "Wrong motion apex")
    sequence = textures["outputs"][:LENGTH]
    for k in range(HALF):
        a, b = samples[k], samples[-k-1]
        require(a["angles"] == b["angles"] and a["coefficients"] == b["coefficients"] and
                a["geometry"]["pointSha256"] == b["geometry"]["pointSha256"] and
                all(sequence[k][channel]["decodedSha256"] == sequence[-k-1][channel]["decodedSha256"]
                    for channel in ("normal", "risk")), "Different forward and reverse data")
    require(sequence[0]["normal"]["decodedSha256"] == textures["outputs"][LENGTH]["normal"]["decodedSha256"],
            "Different neutral map")


def run(study, digest, delivery, expected, probe, exe, partial=False):
    project, bank, model = model_from(study, digest, partial, "torso")
    folder = project/"data"/("sleeve-pair-"+uuid4().hex[:8])
    folder.mkdir()
    path = folder/"pair.json"
    controls = poses(bank.names)
    report = paired(folder, study, digest, delivery, expected, probe, exe, bank, model, controls, "preview")
    report.update(cycle=LENGTH, apex=HALF+1, endpoints={})
    for k, name in enumerate(bank.names, LENGTH+1):
        item = bank.entries[name]
        root = project/"data"/"pyrrha"/"bakes"/item["snapshot"]
        meta = json.loads((root/"snapshot.json").read_bytes())
        batch = json.loads(checked(root/"textures"/"batch.json", item["maps"]["batch"]))
        require(meta["frames"] == [item["frame"]] and
                batch["report"]["snapshotSha256"] == (root/"snapshot.sha256").read_text().strip(),
                "Different endpoint snapshot")
        checked(root/"snapshot.json", batch["report"]["snapshotSha256"])
        require(len(meta["samples"]) == 1 and meta["texture"]["invertGreen"] is False,
                "Unexpected endpoint conventions")
        folder_name = batch["poses"][0]["directory"]
        normal = root/"textures"/folder_name/"normal.png"
        checked(normal, item["maps"]["normal"])
        report["endpoints"][name] = dict(frame=k, normal=relative(project, normal),
            normalSha256=item["maps"]["normal"], snapshot=item["snapshot"],
            metadata=batch["report"]["snapshotSha256"], sample=meta["samples"][0]["sha256"])
    token = write(path, report)
    _, _, doc, textures, _ = load_pair(path, token, partial, "preview", controls)
    verify_cycle(doc, textures)
    frames = doc["rows"][:LENGTH]
    print("adjusted", sum(f["geometry"]["status"] == "adjusted" for f in frames),
          "largest correction", max(f["geometry"]["correction"]["peakMm"] for f in frames))
    print(folder.name, token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("study", "digest", "delivery", "expected", "probe", "exe"):
        parser.add_argument(name, type=str if name in ("digest", "expected") else Path)
    parser.add_argument("--partial", action="store_true")
    run(**vars(parser.parse_args()))
