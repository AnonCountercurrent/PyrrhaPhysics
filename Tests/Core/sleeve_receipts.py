"""Collect independently published static receipts for the motion study."""
import argparse
import json
from pathlib import Path
import subprocess
from time import perf_counter
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_selection import write
from sleeve_target import sha


TESTS = (24, 39, 55, 63, 72, 143)


def call(args, options=None):
    raw = json.dumps(options).encode("ascii") if options else b""
    start = perf_counter()
    result = subprocess.run([str(arg) for arg in args], input=raw, capture_output=True, timeout=200)
    elapsed = perf_counter()-start
    final = json.loads(result.stdout.splitlines()[-1])
    require(not result.returncode and final["phase"] == "complete", str(final))
    return final, elapsed


def run(exe, path, digest):
    clip = json.loads(checked(path, digest))
    project = path.resolve().parents[3]
    snapshot = project/"data"/"pyrrha"/"bakes"/clip["snapshot"]/"snapshot.json"
    spec = json.loads(checked(snapshot, clip["sha256"]))
    require(clip["frames"] == spec["frames"] == list(range(24, 144)) and
            clip["cache"] == spec["source"]["jobId"], "Wrong clip")
    rows = []
    for frame in TESTS:
        key = uuid4().hex
        request = dict(schemaVersion=2, frame=frame, refinement="bind-area", clearanceMm=1.,
                       budgetMm=120., maximumP95Mm=5., locked=[])
        args = ["--input", snapshot, "--expect", clip["sha256"], "--id", key]
        receipt, elapsed = call([exe, "fit", *args], request)
        stamp = receipt["manifestSha256"]
        reply, replay = call([exe, "verify", *args, "--manifest", stamp])
        require(reply == dict(receipt, verified=True), "Replay mismatch")
        directory = project/"data"/"pyrrha"/"fits"/key
        doc = json.loads(checked(directory/"fit.json", stamp))
        require(doc["request"] == request and doc["snapshotSha256"] == clip["sha256"] and
                doc["source"] == spec["source"] and doc["receiver"] == spec["receiver"] and
                doc["id"] == key and doc["accepted"] == receipt["accepted"], "Different input")
        print(frame, doc["accepted"], round(doc["report"]["after"]["p95Mm"], 5),
              round(elapsed, 3), round(replay, 3), flush=True)
        rows.append(dict(id=key, frame=frame, stamp=stamp, fitSeconds=elapsed, verifySeconds=replay))
    dest = project/"data"/("sleeve-receipts-"+uuid4().hex[:8])
    dest.mkdir()
    result = dict(version=1, clipSha256=digest, workerSha256=sha(exe.read_bytes()), rows=rows)
    print(dest.name, write(dest/"receipts.json", result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    run(**vars(parser.parse_args()))
