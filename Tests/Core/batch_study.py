"""Measure end-to-end delivery of a new experimental snapshot on Windows.

Requires psutil for process measurements. Does not replace any delivery.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

import psutil


def invoke(exe, source, command, *extra):
    start = perf_counter()
    samples = []
    with subprocess.Popen([str(exe), command, "--input", str(source), *extra],
                          stdout=subprocess.PIPE) as job:
        proc = psutil.Process(job.pid)
        peak = 0
        for line in job.stdout:
            reply = json.loads(line)
            try:
                peak = max(peak, proc.memory_info().peak_wset)
            except psutil.NoSuchProcess:
                pass
            if reply["phase"] != "complete":
                samples.append(dict(reply, seconds=perf_counter()-start))
        assert job.wait() == 0 and reply["phase"] == "complete", samples[-1:]
    detail = {"seconds": perf_counter()-start, "peakWorkingSet": peak, "steps": samples}
    return reply, detail


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def run(exe, folder, reference):
    source = folder / "snapshot.json"
    output = folder / "textures"
    original = {p.name: file_hash(p) for p in folder.iterdir() if p.is_file()}
    check, first = invoke(exe, source, "inspect")
    assert original["snapshot.json"] == check["report"]["snapshotSha256"]
    assert not output.exists()
    saved, second = invoke(exe, source, "render", "--expect", original["snapshot.json"],
                           "--review", check["reviewSha256"])
    checked, third = invoke(exe, source, "verify", "--expect", original["snapshot.json"],
                            "--batch", saved["batchSha256"])
    assert checked == saved
    assert saved["report"] == check["report"]
    assert all(file_hash(folder / name) == digest for name, digest in original.items())
    assert file_hash(output / "batch.json") == saved["batchSha256"]
    doc = json.loads((output / "batch.json").read_bytes())
    report = doc["report"]
    assert report == checked["report"]
    assert [p["frame"] for p in doc["poses"]] == report["capture"]["frames"]
    byte_count = sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
    counts = {key: 0 for key in ("covered", "nonPositiveZ", "beyondThreshold", "opposedNormals")}
    for item, measured in zip(doc["poses"], report["samples"]):
        path = output / item["directory"]
        assert path.name == "frame-{}".format(item["frame"])
        assert item["sha256"] == file_hash(path / "pose.json")
        pose = json.loads((path / "pose.json").read_bytes())
        assert measured["stats"] == pose["stats"]
        for key in counts:
            counts[key] += pose["stats"][key]
        for key in ("normal", "risk", "deviation"):
            assert file_hash(path / pose[key]["path"]) == pose[key]["sha256"]
    if reference:
        for p in reference.iterdir():
            assert file_hash(p) == file_hash(output / "frame-60" / p.name), p.name
    return {"inspect": first, "render": second, "verify": third, "bytes": byte_count,
            "review": checked["reviewSha256"], "batch": checked["batchSha256"], "totals": counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("snapshot_folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as stream:
        study = run(args.exe, args.snapshot_folder, args.reference)
        json.dump(study, stream, indent=2)
    print(study["totals"], study["bytes"], study["batch"])
    for name in ("inspect", "render", "verify"):
        print(name, round(study[name]["seconds"], 3), study[name]["peakWorkingSet"])
