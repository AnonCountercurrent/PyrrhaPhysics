"""Validation for Pyrrha mesh sequences. The Python standard library is enough."""
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys


NO_UV = 0xffffffff


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _hex(value, count=64):
    return isinstance(value, str) and len(value) == count and re.fullmatch("[0-9a-f]+", value)


def _file(root, name, length=None):
    path = root / name
    _require(path.is_file() and path.resolve().parent == root, "Invalid sequence file " + name)
    if length is not None:
        _require(path.stat().st_size == length, "Wrong length for " + name)
    return path


def _no_duplicates(pairs):
    result = {}
    for name, value in pairs:
        _require(name not in result, "Duplicate JSON key " + name)
        result[name] = value
    return result


def _decode(blob, code):
    data = array(code)
    _require(data.itemsize == (8 if code == "d" else 4), "Unsupported host array layout")
    data.frombytes(blob)
    if sys.byteorder == "big":
        data.byteswap()
    return data


def _check_matrix(m):
    _require(isinstance(m, list) and len(m) == 16 and all(map(_finite, m)), "Invalid object matrix")
    _require(m[3::4] == [0, 0, 0, 1], "Expected an affine matrix")
    det = (m[0]*(m[5]*m[10]-m[6]*m[9]) - m[1]*(m[4]*m[10]-m[6]*m[8])
           + m[2]*(m[4]*m[9]-m[5]*m[8]))
    _require(math.isfinite(det) and abs(det) > 0, "Singular matrix")


def _check_status(record, reference, wrapped, allow_unchecked):
    report = record["contact"]
    state = report["state"]
    if reference or not wrapped:
        _require(record["status"] == ("input" if reference else "cache") and state == "notReviewed",
                 "Invalid transport state")
        return
    _require(record["status"] == ("adjusted" if state == "adjusted" else "wrap"),
             "Invalid displayed result")
    if state == "unchecked" and allow_unchecked:
        return
    _require(state in ("clear", "adjusted") and report["bodies"], "Missing contact inspection")
    _require(all(_finite(report[k]) for k in ("gapMm", "limitMm", "maxMm")) and
             report["gapMm"] > 0 and 0 <= report["maxMm"] <= report["limitMm"] and
             (state == "adjusted" or report["maxMm"] == 0), "Invalid contact limits")
    for surface in report["bodies"]:
        lower = surface["display"]["lowerMm"]
        _require(_finite(lower) and lower >= report["gapMm"], "Contact gap failed")


