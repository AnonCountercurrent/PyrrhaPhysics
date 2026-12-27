"""Read-only motion review fixtures. No Maya, CUDA or third-party modules."""
from pathlib import Path
import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile

worker, project = sys.argv[1:]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture(root, steps, start=-5, count=32):
    out = root / "output"
    out.mkdir(exist_ok=True)
    frames = []
    digest = hashlib.sha256()
    with (out / "positions.bin").open("wb") as stream:
        for x, y in steps:
            row = struct.pack("<3f", 0, x, 0) * 2 + struct.pack("<3f", y, 0, 0) * (count - 2)
            frames.append(sha(row))
            digest.update(row)
            stream.write(row)
    positions = dict(path="output/positions.bin", type="float32",
                     shape=[len(frames), count, 3], bytes=len(frames)*count*12)
    doc = dict(schemaVersion=1, jobId="case", clothId="cloth", backend="diagnostic.offset",
               workerVersion="1", toolVersion="1", backendVersion="1", units="m", space="world",
               byteOrder="little", upAxis="Y", fps=25, vertexCount=count, startFrame=start,
               endFrame=start+len(frames)-1, inputHash="2"*64, topologyHash="a"*64,
               frameHashes=frames, positions=positions, outputHash=digest.hexdigest())
    raw = json.dumps(doc).encode()
    (root / "result.json").write_bytes(raw)
    return dict(schemaVersion=1, startFrame=start, endFrame=doc["endFrame"],
                clothId="cloth", manifestSha256=sha(raw), outputHash=doc["outputHash"])


def call(folder, req, expected=0, repeat=False, cancel=None, **fields):
    payload = json.dumps(dict(req, **fields))
    if repeat:
        payload = payload[:-1]+', "schemaVersion":1}'
    args = [worker, "motion", "--input", str(folder / "result.json")]
    if cancel:
        args += ["--cancel-file", str(cancel)]
    p = subprocess.run(args, input=payload.encode(), capture_output=True, timeout=20)
    logs = [json.loads(line) for line in p.stdout.splitlines()]
    assert p.returncode == expected and logs, (p.returncode, p.stdout, p.stderr)
    assert logs[-1]["phase"] == ["complete", "failed", "cancelled"][expected], logs
    assert all(i["phase"] in ("verifying", "analyzing") for i in logs[:-1])
    if expected:
        assert "whole" not in logs[-1]
        return
    assert logs[0]["phase"] == "verifying" and logs[1]["frame"] == fields.get("startFrame", req["startFrame"])
    assert logs[-2]["frame"] == fields.get("endFrame", req["endFrame"])
    return logs[-1]


