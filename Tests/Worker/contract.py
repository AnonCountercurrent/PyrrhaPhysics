"""Cross-check the binary contract independently of the C++ reader."""
from pathlib import Path
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import time

worker, core, project = sys.argv[1:]


def execute(folder, expected=0):
    proc = subprocess.run([worker, "run", "--job", str(folder / "job.json")],
                          timeout=15, capture_output=True)
    assert proc.returncode == expected, (folder, proc.returncode, proc.stderr)
    if expected:
        assert not (folder / "result.json").exists()
    else:
        assert (folder / "result.json").is_file()
    assert (folder / "worker.log").is_file()
    status = json.loads((folder / "status.json").read_bytes())
    assert status["phase"] == ("complete", "failed", "cancelled")[expected]


def fingerprint(doc, samples):
    prefix = doc["backend"].encode() + b"\0" + struct.pack(
        "<iid", doc["startFrame"], doc["endFrame"], doc["fps"])
    return hashlib.sha256(prefix + doc["topologyHash"].encode() + samples).hexdigest()


def test(root):
    subprocess.run([core, "prepare", str(root)], check=True)
    sample = root / "sample"
    original = json.loads((sample / "job.json").read_bytes())
    triangles = (sample / "input/triangles.bin").read_bytes()
    assert hashlib.sha256(struct.pack("<I", 4) + triangles).hexdigest() == original["topologyHash"]
    samples = (sample / "input/samples.bin").read_bytes()
    assert fingerprint(original, samples) == original["inputHash"]
    for case in ("version", "index", "shape", "path", "nan", "truncated", "changed", "size",
                 "reversed", "occupied", "cancel", "during"):
        folder = root / case
        shutil.copytree(sample, folder)
        doc = dict(original, jobId=case)
        stream = folder / "input/samples.bin"
        if case == "version":
            doc["schemaVersion"] = 100
        elif case == "index":
            (folder / "input/triangles.bin").write_bytes(struct.pack("<I", 4) + triangles[4:])
        elif case == "shape":
            doc["samples"] = dict(doc["samples"], shape=[3, 4, 4])
        elif case == "path":
            doc["samples"] = dict(doc["samples"], path="../sample/input/samples.bin")
        elif case == "nan":
            stream.write_bytes(struct.pack("<f", float("nan")) + samples[4:])
        elif case == "truncated":
            stream.write_bytes(samples[:-1])
        elif case == "changed":
            stream.write_bytes(struct.pack("<f", 1) + samples[4:])
        elif case == "size":
            doc["vertexCount"] = 2**64 - 1
        elif case == "reversed":
            doc["startFrame"] = 5
        elif case == "occupied":
            (folder / "output").write_bytes(b"occupied")
        elif case == "cancel":
            (folder / "cancel.request").touch()
        elif case == "during":
            payload = samples * 10000
            stream.write_bytes(payload)
            doc["endFrame"] = 30000
            doc["samples"] = dict(doc["samples"], shape=[30000, 4, 3], bytes=len(payload))
            doc["inputHash"] = fingerprint(doc, payload)
        (folder / "job.json").write_text(json.dumps(doc))
        if case == "during":
            with subprocess.Popen([worker, "run", "--job", str(folder / "job.json")]) as proc:
                end = time.monotonic() + 10
                while not (folder / "output/positions.tmp").exists():
                    assert proc.poll() is None and time.monotonic() < end
                    time.sleep(0.002)
                (folder / "cancel.request").touch()
                assert proc.wait(10) == 2
            assert not (folder / "result.json").exists()
        else:
            execute(folder, 2 if case == "cancel" else 1)
    physics = root / "physics"
    document = json.loads((physics / "job.json").read_bytes())
    assert document["schemaVersion"] == 2 and document["physics"]["restFrame"] == 1
    assert document["physics"]["fixedWorldVertices"] == [0, 1]
    for bad, change in (("wrong_solver", {"backend": "diagnostic.offset"}),
                        ("schema", {"schemaVersion": 1}),
                        ("material", {"physics": dict(document["physics"], substeps=5)})):
        folder = root / bad
        shutil.copytree(physics, folder)
        (folder / "job.json").write_text(json.dumps(dict(document, **change)))
        execute(folder, 1)
    moving = root / "moving"
    motion = json.loads((moving / "job.json").read_bytes())
    assert motion["schemaVersion"] == 3 and motion["motion"]["shape"] == [9, 7, 3]
    assert motion["colliderTriangles"]["bytes"] == 36
    for case in ("motion_file", "motion_frame", "motion_path", "motion_index", "motion_strength"):
        folder = root / case
        shutil.copytree(moving, folder)
        path = folder / "job.json"
        doc = json.loads(path.read_bytes())
        samples_path = folder / "input/motion.bin"
        if case == "motion_file":
            samples_path.write_bytes(samples_path.read_bytes()[:-1])
        elif case == "motion_frame":
            data = bytearray(samples_path.read_bytes())
            struct.pack_into("<f", data, 84 * 3 + 4, 0.31)
            samples_path.write_bytes(data)
        elif case == "motion_path":
            doc["motion"]["path"] = "../moving/input/motion.bin"
        elif case == "motion_index":
            indices = folder / "input/colliderTriangles.bin"
            indices.write_bytes(struct.pack("<I", 5) + indices.read_bytes()[4:])
        elif case == "motion_strength":
            doc["physics"]["colliders"][0]["strength"] += 1
        path.write_text(json.dumps(doc))
        assert subprocess.call([core, "read", str(path)]) != 0, case
    execute(physics, 1)
    execute(sample)
    execute(root / "single")
    subprocess.run([core, "verify", str(root)], check=True)
    output = sample / "output/positions.bin"
    data = output.read_bytes()
    assert len(data) == 144
    assert hashlib.sha256(data).hexdigest() == json.loads((sample / "result.json").read_bytes())["outputHash"]
    (sample / "cancel.request").touch()
    assert subprocess.call([worker, "run", "--job", str(sample / "job.json")]) == 1
    assert output.read_bytes() == data
    output.write_bytes(data[:80] + struct.pack("<f", 2) + data[84:])
    assert subprocess.call([core, "verify", str(root)]) != 0


if __name__ == "__main__":
    base = Path(project) / "data" if project else None
    if base:
        base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="诊断 worker ", dir=str(base) if base else None) as temp:
        test(Path(temp))