def _validate(meta):
    expected = dict(format="pyrrha.sequence", version=1, byteOrder="little", units="m",
                    upAxis="Y", positionType="float64", matrixConvention="row-vector")
    _require(all(meta[k] == v and type(meta[k]) is type(v) for k, v in expected.items()),
             "Unsupported mesh sequence format")
    _require(meta["space"] in ("world", "object") and _hex(meta["id"], 32), "Invalid space or ID")
    _require(_finite(meta["fps"]) and meta["fps"] > 0, "Invalid frame rate")
    source, target = meta["source"], meta["target"]
    _require(source["backend"] in ("diagnostic.offset", "uipc.cuda") and
             source["currentInput"] == "uncompared", "Unknown source result")
    _require(all(_hex(source[k]) for k in ("inputHash", "topologyHash", "outputHash")),
             "Invalid source fingerprint")
    if "shapeHold" in target:
        pose = target["shapeHold"]
        _require(pose["resultId"] == target["resultId"] != pose["sourceResultId"] and
                 pose["parentId"] == target["parentId"] and pose["mode"] in ("shape", "delta") and
                 all(isinstance(pose[k], str) and pose[k] for k in
                     ("nodeId", "referenceId", "sourceParentId", "sourceResultId")) and
                 _hex(pose["reviewHash"]) and _hex(pose["shapeHash"]), "Invalid pose source")
        _require(all(type(pose[k]) is int for k in
                     ("active", "pickFrame", "keepFrame", "fullFrame", "comparisons")) and
                 0 < pose["active"] <= meta["mesh"]["vertexCount"] and pose["keepFrame"] < pose["fullFrame"] and
                 0 <= pose["comparisons"] <= 32 and _finite(pose["gapMm"]) and pose["gapMm"] >= 0,
                 "Invalid pose review")
    wrapped = target["kind"] == "wrap"
    _require(wrapped or target["kind"] == "simulation", "Invalid target")
    for identity in (target["parentId"], target["resultId"], target["inputId"], source["jobId"],
                     source["clothId"], source["cacheId"]):
        _require(isinstance(identity, str) and identity, "Missing object identity")
    _require(target["inputId"] != target["resultId"], "Identical source and output")
    if wrapped:
        _require(target["wrapId"] and _hex(target["bindingHash"]), "Missing binding")
    else:
        _require(not target["wrapId"] and not target["bindingHash"] and not meta["allowUnchecked"] and
                 meta["bindFrame"] == source["startFrame"], "Unexpected binding")
    first, last, bind = meta["startFrame"], meta["endFrame"], meta["bindFrame"]
    _require(all(type(v) is int for v in (first, last, bind, source["startFrame"], source["endFrame"],
                                           meta["sampleCount"], meta["sampleBytes"])), "Invalid frame type")
    _require(source["startFrame"] <= first <= last <= source["endFrame"] and
             last-first < 1000000, "Invalid frame range")
    extra = meta["includeBindPose"]
    _require(type(extra) is bool and type(meta["allowUnchecked"]) is bool, "Wrong sequence flags")
    _require(meta["sampleCount"] == last-first+1+extra == len(meta["samples"]),
             "Wrong sequence length")
    for i, record in enumerate(meta["samples"]):
        reference = extra and i == 0
        frame = bind if reference else first+i-extra
        _require(type(record["frame"]) is int and record["frame"] == frame and
                 record["role"] == ("bindInput" if reference else "motion"), "Out-of-order frame")
        _require(_hex(record["sha256"]), "Invalid sample fingerprint")
        _check_matrix(record["objectToWorld"])
        _check_status(record, reference, wrapped, meta["allowUnchecked"])


class Mesh:
    """Polygon corner arrays. uv_ids uses NO_UV on faces without a mapping."""

    def __init__(self, root, info):
        fields = ("vertexCount", "faceCount", "cornerCount", "triangleCount", "uvCount",
                  "missingUvCorners", "bytes")
        _require(all(type(info[k]) is int for k in fields), "Invalid mesh count")
        n, f, c, t, uv, missing, size = (info[k] for k in fields)
        _require(3 <= n <= 10000000 and 0 < 3*f <= c <= 90000000 and t == c-2*f and
                 0 <= uv <= 90000000 and size == (f+2*c+2*uv)*4, "Invalid mesh extent")
        data = _file(root, "mesh.bin", size).read_bytes()
        _require(sha256(data).hexdigest() == info["sha256"], "Bad mesh digest")
        data = memoryview(data)
        self.vertex_count = n
        self.counts = _decode(data[:4*f], "I")
        self.corners = _decode(data[4*f:4*(f+c)], "I")
        self.uv_ids = _decode(data[4*(f+c):4*(f+2*c)], "I")
        self.uv = _decode(data[4*(f+2*c):], "f")
        self.uv_set = info["uvSet"]
        _require(isinstance(self.uv_set, str) and (self.uv_set or not uv) and
                 all(map(math.isfinite, self.uv)), "Invalid UV coordinates")
        _require(self.uv_ids.count(NO_UV) == missing, "Unexpected number of missing UV assignments")
        _require(sum(self.counts) == c and min(self.counts) >= 3 and max(self.corners) < n,
                 "Invalid polygon layout")
        k = 0
        for count in self.counts:
            _require(len(set(self.corners[k:k+count])) == count, "Repeated polygon vertex")
            ids = self.uv_ids[k:k+count]
            _require(max(ids) < uv or min(ids) == NO_UV, "Invalid or partial face UV mapping")
            k += count
        self.triangle_count = t

    def check_triangles(self, offsets):
        _require(len(offsets) == 3*self.triangle_count, "Wrong triangle count")
        start = index = 0
        for count in self.counts:
            end = start+count
            stop = index+3*(count-2)
            ids = offsets[index:stop]
            _require(min(ids) >= start and max(ids) < end and len(set(ids)) == count,
                     "Triangle refers to the wrong polygon corner")
            for i in range(0, len(ids), 3):
                a, b, c = ids[i:i+3]
                _require(a != b and b != c and a != c, "Repeated triangle corner")
            start, index = end, stop