def test(root):
    # The two coincident events have equal maxima. Prefer the earliest
    # transition, and the lower vertex within a frame.
    req = fixture(root, [(0, 0)]*15+[(1/256, 0)]*15+[(0, 0)]*26)
    stream = root / "output/positions.bin"
    before = stream.read_bytes()
    identities = {p: sha(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    report = call(root, req, vertices=[7, 3, 4])
    w = report["whole"]
    assert w["windows"] == 44 and w["passed"] == 20
    assert w["passingEnds"] == [[7, 9], [22, 24], [37, 50]] and w["twoWindows"]
    assert w["firstPass"] == 7 and w["firstReturn"] == 10
    assert w["worst"] == dict(frame=10, vertex=0, mm=3.90625, mmPerSecond=97.65625)
    assert w["lastOverPeak"]["frame"] == 25
    d = w["fromFirst"]
    assert d["reference"] == -5 and d["p95Frame"] == 10 and d["endP95Mm"] == 0.
    assert math.isclose(d["maxP95Mm"], .45*3.90625)
    assert d["peak"] == d["rise"] == dict(frame=10, vertex=0, mm=3.90625)
    assert d["drop"] is None
    # The hold is stationary but has moved relative to the first published pose.
    quiet = call(root,req,startFrame=11,endFrame=24,vertices=[1])["selection"]
    assert quiet["tail"]["passed"] and quiet["fromFirst"]["p95Frame"] == 11
    assert quiet["fromFirst"]["peak"]==dict(frame=11,vertex=1,mm=3.90625)
    assert quiet["fromFirst"]["endP95Mm"]==3.90625
    sub = report["selection"]
    assert sub["vertices"] == 3 and sub["passingEnds"] == [[7, 50]]
    assert sub["firstReturn"] is None and sub["lastOverPeak"] is None
    assert sub["worst"]["vertex"] == 3 and sub["worst"]["frame"] == -4
    assert sub["fromFirst"]["peak"]==dict(frame=-5,vertex=3,mm=0)
    assert sub["fromFirst"]["rise"] is None and sub["fromFirst"]["drop"] is None
    sample = call(root, req, startFrame=9, endFrame=10, intervals=1)
    assert sample["selection"] is None
    assert math.isclose(sample["whole"]["tail"]["stepP95Mm"], 0.45*3.90625)
    assert not sample["whole"]["tail"]["passed"]
    assert call(root, req, startFrame=8, endFrame=10, intervals=2,
                vertices=[1], peakMm=3.90625, stepP95Mm=3.90625,
                driftP95Mm=3.90625)["selection"]["tail"]["passed"]
    assert not call(root, req, endFrame=9)["whole"]["twoWindows"]
    for changes in [dict(vertices=v) for v in ([], [-1], [32], [1, 1], [True], [3.0], [[3]])] + [
            dict(stepP95Mm=-1), dict(peakMm=0), dict(driftP95Mm="1"), dict(startFrame=-6),
            dict(endFrame=51), dict(endFrame=6), dict(startFrame=45), dict(intervals=0),
            dict(intervals=2**63), dict(startFrame=-2**40), dict(outputHash="0"*64),
            dict(manifestSha256="a"*64), dict(clothId="other"), dict(unknown=1),
            dict(schemaVersion=2), dict(repeat=True)]:
        call(root, req, 1, **changes)
    cancel = root.parent / "stop"
    cancel.touch()
    call(root, req, 2, cancel=cancel)
    cancel.unlink()
    assert identities == {p: sha(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
    for raw in (before[:-1], before+b"x", b"z"+before[1:]):
        stream.write_bytes(raw)
        call(root, req, 1, startFrame=22, vertices=[31])
    stream.unlink()
    call(root, req, 1)

    drift = fixture(root, ((i*0.0001, i*0.0001) for i in range(22)))
    d = call(root, drift)["whole"]["tail"]
    assert d["stepP95Mm"] < .101 and d["driftP95Mm"] > 1.19 and not d["passed"]
    many = fixture(root, (((i//2 % 2)*.01, 0) for i in range(300)))
    r = call(root, many, intervals=1)["whole"]
    assert r["runs"] == 150 and len(r["passingEnds"]) == 64 and r["firstPass"] == -4
    assert r["passingEnds"][-1] == [294, 294] and not r["twoWindows"]
    for start in (-2**31, 2**31-13):
        edge = fixture(root, [(0, 0)]*13, start)
        assert call(root, edge)["whole"]["passingEnds"] == [[start+12, start+12]]
    bad = fixture(root, [(0, float("nan"))]*13)
    call(root, bad, 1)

    # 128 * 44000 * 12 > 64 MiB. Force the outgoing-frame reread.
    large = fixture(root, [(0, 0)] + [(.000125, 0)]*129, count=44000)
    r = call(root, large, vertices=[0], intervals=128)["selection"]
    assert r["passed"] == 2 and r["tail"]["driftP95Mm"] == 0
    assert math.isclose(r["worst"]["mm"], .125, rel_tol=1e-6)
    with subprocess.Popen([worker, "motion", "--input", str(root / "result.json"),
                           "--cancel-file", str(cancel)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        proc.stdin.write(json.dumps(large).encode())
        proc.stdin.close()
        assert json.loads(proc.stdout.readline())["phase"] == "verifying"
        cancel.touch()
        assert proc.wait(timeout=10) == 2
        assert json.loads(proc.stdout.readlines()[-1]) == {"phase": "cancelled"}


if __name__ == "__main__":
    base = Path(project) / "data" if project else None
    if base:
        base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="运动 review ", dir=str(base) if base else None) as temp:
        folder = Path(temp) / "case"
        folder.mkdir()
        test(folder)
