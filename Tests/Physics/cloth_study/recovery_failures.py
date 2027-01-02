"""Negative checks on copies of one research checkpoint. No CUDA launch."""
import argparse
import csv
import json
from pathlib import Path
import shutil

from anchor_recovery import verified


def corrupt(path):
    with path.open("r+b") as f:
        first = f.read(1)
        if not first:
            raise ValueError("Expected a nonempty file")
        f.seek(0)
        f.write(bytes([first[0] ^ 1]))


def negatives(prior, root):
    settings = json.loads((prior/"checkpoint.json").read_bytes())["settings"]
    if len((prior/"anchor.state").read_text().splitlines()) < 2:
        raise ValueError("Use a populated checkpoint")
    root.mkdir(parents=True)
    cases = ("valid", "missing", "anchor", "body", "step", "friction", "sample", "prefix",
                  "topology", "version", "old", "backend", "world", "interrupted")
    memory = "prediction_v." + str(settings["step"])
    if any((prior/"trace/engine").rglob(memory)):
        cases += ("velocity", "missing_velocity")
    for label in cases:
        copy = root/label/"saved"
        work = root/label/"work"
        copy.mkdir(parents=True)
        work.mkdir()
        doc = json.loads(json.dumps(settings))
        for name in ("anchor.state", "checkpoint.json", "prefix.bin"):
            if (name == "anchor.state" and label in ("missing", "old")
                    or name == "checkpoint.json" and label in ("old", "interrupted")):
                continue
            shutil.copyfile(prior/name, copy/name)
        engine = copy/"trace/engine"
        shutil.copytree(prior/"trace/engine", engine)
        if label == "anchor":
            p = copy/"anchor.state"
            lines = p.read_text().splitlines()
            parts = lines[1].split()
            parts[-1] = str(float(parts[-1])+1.e-9)
            lines[1] = " ".join(parts)
            p.write_text("\n".join(lines)+"\n")
        elif label == "body":
            doc["bodies"][1] = "another-body"
        elif label == "step":
            doc["step"] += 1
        elif label == "friction":
            doc["request"] = "different-contact-settings"
        elif label == "sample":
            doc["samples"]["samples.bin"] = "changed-input-positions"
        elif label == "prefix":
            corrupt(copy/"prefix.bin")
        elif label == "topology":
            doc["samples"]["triangles.bin"] = "changed-incidence"
        elif label == "version":
            doc["version"] = "unknown"
        elif label == "backend":
            doc["modules"]["uipc_backend_cuda.dll"] = "different-build"
        elif label == "velocity":
            corrupt(next(engine.rglob(memory)))
        elif label == "missing_velocity":
            next(engine.rglob(memory)).unlink()
        elif label == "world":
            corrupt(next(f for f in sorted((engine/"dump").rglob("*")) if f.is_file() and f.stat().st_size))
        try:
            verified(doc, work, copy)
        except (ValueError, FileNotFoundError) as err:
            if label == "valid" or list(work.iterdir()):
                raise
            yield dict(case=label, copied=0, verdict=type(err).__name__)
        else:
            if label != "valid":
                raise AssertionError("Unexpected checkpoint acceptance")
            yield dict(case=label, copied=1, verdict="pass")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prior", type=Path)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    samples = list(negatives(opt.prior, opt.output))
    with (opt.output/"tests.csv").open("x", newline="") as f:
        w = csv.DictWriter(f, list(samples[0]))
        w.writeheader()
        w.writerows(samples)
