"""Cross-check the native snapshot format and failure behaviour without Maya."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid


def digest(data):
    return hashlib.sha256(data).hexdigest()


def call(*args, reject=False):
    result = subprocess.run([str(a) for a in args], capture_output=True, timeout=40)
    assert result.returncode == int(reject), (args, result.returncode, result.stderr)
    return result.stderr if reject else result.stdout.decode("ascii").strip()


def sealed(folder, doc):
    data = json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")
    (folder / "snapshot.json").write_bytes(data)
    (folder / "snapshot.sha256").write_bytes((digest(data) + "\n").encode("ascii"))


def generate(exe, project, size=32):
    key = uuid.uuid4().hex
    path = project / "data" / "pyrrha" / "bakes" / key
    sha = call(exe, "create", project, key, size)
    assert sha == digest((path / "snapshot.json").read_bytes())
    assert not list(path.parent.glob(".partial-*"))
    return path, sha


def check(exe, project):
    folder, sha = generate(exe, project)
    path = folder / "snapshot.json"
    metadata = json.loads(path.read_bytes())
    assert call(exe, "check", path) == sha
    assert {p.name for p in folder.iterdir()} == {
        "snapshot.json", "snapshot.sha256", "layout.bin", "poses.bin"}
    assert (folder / "snapshot.sha256").read_bytes() == (sha + "\n").encode()
    layout = (folder / "layout.bin").read_bytes()
    assert len(layout) == 200 == metadata["layoutBytes"]
    assert digest(layout) == metadata["layoutSha256"]
    assert struct.unpack_from("<6I", layout, 48) == (0, 1, 2, 2, 1, 3)
    assert metadata["frames"] == [-1, 0, 1]
    assert metadata["texture"]["width"] == 32
    assert metadata["receiver"]["kind"] == "mesh"
    poses = (folder / "poses.bin").read_bytes()
    n = metadata["sampleBytes"]
    assert n == 484 and len(poses) == n * 3
    for k, entry in enumerate(metadata["samples"]):
        data = poses[n*k:n*(k+1)]
        assert digest(data) == entry["sha256"]
        assert entry["contact"] is None
        assert struct.unpack_from("<i", data)[0] == entry["frame"] == k - 1
        assert struct.unpack_from("<12d", data, 4)[-1] == k * .01
    call(exe, "check", path, 3, reject=True)
    call(exe, "check", folder / "snapshot.sha256", reject=True)
    wrong = folder.parent / uuid.uuid4().hex
    shutil.copytree(folder, wrong)
    call(exe, "check", wrong / path.name, reject=True)
    shutil.copytree(folder, project / folder.name)
    call(exe, "check", project / folder.name / path.name, reject=True)

    source = project / "cache" / "pyrrha" / "contract"
    for file in (folder / "poses.bin", folder / "layout.bin", path, folder / "snapshot.sha256",
                 source / "output" / "positions.bin"):
        original = file.read_bytes()
        for broken in (b"", original[:-1], original + b"x", original[:-1] + bytes([original[-1] ^ 1])):
            file.write_bytes(broken)
            call(exe, "check", path, reject=True)
        file.write_bytes(original)
    altered = bytearray(poses)
    altered[n+20] ^= 1
    stream = folder / "poses.bin"
    stream.write_bytes(altered)
    assert call(exe, "check", path, 2) == sha
    call(exe, "check", path, 1, reject=True)
    stream.write_bytes(poses)

    # Recompute the outer digest to exercise the semantic checks.
    original = path.read_bytes()
    for field, value in (
            ("version", 2), ("layoutBytes", 4), ("sampleBytes", 2), ("format", "custom"),
            ("space", "local"), ("units", "cm"), ("byteOrder", "big"),
            ("frames", [-1, 1, 0]), ("frames", [-1, 0, 0]), ("frames", [-1, .2, 1]),
            ("source.jobId", "../contract"), ("source.topologyHash", "0"*64),
            ("source.outputHash", "0"*64), ("source.inputHash", "0"*64),
            ("source.vertices", 4294967300), ("source.backend", "diagnostic.offset"),
            ("receiver.shapeId", "source"), ("receiver.vertices", 3), ("receiver.uvSet", ""),
            ("receiver.kind", "wrapOutput"), ("texture.padding", -1), ("texture.width", 8193),
            ("texture.bits", 10), ("texture.invertGreen", 0), ("texture.deviationMm", -0.1),
            ("denominator", 0), ("samples", metadata["samples"][:2]),
            ("samples", metadata["samples"][::-1]), ("targetPath", "../x")):
        bad = json.loads(original)
        owner, _, key = field.rpartition(".")
        (bad[owner] if owner else bad)[key] = value
        sealed(folder, bad)
        call(exe, "check", path, reject=True)
    for offset, data in ((0, struct.pack("<i", 0)), (4, struct.pack("<d", 1.)),
                         (n-4, struct.pack("<f", float("inf")))):
        bad = json.loads(original)
        mutated = poses[:offset] + data + poses[offset+len(data):]
        stream.write_bytes(mutated)
        bad["samples"][0]["sha256"] = digest(mutated[:n])
        sealed(folder, bad)
        call(exe, "check", path, reject=True)
    stream.write_bytes(poses)
    path.write_bytes(original)
    (folder / "snapshot.sha256").write_bytes((sha + "\n").encode())
    assert call(exe, "check", path) == sha
    call(exe, "replay", path, 1, project / "out")
    call(exe, "replay", path, 1, project / "out", reject=True)
    assert (project / "out" / "normal.png").stat().st_size > 40


def temporary(directory):
    top = Path(directory) / "data" if directory else None
    if top:
        top.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=top, prefix="bake-\u8863\u6446 ")


if __name__ == "__main__":
    with temporary(sys.argv[2]) as root:
        check(sys.argv[1], Path(root))
