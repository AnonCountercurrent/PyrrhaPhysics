"""Benchmark a continuous receipt and compare every frame against the independent study."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
from time import perf_counter
from uuid import uuid4

from sleeve_catalog import require
from sleeve_clip import Clip, TIMES
from sleeve_kinematics import checked
from sleeve_selection import write
from sleeve_target import relative, sha


class Memory(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong),
                ("peak", ctypes.c_size_t), ("working_set", ctypes.c_size_t),
                ("other", ctypes.c_size_t * 6)]


def measure(args, log, request=None):
    start = perf_counter()
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        if request:
            proc.stdin.write(json.dumps(request).encode("ascii"))
        proc.stdin.close()
        events = []
        for line in proc.stdout:
            row = dict(json.loads(line), seconds=perf_counter()-start)
            events.append(row)
            print(json.dumps(row), file=log, flush=True)
        status = proc.wait(timeout=30)
        elapsed = perf_counter()-start
        info = Memory()
        info.cb = ctypes.sizeof(info)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(proc._handle)),
                                                       ctypes.byref(info), info.cb):
            raise ctypes.WinError()
    require(status == 0 and events[-1]["phase"] == "complete", str(events[-1:]))
    sequence = [v for v in events if v["phase"] == "fitting"]
    require([v.get("frame") for v in sequence] == [None]+TIMES and
            [v["completed"] for v in sequence] == list(range(len(TIMES)+1)), "Missing progress")
    result = events[-1].copy()
    result.pop("seconds")
    return result, dict(seconds=elapsed, peakBytes=info.peak, workers=sequence[0]["workers"],
                        setup=sequence[0]["seconds"], fit=sequence[-1]["seconds"]-sequence[0]["seconds"])


def compare(folder, receipt, clip, study):
    path = clip.project/study["fitted"]
    old = json.loads(checked(path, study["fitSha256"]))
    doc = json.loads(checked(folder/"clip.json", receipt["manifestSha256"]))
    meta = clip.snapshot.meta
    require(doc["accepted"] and doc["source"] == meta["source"] and doc["receiver"] == meta["receiver"]
            and doc["method"] == clip.contract["training"]["common"]["method"] and
            doc["snapshotSha256"] == old["snapshotSha256"] == clip.source["sha256"] and
            [v["frame"] for v in doc["frames"]] == [v["frame"] for v in old["frames"]] == TIMES,
            "Different motion or method")
    with (folder/"original.bin").open("rb") as before, (folder/"points.bin").open("rb") as after:
        for row, reference in zip(doc["frames"], old["frames"]):
            frame = row["frame"]
            x, _, y, _ = clip.truth(frame)
            base = before.read(doc["bytesPerFrame"])
            fit = after.read(doc["bytesPerFrame"])
            require(sha(base) == row["originalSha256"] and base == y.astype("<f4").tobytes() and
                    sha(fit) == row["fittedSha256"] and fit == (path.parent/(str(frame)+".f32")).read_bytes()
                    and sha(x.astype("<f4").tobytes()) == row["sourceSha256"], "Positions differ "+str(frame))
            report, target = row["report"], row["targets"][0]
            require(row["accepted"] and target["step"] == reference["step"] == frame*8 and
                    target["targetSha256"] == sha(clip.body[frame*8].tobytes()) and
                    report["after"]["p95Mm"] == reference["p95Mm"] and
                    report["after"]["maximumMm"] == reference["maxMm"] and
                    report["final"]["self"]["mm"] == reference["selfMm"] and
                    report["final"]["targets"][0]["mm"] == reference["bodyMm"], "Metrics differ "+str(frame))
        require(not before.read(1) and not after.read(1), "Trailing samples")


def compare_motion(project, folder, receipt, study_hash, reference):
    path = Path(reference[0]).resolve()
    previous = json.loads(checked(path, reference[1]))
    require(previous["completed"] and path.parents[2] == project, "Unverified reference")
    old = json.loads(checked(project/previous["validation"], previous["validationSha256"]))
    require(old["studySha256"] == study_hash, "Different temporal study")
    trial = project/previous["fine"]
    fine = json.loads(checked(trial, previous["fineSha256"]))
    require(fine["accepted"] and fine["id"] == old["proof"]["id"] and fine["substeps"] == 8,
            "Wrong projection study")
    doc = json.loads(checked(folder/"clip.json", receipt["manifestSha256"]))
    require(doc["version"] == 2 and doc["trajectory"]["substeps"] == 8 and
            len(doc["intervals"]) == len(fine["intervals"]) == 8*(len(TIMES)-1), "Incomplete intervals")
    points = checked(trial.with_name("samples.f32"), previous["pointsSha256"])
    n = doc["bytesPerFrame"]
    require(len(points) == n*(1+len(doc["intervals"])), "Wrong sample count")
    with (folder/"points.bin").open("rb") as keys, (folder/"substeps.bin").open("rb") as extra:
        require(keys.read(n) == points[:n], "First key differs")
        for k, (entry, test) in enumerate(zip(doc["intervals"], fine["intervals"]), 1):
            sample = (keys if k%8 == 0 else extra).read(n)
            require(entry["index"] == k and all(entry[f] == test[f] for f in ("frame", "step", "substep"))
                    and entry["targetSha256"] == [test["targetSha256"]]
                    and entry["originalSha256"] == test["baseSha256"] and sample == points[k*n:(k+1)*n]
                    and entry["fittedSha256"] == test["repaired"]["sha256"] == sha(sample)
                    and entry["correctionMm"] == test["repaired"]["mm"]
                    and entry["vertex"] == test["repaired"]["vertex"]
                    and entry["passes"] == test.get("adjust", {}).get("passes", 0)
                    and entry["changed"] == test.get("adjust", {}).get("changed", 0), "Mismatch at "+str(k))
            for name, before in (("linear", "linear"), ("checked", "repaired")):
                record, prior = entry[name], test[before]
                require(record["selfLowerMm"] == prior["self"]["lowerMm"] and
                        record["targetLowerMm"] == [prior["body"]["lowerMm"]] and
                        record["minimumAreaRatio"] == prior["self"]["area"], "Wrong bounds at "+str(k))
        require(not keys.read(1) and not extra.read(1), "Trailing data")
    rows = doc["intervals"]
    return dict(reference=relative(project, path), referenceSha256=reference[1], compared=len(rows)+1,
                pointsSha256=previous["pointsSha256"], changed=sum(v["changed"] > 0 for v in rows),
                peakCorrectionMm=max(v["correctionMm"] for v in rows),
                minBodyMm=min(v["checked"]["targetLowerMm"][0] for v in rows),
                minSelfMm=min(v["checked"]["selfLowerMm"] for v in rows))


def run(exe, path, digest, motion=None):
    study = json.loads(checked(path, digest))
    project = path.resolve().parents[2]
    clip = Clip(project/study["clip"], study["clipSha256"], project/study["freeze"], study["freezeSha256"])
    require(project == clip.project and study["complete"], "Wrong motion study")
    snapshot = project/"data"/"pyrrha"/"bakes"/clip.source["snapshot"]/"snapshot.json"
    task = uuid4().hex
    request = dict(schemaVersion=1, firstFrame=TIMES[0], lastFrame=TIMES[-1], refinement="bind-area",
                   clearanceMm=1., budgetMm=120., maximumP95Mm=5., locked=[])
    args = ["--input", snapshot, "--expect", clip.source["sha256"], "--id", task]
    if motion:
        request.update(schemaVersion=2, maxCorrectionMm=1.5)
    dest = project/"data"/(("sleeve-path-" if motion else "sleeve-clip-")+uuid4().hex[:8])
    dest.mkdir()
    stamp = sha(exe.read_bytes())
    print(dest.name, task, flush=True)
    with (dest/"events.jsonl").open("x", encoding="utf8") as log:
        receipt, first = measure([exe, "fit-clip", *args], log, request)
        print(receipt, first, flush=True)
        require(receipt["accepted"] and not receipt["verified"], "Expected a usable clip")
        proof, second = measure([exe, "verify-clip", *args, "--manifest", receipt["manifestSha256"]], log)
    require(proof == dict(receipt, verified=True) and sha(exe.read_bytes()) == stamp, "Replay mismatch")
    folder = project/"data"/"pyrrha"/"fitClips"/task
    start = perf_counter()
    compare(folder, receipt, clip, study)
    report = dict(version=1, study=relative(project, path), studySha256=digest, workerSha256=stamp,
                  package=relative(project, folder), request=request, proof=proof, publish=first, verify=second,
                  comparisonSeconds=perf_counter()-start, compared=len(TIMES),
                  bytes={v.name:v.stat().st_size for v in folder.iterdir()})
    if motion:
        report["motion"] = compare_motion(project, folder, receipt, digest, motion)
        report["comparisonSeconds"] = perf_counter()-start
    print(second, report["bytes"])
    print(dest.name, write(dest/"validation.json", report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--motion", nargs=2, metavar=("CHECKED", "SHA256"))
    run(**vars(parser.parse_args()))
