"""Discover failed physics jobs and bind one read-only review to its original inputs."""
from datetime import datetime
import json
import math
import re
import struct
from typing import NamedTuple

from maya import cmds

from .i18n import tr
from . import scene
from .locate import handle, node_name
from .review_process import ERRORS, ReadOnlyReview

STALE = "场景、工程或当前衣件已变更，请重新打开失败记录。"
CHANGED = "任务或现场文件已变更，请刷新失败记录。"
MISSING = "此任务未找到首错现场。旧版、初始重叠或固定点冲突等情况可能只留有日志。"
INVALID = "首错现场复核失败。请检查原始输入、状态与现场文件是否完整且属于同一任务。"
RECORD = "contact-failure.bin"


def explain(message):
    """Translate review labels without changing worker output or object names."""
    return tr(message) if message in (STALE, CHANGED, MISSING, INVALID) else message


def require(ok):
    if not ok:
        raise ValueError(INVALID)


def stamp(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


class Entry(NamedTuple):
    job: str
    cloth: str
    fingerprint: str
    time_ns: int
    message: str
    recorded: bool
    request_hash: str = ""

    def label(self):
        date = datetime.fromtimestamp(self.time_ns / 1.e9).strftime("%m-%d %H:%M:%S")
        kind = tr("联合") if self.request_hash else tr("单件")
        return "{}  ·  {} {}  ·  {}".format(date, kind, self.job[:8], tr("有现场") if self.recorded else tr("仅状态"))


def discover(directory, doc, uid):
    """An entry is a candidate only. No numeric claim until the worker confirms it."""
    if (doc.get("backend") != "uipc.cuda" or doc.get("clothId") != uid
            or doc.get("jobId") != directory.name or not re.fullmatch("[a-f0-9]{32}", directory.name)
            or (directory / "result.json").exists()):
        return None
    return candidate(directory, uid, doc["inputHash"])


def candidate(directory, uid, fingerprint, request_hash=""):
    path = directory / "status.json"
    sample = directory / "simulation" if request_hash else directory
    try:
        size, modified, _ = stamp(path)
        if size > 65536:
            return None
        state = scene.read_json(path)
        if state.get("phase") != "failed" or not isinstance(state.get("message"), str):
            return None
        return Entry(directory.name, uid, fingerprint, modified, state["message"],
                     (sample / RECORD).is_file(), request_hash)
    except ERRORS:
        return None


class History:
    def __init__(self, entries):
        owner = scene.current()
        self.owner = handle(owner)
        self.uid = cmds.ls(owner, uuid=True)[0]
        self.project = scene.project()
        self.entries = sorted(entries, key=lambda e: (e.time_ns, e.job), reverse=True)
        self.verify()
        if not self.entries or any(e.cloth != self.uid for e in self.entries):
            raise ValueError(STALE)

    def verify(self):
        owner = node_name(self.owner)
        if (not owner or scene.current() != owner or scene.project() != self.project
                or cmds.ls(owner, uuid=True) != [self.uid]):
            raise ValueError(STALE)


class Source:
    def __init__(self, history, entry):
        history.verify()
        require(entry in history.entries and re.fullmatch("[a-f0-9]{32}", entry.job))
        self.history, self.entry = history, entry
        self.root = history.project / "cache" / "pyrrha" / entry.job
        self.pair = None
        self.directory = self.root
        if entry.request_hash:
            from .layer_failure import Capture
            if not entry.recorded:
                raise ValueError(MISSING)
            self.pair = Capture(self.root, entry)
            self.directory = self.root / "simulation"
        self.path = self.root / ("pair.json" if self.pair else "job.json")
        self.record = self.directory / RECORD
        self.status = self.directory / "status.json"
        self._check_directory()
        self.doc = scene.read_json(self.directory / "job.json")
        if not self.pair and discover(self.directory, self.doc, history.uid) != entry:
            raise ValueError(CHANGED)
        if not entry.recorded:
            raise ValueError(MISSING)
        self.state = scene.read_json(self.status)
        self.stamps = self._stamps()

    def _check_directory(self):
        wanted = self.history.project.resolve() / "cache" / "pyrrha" / self.entry.job
        require(self.root.resolve() == wanted)
        if self.pair:
            wanted = wanted / "simulation"
            self.pair.check_paths()
        require(self.directory.resolve() == wanted)
        for path in (self.directory / "job.json", self.record, self.status, self.directory / "input"):
            require(path.resolve() == wanted / path.name)

    def _stamps(self):
        if (self.directory / "result.json").exists():
            raise ValueError(CHANGED)
        inputs = sorted((self.directory / "input").glob("*.bin"))
        require(all(p.resolve() == self.directory.resolve() / "input" / p.name for p in inputs))
        main = tuple((p.name, stamp(p)) for p in [self.path, self.status, self.record] + inputs)
        return main + (self.pair.stamps() if self.pair else ())

    def verify(self):
        self.history.verify()
        self._check_directory()
        if self._stamps() != self.stamps:
            raise ValueError(CHANGED)

    def check_record(self, event):
        # Only read the short header and the footer on the UI thread. The worker
        # checks the digest of the full stream and reconstructs the metadata.
        require(re.fullmatch("[0-9a-f]{64}", event["recordSha256"]))
        with self.record.open("rb") as stream:
            prefix = stream.read(16)
            require(len(prefix) == 16)
            magic, step, size = struct.unpack("<8sII", prefix)
            require(magic == b"PYRFAIL1" and step == event["failure"]["step"] and 0 < size <= 1 << 20)
            raw = stream.read(size)
            require(len(raw) == size and json.loads(raw) == event["failure"])
            stream.seek(-64, 2)
            require(stream.read(64) == event["recordSha256"].encode("ascii"))
        return 16 + size


def integer(value, start, end):
    return type(value) is int and start <= value < end


def number(value, expected=None):
    require(type(value) in (int, float) and math.isfinite(value))
    if expected is not None:
        require(math.isclose(value, expected, rel_tol=1.e-12, abs_tol=1.e-12))
    else:
        require(value >= 0)


def thickness(sample, face):
    if "secondFaceBase" in sample and face >= sample["secondFaceBase"]:
        return sample["secondThicknessMm"]
    return sample["thicknessMm"]


def required(item, which):
    if which == "proxy" and "proxyRequiredMm" in item:
        return item["proxyRequiredMm"]
    return item["requiredMm"]


def _body(item, original, sample):
    for key in ("id", "topologyHash"):
        require(item[key] == original[key])
    require(item["vertices"] == original["vertexCount"] and item["triangles"] == original["faceCount"])
    require(integer(item["trackingVertex"], 0, item["vertices"]))
    number(item["trackingMm"])
    number(item["radiusMm"], original["radius"] * 1000)
    require(("proxyRequiredMm" in item) == (sample["schemaVersion"] == 2))
    tracking = item["trackingMm"] > sample["trackingLimitMm"]
    failed = tracking
    for which in ("target", "proxy"):
        pair = item[which]
        require(integer(pair["clothFace"], 0, sample["triangles"]))
        require(integer(pair["colliderFace"], 0, item["triangles"]))
        number(pair["distanceMm"])
        limit = required(item, which)
        number(limit, item["radiusMm"] + thickness(sample, pair["clothFace"]) / 2)
        number(pair["marginMm"], pair["distanceMm"] - limit)
        failed |= pair["marginMm"] < -sample["toleranceMm"]
    require(item["failed"] is failed)
    return ("tracking" if tracking else "clearance") if failed else None


def verify_report(source, event):
    try:
        require(event["phase"] == "complete" and integer(event["schemaVersion"], 1, 2))
        doc, state, data = source.doc, source.state, event["failure"]
        require(state["phase"] == "failed" and data["message"] == state["message"])
        for field in ("jobId", "clothId", "inputHash", "topologyHash", "startFrame", "endFrame", "fps"):
            require(data[field] == doc[field])
        require(data["vertices"] == doc["vertexCount"] and data["triangles"] == doc["triangles"]["shape"][0])
        params = doc["physics"]
        version = data["schemaVersion"]
        require(integer(version, 1, 3) and version == (2 if "secondMaterial" in params else 1))
        if version == 2:
            other = params["secondMaterial"]
            require(source.pair and integer(data["secondFaceBase"], 1, data["triangles"]))
            require(data["secondFaceBase"] == other["faceBase"])
            number(data["secondThicknessMm"], other["thickness"] * 1000)
        else:
            require("secondFaceBase" not in data and "secondThicknessMm" not in data)
        count = data["endFrame"] - data["startFrame"]
        sub, step = data["substeps"], data["step"]
        require(integer(sub, 1, 129) and sub == params["substeps"] and integer(step, 1, count * sub + 1))
        require(state["total"] == count + 1 and state["completed"] == (step - 1) // sub + 1)
        number(data["frame"], data["startFrame"] + step / sub)
        number(data["thicknessMm"], params["material"]["thickness"] * 1000)
        require(data["trackingLimitMm"] == .5 and data["toleranceMm"] == .001)
        bodies = data["colliders"]
        require(isinstance(bodies, list) and len(bodies) == len(params["colliders"]))
        require(integer(data["failedIndex"], 0, len(bodies)))
        first = None
        vertices = data["vertices"]
        for index, (item, original) in enumerate(zip(bodies, params["colliders"])):
            reason = _body(item, original, data)
            vertices += 2 * item["vertices"]
            if first is None and reason:
                first = index, reason
        require(first == (data["failedIndex"], data["reason"]))
        if source.pair:
            source.pair.validate(event, doc, state)
        else:
            require("layers" not in event)
        offset = source.check_record(event)
        require(source.record.stat().st_size == offset + vertices * 12 + 64)
    except ERRORS:
        raise ValueError(INVALID) from None


def group_options(event):
    if "layers" not in event:
        return {}
    return {k: event["layers"][k] for k in ("groupId", "requestSha256")}


def same_record(event, parent):
    require(event["failure"] == parent["failure"] and event["recordSha256"] == parent["recordSha256"])
    require(("layers" in event) == ("layers" in parent) and event.get("layers") == parent.get("layers"))


class Review(ReadOnlyReview):
    mode = "contact-failure"
    limit = 2 << 20

    @property
    def invalid(self):
        return tr(INVALID)

    @property
    def verifying(self):
        return tr("正在校验原任务与首错现场，重新测量各碰撞体…")

    def validate(self, result):
        verify_report(self.source, result)
