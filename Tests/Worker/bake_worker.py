"""Exercise checks, atomic batch delivery, cancellation and independent verification."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import uuid

from bake_contract import digest, generate, sealed, temporary


def invoke(args, code=0):
    proc = subprocess.run(args, capture_output=True, timeout=40)
    assert proc.returncode == code, (args, proc.returncode, proc.stderr)
    records = [json.loads(line) for line in proc.stdout.splitlines()]
    result = records[-1]
    assert result["phase"] == ("complete", "failed", "cancelled")[code], records[-2:]
    if code == 1:
        assert result["message"]
    return result, records[:-1]


def quiet(folder):
    assert not (folder / "textures").exists()
    assert not (folder / ".render.lock").exists()
    assert not list(folder.glob(".textures-*.partial"))


def options(exe, folder, mode, *extra):
    return [exe, mode, "--input", str(folder / "snapshot.json"), *extra]


def run(exe, core, project):
    folder, sha = generate(core, project)
    inspect = options(exe, folder, "inspect")
    initial = {p.name: digest(p.read_bytes()) for p in folder.iterdir()}
    checked, steps = invoke(inspect)
    assert initial == {p.name: digest(p.read_bytes()) for p in folder.iterdir()}
    assert checked == invoke(inspect)[0]
    report = checked["report"]
    assert report["snapshotSha256"] == sha
    assert [p["frame"] for p in steps if p["phase"] == "inspecting"] == [-1, 0, 1]
    assert report["capture"]["frames"] == [-1, 0, 1]
    assert report["mapping"]["covered"] == 1024
    assert report["mapping"]["cells"] == 2
    assert report["samples"][-1]["stats"]["beyondThreshold"] > 0
    assert report["samples"][0]["stats"]["beyondThreshold"] == 0
    assert all(x["contact"] is None for x in report["samples"])
    review = checked["reviewSha256"]
    render = options(exe, folder, "render", "--expect", sha, "--review", review)
    invoke(render[:4], 1)
    invoke(render[:-1]+["not-a-sha"], 1)
    invoke(render+["--request", "../bad"], 1)
    invoke(render[:-1]+["0"*64], 1)
    invoke(render[:-3]+["1"*64, "--review", review], 1)
    quiet(folder)
    marker = folder / "cancel.request"
    marker.touch()
    invoke(inspect, 2)
    invoke(render, 2)
    assert invoke(inspect + ["--request", uuid.uuid4().hex])[0] == checked
    marker.unlink()
    quiet(folder)

    # Keep the physical source intact but invalidate the last selected pose.
    poses = folder / "poses.bin"
    stream = poses.read_bytes()
    poses.write_bytes(stream[:-1] + bytes([stream[-1] ^ 1]))
    for args in (inspect, render):
        failure, events = invoke(args, 1)
        assert events[-1]["frame"] == 1 and "checksum" in failure["message"]
        quiet(folder)
    poses.write_bytes(stream)
    path = folder / "snapshot.json"
    saved = path.read_bytes()
    doc = json.loads(saved)
    doc["texture"]["bits"] = 8
    sealed(folder, doc)
    invoke(render, 1)
    quiet(folder)
    new, _ = invoke(inspect)
    assert new["reviewSha256"] != review
    new_sha = new["report"]["snapshotSha256"]
    invoke(render[:-3] + [new_sha, "--review", review], 1)
    quiet(folder)
    path.write_bytes(saved)
    (folder / "snapshot.sha256").write_bytes((sha + "\n").encode())

    orphan = folder / ".textures-old.partial"
    orphan.mkdir()
    keep = orphan / "old.txt"
    keep.write_bytes(b"old")
    result, events = invoke(render)
    assert keep.read_bytes() == b"old"
    assert result["report"] == report
    assert result["reviewSha256"] == review
    assert [p["frame"] for p in events if p["phase"] == "rendering"] == [-1, 0, 1]
    assert [p["frame"] for p in events if p["phase"] == "verifying"] == [-1, 0, 1]
    assert events[-1]["phase"] == "publishing"
    batch = result["batchSha256"]
    out = folder / "textures"
    verify = options(exe, folder, "verify", "--expect", sha, "--batch", batch)
    assert invoke(verify)[0] == result
    invoke(verify[:-1] + ["0"*64], 1)
    invoke(render, 1)
    body = (out / "batch.json").read_bytes()
    assert digest(body) == batch
    assert (out / "batch.sha256").read_text().strip() == batch
    catalog = json.loads(body)
    assert catalog["report"] == report
    for frame, pose in zip([-1, 0, 1], catalog["poses"]):
        assert pose["directory"] == "frame-{}".format(frame)
        item = out / pose["directory"]
        assert digest((item / "pose.json").read_bytes()) == pose["sha256"]
        assert (item / "deviation.f32").stat().st_size == 4096
    for asset in out.rglob("*"):
        if asset.is_file():
            complete = asset.read_bytes()
            asset.write_bytes(complete[:-1] + bytes([complete[-1] ^ 1]))
            invoke(verify, 1)
            asset.write_bytes(complete)
    altered = json.loads(body)
    altered["poses"][0]["directory"] = "../frame-1"
    hacked = json.dumps(altered).encode()
    (out / "batch.json").write_bytes(hacked)
    (out / "batch.sha256").write_bytes((digest(hacked)+"\n").encode())
    invoke(verify[:-1] + [digest(hacked)], 1)
    (out / "batch.json").write_bytes(body)
    (out / "batch.sha256").write_bytes((batch+"\n").encode())
    assert invoke(verify)[0] == result
    assert all(digest((folder / name).read_bytes()) == value for name, value in initial.items())


def check_geometry(exe, core, project):
    for failure in ("axis", "uv", "map"):
        folder, _ = generate(core, project)
        doc = json.loads((folder / "snapshot.json").read_bytes())
        if failure == "axis":
            poses = folder / "poses.bin"
            data = bytearray(poses.read_bytes())
            n = doc["sampleBytes"]
            struct.pack_into("<3f", data, n - 12, 0., 0., 0.)
            doc["samples"][0]["sha256"] = digest(data[:n])
            poses.write_bytes(data)
        else:
            path = folder / "layout.bin"
            data = bytearray(path.read_bytes())
            if failure == "uv":
                struct.pack_into("<f", data, len(data)-4, 2.)
            else:
                struct.pack_into("<f", data, 72, .025)
            path.write_bytes(data)
            doc["layoutSha256"] = digest(data)
        sealed(folder, doc)
        _, log = invoke(options(exe, folder, "inspect"), 1)
        assert log[-1]["phase"] == {"axis": "inspecting", "uv": "rasterizing", "map": "mapping"}[failure]
        quiet(folder)


def cancel_midway(exe, core, project):
    folder, sha = generate(core, project, 1024)
    review = invoke(options(exe, folder, "inspect"))[0]["reviewSha256"]
    token = uuid.uuid4().hex
    marker = folder / ("cancel-" + token + ".request")
    render = options(exe, folder, "render", "--expect", sha, "--review", review)
    with subprocess.Popen(render+["--request", token], stdout=subprocess.PIPE) as job:
        raced = False
        for line in job.stdout:
            event = json.loads(line)
            if event["phase"] == "rendering" and event["completed"] == 0:
                other, _ = invoke(render, 1)
                assert "active" in other["message"]
                raced = True
            if event["phase"] == "rendering" and event["completed"] == 1:
                assert len(list(folder.glob(".textures-*.partial/frame--1/pose.json"))) == 1
                marker.touch()
        assert job.wait(timeout=20) == 2 and event["phase"] == "cancelled"
        assert raced and marker.exists()
    quiet(folder)
    retry, _ = invoke(render+["--request", uuid.uuid4().hex])
    assert retry["reviewSha256"] == review
    assert (folder / "textures" / "batch.json").is_file()


if __name__ == "__main__":
    with temporary(sys.argv[3]) as root:
        base = Path(root)
        run(sys.argv[1], sys.argv[2], base)
        check_geometry(sys.argv[1], sys.argv[2], base)
        cancel_midway(sys.argv[1], sys.argv[2], base)