class Frame:
    """One dense xyz array and a per-frame triangulation into Mesh.corners."""

    def __init__(self, record, data, count, space):
        _require(sha256(data).hexdigest() == record["sha256"],
                 "Bad sample digest at frame {}".format(record["frame"]))
        self.info = record
        self.space = space
        self.frame = record["frame"]
        self.matrix = record["objectToWorld"]
        self.xyz = _decode(data[:24*count], "d")
        self.triangles = _decode(data[24*count:], "I")
        _require(all(map(math.isfinite, self.xyz)), "Non-finite point in sequence")

    def world(self):
        """Flattened world positions in metres, preserving the original vertex order."""
        if self.space == "world":
            return self.xyz
        result = array("d")
        m = self.matrix
        coords = iter(self.xyz)
        for x, y, z in zip(coords, coords, coords):
            result.append(x*m[0]+y*m[4]+z*m[8]+m[12])
            result.append(x*m[1]+y*m[5]+z*m[9]+m[13])
            result.append(x*m[2]+y*m[6]+z*m[10]+m[14])
        _require(all(map(math.isfinite, result)), "Invalid world transform")
        return result


class Sequence:
    """Open a published sequence. Eagerly verify all frames unless requested otherwise."""

    def __init__(self, path, verify=True):
        path = Path(path).resolve()
        self.root = path if path.is_dir() else path.parent
        _require((path == self.root or path.name == "sequence.json") and
                 not self.root.name.startswith(".partial-"), "Expected a published sequence")
        manifest = _file(self.root, "sequence.json")
        _require(manifest.stat().st_size <= 128*1024*1024, "Manifest is too large")
        data = manifest.read_bytes()
        checksum = _file(self.root, "sequence.sha256", 65).read_bytes()
        _require(checksum == (sha256(data).hexdigest()+"\n").encode("ascii"), "Bad manifest digest")
        self._last = None
        try:
            self.info = json.loads(data.decode("utf-8"), object_pairs_hook=_no_duplicates)
            _validate(self.info)
            self.mesh = Mesh(self.root, self.info["mesh"])
            self.frames = range(self.info["startFrame"], self.info["endFrame"]+1)
            self.stride = self.mesh.vertex_count*24 + 12*self.mesh.triangle_count
            _require(self.info["sampleBytes"] == self.stride, "Invalid sample stride")
            self._path = _file(self.root, "samples.bin", self.stride*self.info["sampleCount"])
            if self.info["target"]["kind"] == "simulation":
                source = self.info["source"]
                _require(self.mesh.vertex_count == source["vertexCount"] and
                         max(self.mesh.counts) == 3, "Invalid simulation mesh")
                digest = sha256(self.mesh.vertex_count.to_bytes(4, "little"))
                corners = self.mesh.corners[:]
                if sys.byteorder == "big":
                    corners.byteswap()
                digest.update(corners.tobytes())
                _require(digest.hexdigest() == source["topologyHash"], "Simulation polygon order mismatch")
        except (AttributeError, TypeError, IndexError, KeyError, OverflowError) as exc:
            raise ValueError("Invalid sequence metadata") from exc
        if verify:
            for i in range(self.info["sampleCount"]):
                self._read(i)

    def _read(self, index):
        with self._path.open("rb") as stream:
            stream.seek(self.stride*index)
            data = stream.read(self.stride)
        _require(len(data) == self.stride, "Incomplete sequence sample")
        sample = Frame(self.info["samples"][index], memoryview(data),
                       self.mesh.vertex_count, self.info["space"])
        if self._last != sample.triangles:
            self.mesh.check_triangles(sample.triangles)
            self._last = sample.triangles[:]
        return sample

    def bind_pose(self):
        if not self.info["includeBindPose"]:
            return None
        return self._read(0)

    def frame(self, frame):
        if type(frame) is not int or frame not in self.frames:
            raise IndexError("Frame outside the exported range")
        return self._read(frame-self.frames.start+int(self.info["includeBindPose"]))
