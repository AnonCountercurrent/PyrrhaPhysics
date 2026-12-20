"""Continuous fit clips. Only disposable fixtures here, including deliberate edits."""
from pathlib import Path
import json
import subprocess
import sys
import uuid

from bake_contract import call, digest, generate, temporary
from fit_clip import invoke


def check(worker, producer, reader, project):
    root = project/"data"/"pyrrha"
    dest = root/"fitClips"
    request = dict(schemaVersion=2, firstFrame=-1, lastFrame=1, refinement="bind-area", locked=[],
                   clearanceMm=1., budgetMm=80., maximumP95Mm=25., maxCorrectionMm=1.5)

    def fixture(mode):
        key = uuid.uuid4().hex
        return root/"bakes"/key, call(producer, mode, project, key)

    def task(source):
        folder, stamp = source
        return [worker, "fit-clip", "--input", str(folder/"snapshot.json"), "--expect", stamp,
                "--id", uuid.uuid4().hex]

    def publish(source, params, steps):
        args = task(source)
        receipt = invoke(args, params)
        out = dest/args[-1]
        manifest = (out/"clip.json").read_bytes()
        stamp = digest(manifest)
        doc = json.loads(manifest)
        assert doc["id"] == args[-1] and stamp == receipt["manifestSha256"]
        verify = [worker, "verify-clip", *args[2:], "--manifest", stamp]
        assert invoke(verify) == dict(receipt, verified=True)
        probe = [reader, str(project), args[-1], stamp, str(steps)]
        call(*probe)
        assert doc["version"] == params["schemaVersion"] and doc["request"] == params
        inspect = [worker, "inspect-clip", "--project", str(project), "--id", args[-1],
                   "--manifest", stamp]
        if steps == 0:
            invoke(inspect, status=1)
            assert "intervals" not in doc and not (out/"substeps.bin").exists()
            return out, doc, verify, probe
        event = json.loads(call(*inspect))
        assert event["phase"] == "summary" and event["manifestSha256"] == stamp
        assert event["substeps"] == abs(steps)
        for key in ("id", "version", "snapshotId", "snapshotSha256", "source", "receiver",
                    "accepted", "firstRejectedFrame", "fps"):
            assert event[key] == doc[key]
        compact = params.copy()
        locked = compact.pop("locked")
        hashed = digest(json.dumps(locked, separators=(",", ":")).encode())
        assert event["request"] == dict(compact, lockedCount=len(locked), lockedSha256=hashed)
        stats = event["metrics"]
        worst = max(doc["frames"], key=lambda r:r["report"]["after"]["p95Mm"])
        assert stats["p95"] == dict(frame=worst["frame"], mm=worst["report"]["after"]["p95Mm"])
        assert doc["sampling"] == "checked-linear-substeps"
        assert doc["trajectory"]["substeps"] == abs(steps)
        assert doc["accepted"] == (steps > 0)
        rows = doc["intervals"]
        if steps < 0:
            assert rows is None and not list(out.glob("*.bin")) and "motion" not in stats
            return out, doc, verify, probe
        assert len(rows) == (params["lastFrame"]-params["firstFrame"])*steps
        motion = stats["motion"]
        assert motion["corrected"] == sum(row["changed"]>0 for row in rows)
        assert motion["selfLower"]["mm"] == min(row["checked"]["selfLowerMm"] for row in rows)
        targets = [v for row in rows for v in row["checked"]["targetLowerMm"]]
        if targets:
            assert motion["targetLower"]["mm"] == min(targets)
        else:
            assert motion["targetLower"] is None
        worst = max(rows, key=lambda r:r["correctionMm"])
        assert motion["correction"] == dict(mm=worst["correctionMm"], frame=worst["frame"],
                                           substep=worst["substep"], vertex=worst["vertex"])
        extra = out/"substeps.bin"
        assert extra.exists() == (steps > 1)
        stream = extra.read_bytes() if steps > 1 else b""
        keys = (out/"points.bin").read_bytes()
        assert len(stream) == (len(rows)-len(rows)//steps)*48
        for i, record in enumerate(rows):
            frame, substep = divmod(i, steps)
            assert (record["frame"], record["substep"]) == (frame+params["firstFrame"], substep+1)
            assert record["index"] == i+1 and record["step"] == i+1+(params["firstFrame"]+1)*steps
            assert len(record["targetSha256"]) == len(doc["frames"][0]["targets"])
            assert 0 <= record["correctionMm"] <= params["maxCorrectionMm"]
            result = record["checked"]
            assert min([result["selfLowerMm"]]+result["targetLowerMm"]) >= params["clearanceMm"]
            if substep+1 == steps:
                assert not record["passes"] and not record["changed"] and not record["correctionMm"]
                point = keys[48*(frame+1):48*(frame+2)]
                assert record["targetSha256"] == [v["targetSha256"] for v in doc["frames"][frame+1]["targets"]]
            else:
                assert 1 <= record["passes"] <= 384
                point = stream[(i-frame)*48:(i-frame+1)*48]
            assert record["fittedSha256"] == digest(point)
        return out, doc, verify, probe

    free = generate(producer, project)
    bodies = fixture("targets")
    press = fixture("approach")
    cross = fixture("cross")
    old = dict(request, schemaVersion=1)
    old.pop("maxCorrectionMm")
    for sample in (free, bodies, press):
        out, doc, verify, probe = publish(sample, request, 4)
        legacy, prior, _, _ = publish(sample, old, 0)
        assert doc["frames"] == prior["frames"]
        for part in ("points.bin", "original.bin"):
            assert (out/part).read_bytes() == (legacy/part).read_bytes()
    pulse = doc["intervals"][0]
    assert pulse["changed"] == 3 and .5 < pulse["correctionMm"] < .6
    assert 0 < pulse["linear"]["targetLowerMm"][0] < 1 <= pulse["checked"]["targetLowerMm"][0]
    publish(fixture("singleStep"), request, 1)
    publish(free, dict(request, refinement="none", firstFrame=0), 4)
    rejected, diag, revoke, _ = publish(free, dict(request, locked=[0, 1, 2, 3], maximumP95Mm=5.), -4)
    assert diag["firstRejectedFrame"] == 0
    (rejected/"substeps.bin").write_bytes(b"x")
    invoke(revoke, status=1)
    (rejected/"substeps.bin").unlink()
    publish(cross, old, 0)
    nonce = uuid.uuid4().hex
    marker = press[0]/("cancel-fit-"+nonce+".request")
    marker.touch()
    invoke(verify+["--request", nonce], status=2)
    assert invoke(verify+["--request", uuid.uuid4().hex])["verified"]
    assert marker.exists()
    invoke(verify+["--request", "../x"], status=1)
    invoke(task(press)+["--request", nonce], request, 1)
    invoke([worker, "inspect-clip", "--project", str(project), "--id", out.name,
            "--manifest", "a"*64], status=1)
    before = set(dest.iterdir())
    for source, changes in ((cross, {}), (press, dict(maxCorrectionMm=.1)), (press, dict(locked=[0]))):
        failure = invoke(task(source), dict(request, **changes), 1)
        assert "from frame -1, substep 1 of 4" in failure["message"], failure

    for invalid in (dict(schemaVersion=1), dict(firstFrame=1), dict(maxCorrectionMm=0),
                    dict(maxCorrectionMm=.00001), dict(maxCorrectionMm=1.51), dict(maxCorrectionMm=True),
                    dict(maxCorrectionMm="1.5"), dict(clearanceMm=.0009), dict(budgetMm=.0009),
                    dict(substeps=3), dict(schemaVersion=3)):
        invoke(task(bodies), dict(request, **invalid), 1)
    invoke(task(press), b'{"schemaVersion":2,"schemaVersion":2}', 1)
    key = task(press)
    cancel = press[0]/("cancel-fit-"+key[-1]+".request")
    cancel.touch()
    invoke(key, request, 2)
    cancel.unlink()
    assert set(dest.iterdir()) == before and not list(dest.glob(".partial-*"))

    # The file may change even after the index was opened.
    path = out/"substeps.bin"
    raw = path.read_bytes()
    with subprocess.Popen(probe+["wait"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        assert proc.stdout.readline().strip() == b"ready"
        path.write_bytes(raw[48:]+raw[:48])
        proc.communicate(input=b"changed\n", timeout=15)
        assert not proc.returncode
    for bad in (raw[:-1], raw+b"x", raw[48:]+raw[:48], bytes([raw[0]^1])+raw[1:]):
        path.write_bytes(bad)
        invoke(verify, status=1)
        call(*probe, reject=True)
    path.write_bytes(raw)
    for source in (press[0]/"poses.bin", project/"cache"/"pyrrha"/doc["source"]["jobId"]/"input"/"motion.bin"):
        data = source.read_bytes()
        source.write_bytes(data[:-1]+bytes([data[-1]^1]))
        invoke(verify, status=1)
        source.write_bytes(data)
    # Edit the existing canonical bytes so these tests exercise semantics,
    # independently of Python and C++ exponent formatting.
    index = out/"clip.json"
    payload = index.read_bytes()
    for prev, after in ((b'"version":2', b'"version":1'), (b'"substep":1', b'"substep":3'),
                        (b'"index":1,', b'"index":3,'), (b'"changed":3', b'"changed":9'),
                        (b'"maximumPasses":384', b'"maximumPasses":385'),
                        (b'"substeps":4', b'"substeps":128'),
                        (b'"targetLowerMm":[1.', b'"targetLowerMm":[0.'),
                        (doc["intervals"][3]["fittedSha256"].encode(), b'f'*64)):
        bad = payload.replace(prev, after, 1)
        assert bad != payload, prev
        index.write_bytes(bad)
        (out/"clip.sha256").write_bytes((digest(bad)+"\n").encode())
        invoke(verify[:-1]+[digest(bad)], status=1)
        call(*probe[:3], digest(bad), probe[-1], reject=True)
    # Even consistent forged point hashes require the independent solve.
    forged = bytes([raw[0]^1])+raw[1:]
    bad = payload.replace(digest(raw[:48]).encode(), digest(forged[:48]).encode(), 1)
    assert bad != payload
    path.write_bytes(forged)
    index.write_bytes(bad)
    (out/"clip.sha256").write_bytes((digest(bad)+"\n").encode())
    call(*probe[:3], digest(bad), probe[-1])
    err = invoke(verify[:-1]+[digest(bad)], status=1)
    assert "differs on replay" in err["message"], err
    path.write_bytes(raw)
    index.write_bytes(payload)
    (out/"clip.sha256").write_bytes((digest(payload)+"\n").encode())
    assert invoke(verify)["verified"]
    assert set(dest.iterdir()) == before


if __name__ == "__main__":
    with temporary(sys.argv[4]) as root:
        check(*sys.argv[1:4], Path(root))
