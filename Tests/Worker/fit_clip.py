"""Exercise contiguous native fit packages in a disposable project."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import uuid

from bake_contract import call, digest, generate, sealed, temporary
from fit_worker import invoke as single


def invoke(args, body=None, status=0):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode("ascii")
    proc = subprocess.run(args, input=raw, capture_output=True, timeout=35)
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    assert proc.returncode == status and events, (args, proc.returncode, proc.stdout, proc.stderr)
    last = events[-1]
    assert last["phase"] == ("complete", "failed", "cancelled")[status], events
    if status == 0:
        timeline = list(range(last["firstFrame"], last["lastFrame"]+1))
        assert [v["phase"] for v in events] == (["checking", "targets"]+["fitting"]*(1+len(timeline))
                +["comparing" if args[1] == "verify-clip" else "publishing", "complete"])
        assert 1 <= events[2]["workers"] <= min(len(timeline), 4)
        assert [v["completed"] for v in events[2:-2]] == list(range(len(timeline)+1))
        assert [v["frame"] for v in events[3:-2]] == timeline
        assert all(v["total"] == len(timeline) for v in events[2:-2])
        rejected = [v["frame"] for v in events[3:-2] if not v["accepted"]]
        assert last["firstRejectedFrame"] == (rejected[0] if rejected else None)
        assert last["accepted"] == (not rejected)
    elif status == 1:
        assert last["message"]
    return last


def check(exe, core, project):
    folder, expected = generate(core, project)
    base = project/"data"/"pyrrha"
    dest = base/"fitClips"
    request = dict(schemaVersion=1, firstFrame=-1, lastFrame=1, refinement="none",
                   clearanceMm=1., budgetMm=80., maximumP95Mm=5., locked=[])

    def task(path=folder, stamp=expected):
        return [exe, "fit-clip", "--input", str(path/"snapshot.json"),
                "--expect", stamp, "--id", uuid.uuid4().hex]

    def create(args, params):
        result = invoke(args, params)
        key = args[-1]
        directory = dest/key
        raw = (directory/"clip.json").read_bytes()
        stamp = digest(raw)
        doc = json.loads(raw)
        assert result["manifestSha256"] == stamp
        assert (directory/"clip.sha256").read_bytes() == (stamp+"\n").encode()
        assert result["id"] == doc["id"] == key and not result["verified"]
        assert doc["snapshotSha256"] == result["snapshotSha256"] == args[5]
        assert doc["request"] == params and doc["accepted"] == result["accepted"]
        assert doc["firstRejectedFrame"] == result["firstRejectedFrame"]
        assert doc["format"] == "pyrrha.fitClip" and doc["version"] == 1
        assert doc["sampling"] == "independent-integer-frames"
        times = list(range(params["firstFrame"], params["lastFrame"]+1))
        assert [v["frame"] for v in doc["frames"]] == times
        if result["accepted"]:
            assert doc["bytesPerFrame"] == 48
            assert (directory/"points.bin").stat().st_size == 48*len(times)
            assert (directory/"original.bin").stat().st_size == 48*len(times)
        else:
            assert not doc["bytesPerFrame"] and not list(directory.glob("*.bin"))
        verify = [exe, "verify-clip", *args[2:], "--manifest", stamp]
        assert invoke(verify) == dict(result, verified=True)
        for i, row in enumerate(doc["frames"]):
            one = dict(params, frame=row["frame"])
            del one["firstFrame"], one["lastFrame"]
            if one["refinement"] == "none":
                del one["refinement"]
            else:
                one["schemaVersion"] = 2
            key = uuid.uuid4().hex
            event = single([exe, "fit", *args[2:-1], key], one)
            old = base/"fits"/key
            match = json.loads((old/"fit.json").read_bytes())
            assert event["accepted"] == row["accepted"]
            for field in ("targets", "report"):
                assert match[field] == row[field]
            for field in ("source", "receiver", "method", "fps", "denominator", "snapshotId"):
                assert match[field] == doc[field]
            if doc["accepted"]:
                for name, field in (("points.bin", "fittedSha256"), ("original.bin", "originalSha256")):
                    block = (directory/name).read_bytes()[48*i:48*(i+1)]
                    assert block == (old/name).read_bytes() and digest(block) == row[field]
        return directory, doc, verify

    args = task()
    out, doc, verify = create(args, request)
    assert doc["accepted"] and doc["frames"][0]["fittedSha256"] == doc["frames"][0]["originalSha256"]
    invoke(args, request, 1)
    invoke(verify[:-1]+["0"*64], status=1)
    invoke(task(stamp="0"*64), request, 1)
    invoke(task()[:-1]+["../bad"], request, 1)
    invoke(task(), b'{"schemaVersion":1,"schemaVersion":1}', 1)
    for invalid in (dict(firstFrame=0.5), dict(lastFrame=True), dict(firstFrame=2),
                    dict(lastFrame=2), dict(lastFrame=4095), dict(firstFrame=-2147483648, lastFrame=2147483647),
                    dict(schemaVersion=2), dict(refinement="other"), dict(locked=[0, 0]), dict(locked=[4]),
                    dict(frame=0), dict(budgetMm=0), dict(clearanceMm=1001.), dict(maximumP95Mm="5")):
        invoke(task(), dict(request, **invalid), 1)
    pending = task()
    stop = folder/("cancel-fit-"+pending[-1]+".request")
    stop.touch()
    invoke(pending, request, 2)
    stop.unlink()
    occupied = dest/(".partial-"+pending[-1])
    occupied.mkdir()
    token = occupied/"points.bin"
    token.write_bytes(b"pre-existing")
    invoke(pending, request, 1)
    assert token.read_bytes() == b"pre-existing"
    token.unlink()
    occupied.rmdir()
    with (folder/"poses.bin").open("r+b"):
        invoke(task(), request, 1)
    assert list(dest.iterdir()) == [out]

    fine = dict(request, refinement="bind-area")
    create(task(), dict(fine, firstFrame=0))
    create(task(), dict(fine, firstFrame=1))
    rejected, diag, revoke = create(task(), dict(fine, locked=[0, 1, 2, 3]))
    assert diag["firstRejectedFrame"] == 0
    assert [r["accepted"] for r in diag["frames"]] == [True, False, False]
    (rejected/"points.bin").write_bytes(b"")
    invoke(revoke, status=1)
    (rejected/"points.bin").unlink()
    assert invoke(revoke)["verified"]

    for path in [out/"points.bin", out/"original.bin", out/"clip.sha256", out/"clip.json",
                 folder/"poses.bin", project/"cache"/"pyrrha"/"contract"/"input"/"samples.bin"]:
        raw = path.read_bytes()
        for bad in (raw[:-1], raw+b"x", raw[:-1]+bytes([raw[-1]^1])):
            path.write_bytes(bad)
            invoke(verify, status=1)
        path.write_bytes(raw)
    path = out/"points.bin"
    raw = path.read_bytes()
    path.write_bytes(raw[-48:]+raw[:-48])
    invoke(verify, status=1)
    path.write_bytes(raw)

    manifest = out/"clip.json"
    original = manifest.read_bytes()
    for update in ("frame", "request", "method", "report", "digest", "source", "accepted"):
        bad = deepcopy(doc)
        row = bad["frames"][1]
        if update == "frame":
            row["frame"] = 1
        elif update == "request":
            bad["request"]["locked"] = [4]
        elif update == "method":
            bad["method"]["algorithm"] = "unknown"
        elif update == "report":
            row["report"]["before"]["p95Mm"] = 999.
        elif update == "digest":
            row["fittedSha256"] = "0"*64
        elif update == "source":
            bad["source"]["clothId"] = "other"
        else:
            bad["accepted"] = False
        payload = (json.dumps(bad, sort_keys=True, separators=(",", ":"))+"\n").encode()
        manifest.write_bytes(payload)
        (out/"clip.sha256").write_bytes((digest(payload)+"\n").encode())
        invoke(verify[:-1]+[digest(payload)], status=1)
    manifest.write_bytes(original)
    (out/"clip.sha256").write_bytes((digest(original)+"\n").encode())
    assert invoke(verify)["verified"]

    key = uuid.uuid4().hex
    targets = folder.parent/key
    stamp = call(core, "targets", project, key)
    _, sample, _ = create(task(targets, stamp), dict(fine, maximumP95Mm=25))
    for i, entry in enumerate(sample["frames"]):
        assert [v["id"] for v in entry["targets"]] == ["floor", "roof"]
        assert [v["step"] for v in entry["targets"]] == [i*4, i*4]
    before = set(dest.iterdir())
    err = invoke(task(targets, stamp), dict(request, clearanceMm=7.), 1)
    assert "frame 1" in err["message"]
    meta = json.loads((folder/"snapshot.json").read_bytes())
    meta["frames"].pop(1)
    meta["samples"].pop(1)
    stream = folder/"poses.bin"
    raw = stream.read_bytes()
    n = meta["sampleBytes"]
    stream.write_bytes(raw[:n]+raw[2*n:])
    sealed(folder, meta)
    err = invoke(task(stamp=digest((folder/"snapshot.json").read_bytes())), request, 1)
    assert "Frame 0" in err["message"], err
    assert set(dest.iterdir()) == before and not list(dest.glob(".partial-*"))


if __name__ == "__main__":
    with temporary(sys.argv[3]) as directory:
        check(sys.argv[1], sys.argv[2], Path(directory))
