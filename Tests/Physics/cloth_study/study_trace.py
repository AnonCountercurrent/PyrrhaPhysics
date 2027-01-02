"""Read-only decoders for a cloth study replay and published contact v1.

Distances are in world metres. Geometry rows include the initial pose.
A published recording has one row per frame, regardless of input substeps.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import struct

import numpy as np


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def stream(root, info, dtype="<f4"):
    path = (root / info["path"]).resolve()
    require(path.is_relative_to(root.resolve()), "Stream outside job")
    require(path.stat().st_size == info["bytes"], "Truncated stream")
    a = np.fromfile(path, dtype).reshape(info["shape"])
    require(np.isfinite(a).all(), "Non-finite input")
    return a


def area_weights(points, triangles):
    a, b, c = points.astype(float)[triangles].transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b-a, c-a), axis=1) / 2
    require(np.all(area > 0), "Degenerate rest triangle")
    return np.bincount(triangles.ravel(), np.repeat(area/3, 3), minlength=len(points))


def _digest(buf):
    return sha256(buf).hexdigest()


def _surface_frames(root, result):
    """Verify the full v1 index, face streams and every requested frame."""
    record = result["contactSurfaces"]
    require(record["schemaVersion"] == 1 and record["path"] == "output/contact.bin",
            "Unsupported recording")
    n = result["endFrame"] - result["startFrame"] + 1
    bodies = result["physics"]["colliders"]
    vertices = sum(b["vertexCount"] for b in bodies)
    length = 8 + 12*sum(b["faceCount"] for b in bodies) + n*(24*vertices + 64)
    raw = (root / "output/contact.bin").read_bytes()
    require(len(raw) == record["bytes"] == length and raw[:8] == b"PYRCNT01",
            "Missing contact header or data")
    index = sha256(raw[:8])

    def append(value):
        value = value.encode("utf8") if isinstance(value, str) else value
        index.update(struct.pack("<Q", len(value)))
        index.update(value)

    for field in ("jobId", "clothId", "inputHash", "outputHash", "topologyHash"):
        append(result[field])
    index.update(struct.pack("<iid", result["startFrame"], result["endFrame"], result["fps"]))
    offset = 8
    faces = []
    for b in bodies:
        nv, nf = b["vertexCount"], b["faceCount"]
        append(b["id"])
        append(b["topologyHash"])
        index.update(struct.pack("<II", nv, nf))
        block = raw[offset:offset+nf*12]
        require(_digest(struct.pack("<I", nv)+block) == b["topologyHash"], "Wrong surface topology")
        faces.append(np.frombuffer(block, "<u4").reshape(nf, 3))
        offset += nf*12
    marks = raw[-n*64:]
    append(marks)
    require(index.hexdigest() == record["indexHash"], "Invalid contact index")
    for i in range(n):
        start = offset+i*24*vertices
        require(_digest(raw[start:start+24*vertices]).encode("ascii") == marks[64*i:64*(i+1)],
                "Invalid contact frame {}".format(i))
    return faces, np.frombuffer(raw, "<f4", offset=offset, count=n*6*vertices).reshape(n, -1, 3)


@dataclass
class Capture:
    root: Path
    job: dict
    info: dict
    cloth: np.ndarray
    target: list
    observed: list
    faces: list
    stride: int

    @property
    def dt(self):
        return self.stride / (self.job["fps"] * self.job["physics"]["substeps"])

    @property
    def steps(self):
        return np.arange(len(self.cloth))*self.stride

    def drives(self):
        if not self.job["physics"].get("drives"):
            return
        fields = self.job["driveStreams"]
        ids = stream(self.root, fields["indices"], "<u4")
        weights = stream(self.root, fields["weights"])
        strength = stream(self.root, fields["strengths"])
        targets = stream(self.root, fields["targets"])
        first = 0
        for i, channel in enumerate(self.job["physics"]["drives"]):
            block = slice(first, first + channel["pointCount"])
            yield channel, ids[block], weights[block], strength[self.steps, i], targets[self.steps, block]
            first = block.stop
        require(first == len(ids), "Drive point count mismatch")

    def areas(self):
        triangles = stream(self.root, self.job["triangles"], "<u4")
        rest = self.job["physics"]["restFrame"] - self.job["startFrame"]
        return area_weights(stream(self.root, self.job["samples"])[rest], triangles)


def capture(root, trace=None):
    root = Path(root)
    j = read_json(root / "job.json")
    p = j["physics"]
    n = j["endFrame"] - j["startFrame"] + 1
    nc = j["vertexCount"]
    counts = [b["vertexCount"] for b in p["colliders"]]
    sub = p["substeps"]
    stride = sub
    if trace is None:
        r = read_json(root / "result.json")
        require(all(j[k] == r[k] for k in ("jobId", "clothId", "startFrame", "endFrame", "fps",
                                            "topologyHash", "inputHash", "vertexCount")),
                "Result and input do not match")
        require(p["colliders"] == r["physics"]["colliders"], "Collider order mismatch")
        cloth = stream(root, r["positions"])
        require(_digest(cloth.tobytes()) == r["outputHash"], "Wrong output hash")
        require([_digest(f.tobytes()) for f in cloth] == r["frameHashes"], "Wrong cloth frame")
        faces, body = _surface_frames(root, r)
        info = {}
    else:
        trace = Path(trace)
        info = read_json(trace / "study.json")
        require(info["inputHash"] == j["inputHash"] and info["substeps"] == sub
                and info["steps"] == (n-1)*sub, "Trace identity mismatch")
        require(info["traceAll"], "Cloth-only trace has no proxy samples")
        stride = 1
        n = info["steps"] + 1
        values = np.fromfile(trace / "accepted.bin", "<f4").reshape(n, nc+2*sum(counts), 3)
        cloth, body = values[:, :nc], values[:, nc:]
        all_faces = stream(root, j["colliderTriangles"], "<u4")
        faces = np.split(all_faces, np.cumsum([b["faceCount"] for b in p["colliders"]])[:-1])
    require(cloth.shape == (n, nc, 3) and np.isfinite(cloth).all() and np.isfinite(body).all(),
            "Invalid recorded positions")
    target, observed = [], []
    offset = 0
    for count, tri in zip(counts, faces):
        require(np.all(tri < count), "Invalid face index")
        target.append(body[:, offset:offset+count])
        observed.append(body[:, offset+count:offset+2*count])
        offset += 2*count
    if trace is not None and (trace / "coordinates64.bin").is_file():
        high = np.fromfile(trace / "coordinates64.bin", "<f8").reshape(n-1, nc+sum(counts), 3)
        low = np.concatenate([cloth, *observed], axis=1)
        require(np.isfinite(high).all() and np.array_equal(high.astype("<f4"), low[1:]),
                "Geometry and feature trace disagree")
        x = np.concatenate((low[:1], high))
        cloth, *observed = np.split(x, np.cumsum([nc]+counts)[:-1], axis=1)
    return Capture(root, j, info, cloth, target, observed, faces, stride)


def published_steps(result, raw, whole):
    """Verify the optional PYRSUB01 sidecar before interleaving frames.

    This stream contains cloth only. It cannot supply intermediate poses
    of colliders, contact loads or target surfaces.
    """
    spec = result["subframePositions"]
    require(spec["schemaVersion"] == 1 and spec["path"] == "output/substeps.bin"
            and raw[:8] == b"PYRSUB01", "Unexpected subframe recording")
    nf = result["endFrame"]-result["startFrame"]
    nv = result["vertexCount"]
    s = result["physics"]["substeps"]
    count = (s-1)*nf
    expected = 8+(12*nv+64)*count+64*nf
    require(nf > 0 and s >= 2 and nv > 0 and len(raw) == spec["bytes"] == expected
            and whole.shape == (nf+1, nv, 3) and whole.dtype == np.dtype("<f4")
            and _digest(whole.tobytes()) == result["outputHash"], "Subframe length or frame mismatch")
    table = raw[-64*nf:]
    stamp = sha256(raw[:8])
    for key in ("jobId", "clothId", "topologyHash", "inputHash", "outputHash"):
        field = result[key].encode("utf8")
        stamp.update(struct.pack("<Q", len(field)))
        stamp.update(field)
    stamp.update(struct.pack("<iidIi", result["startFrame"], result["endFrame"], result["fps"], nv, s))
    stamp.update(table)
    require(stamp.hexdigest() == spec["indexHash"], "Incorrect subframe index")
    frames = np.empty((nf*s+1, nv, 3), dtype=whole.dtype)
    frames[::s] = whole
    offset = 8
    for i in range(nf):
        h = offset+12*nv*(s-1)
        marks = raw[h:h+64*(s-1)]
        require(_digest(marks).encode("ascii") == table[64*i:64*(i+1)], "Bad subframe interval")
        for j in range(s-1):
            buf = raw[offset:offset+12*nv]
            require(_digest(buf).encode("ascii") == marks[64*j:64*(j+1)], "Bad subframe checksum")
            frames[i*s+j+1] = np.frombuffer(buf, dtype="<f4").reshape(nv, 3)
            offset += 12*nv
        offset += len(marks)
    require(offset == len(raw)-len(table) and np.isfinite(frames).all(), "Bad subframe data")
    return frames


def cloth_steps(root):
    """All recorded cloth poses. Keep published contact frames on their own clock."""
    root = Path(root)
    z = capture(root)
    return published_steps(read_json(root/"result.json"), (root/"output/substeps.bin").read_bytes(), z.cloth)
