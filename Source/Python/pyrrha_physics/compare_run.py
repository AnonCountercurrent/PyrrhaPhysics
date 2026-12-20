"""Read-only comparison of one mounted result with a second published version."""
from array import array
from hashlib import sha256
import json
import math

from . import layer_result, motion, scene
from .review_process import ERRORS, ReadOnlyReview

STALE = "衣件、场景或缓存已变化。请刷新后重新打开版本比较。"


def require(valid, reason="比较报告与所选版本或帧数据不一致。"):
    if not valid:
        raise ValueError(reason)


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


class Version:
    """Keep only small fields from discovery, never the per-frame hashes."""
    def __init__(self, doc):
        self.job = doc["jobId"]
        self.start, self.end = doc["startFrame"], doc["endFrame"]
        self.fps, self.count = doc["fps"], doc["vertexCount"]
        self.topology = doc["topologyHash"]
        self.cloth = doc["clothId"]
        self.info = {k: doc[k] for k in ("jobId", "backend", "startFrame", "endFrame",
                                         "outputHash", "inputHash")}
        layers = doc.get("layers", {})
        self.peer = layers.get("peerJob")
        self.info.update(groupId=layers.get("groupId"), combinedInputHash=layers.get("combinedInputHash"))
        require(layer_result.valid_id(self.job) and type(self.start) is int and type(self.end) is int
                and 0 <= self.end-self.start < 1000000 and type(self.count) is int
                and number(self.fps) and self.fps > 0, STALE)

    def compatible(self, source):
        return (self.job != source.job and self.cloth == source.identity
                and self.topology == source.topology and self.count == source.count
                and self.fps == source.fps and self.start <= source.end and source.start <= self.end)

    def label(self, name):
        kind = "联合" if self.peer else ("单件" if self.info["backend"] == "uipc.cuda" else "诊断")
        return "{}   {}   F{} – {}   ·   {}".format(name, kind, self.start, self.end, self.job[:10])

    def files(self, root):
        for job in [self.job, self.peer] if self.peer else [self.job]:
            yield root/job/"result.json"
            yield root/job/"output"/"positions.bin"
        if self.peer:
            for name in ("complete.json", "mapping.json"):
                yield root/self.info["groupId"]/name


class Pair:
    def __init__(self, source, a, b):
        self.mounted, self.path = source, source.path
        require(source.job == a.job and b.compatible(source), STALE)
        self.start, self.end = max(a.start, b.start), min(a.end, b.end)
        self.files = [p for version in (a, b) for p in version.files(self.path.parent.parent)]
        self.stamps = self._stamps()
        self.a, self.b = self._read(a), self._read(b)
        require(self.a["manifestSha256"] == source.digest, STALE)
        self.verify()

    def _read(self, version):
        path = self.path.parent.parent/version.job/"result.json"
        value = Version(scene.result_summary(path, self.mounted.identity))
        require(vars(value) == vars(version), STALE)
        return dict(version.info, manifestSha256=sha256(path.read_bytes()).hexdigest())

    def _stamps(self):
        return tuple(motion._stamp(p) for p in self.files)

    def current(self):
        try:
            return self.mounted.current() and self._stamps() == self.stamps
        except ERRORS:
            return False

    def verify(self):
        require(self.current(), STALE)
        self.mounted.verify()

    def locate(self, frame, vertex):
        require(self.current() and self.start <= frame <= self.end, STALE)
        self.mounted.locate(frame, vertex)


class Review(ReadOnlyReview):
    """Build bounded columns while reading. Only expose them after a checked final event."""
    live = set()
    mode = "compare"

    def __init__(self, pair, threshold):
        super().__init__(pair)
        require(number(threshold))
        self.threshold = threshold
        self.verified = 0
        self.peak, self.p95, self.rms = array("d"), array("d"), array("d")
        self.vertex, self.over = array("I"), array("I")
        self.worst = self.first = None
        self.frames_over = 0

    def payload(self):
        a, b = self.source.a, self.source.b
        doc = dict(schemaVersion=1, clothId=self.source.mounted.identity, thresholdMm=self.threshold,
                   jobId=a["jobId"], otherJobId=b["jobId"], manifestSha256=a["manifestSha256"],
                   otherManifestSha256=b["manifestSha256"])
        return json.dumps(doc, allow_nan=False).encode("utf-8")

    def describe(self, item):
        if item["phase"] == "verifying":
            require(type(item["index"]) is int and item["index"] == self.verified < 2)
            self.verified += 1
            return "正在校验版本 {} 及关联文件…".format("AB"[self.verified-1])
        require(item["phase"] == "comparing" and self.verified == 2)
        rows = item["rows"]
        last = self.source.start + len(self.peak) + len(rows) - 1
        require(isinstance(rows, list) and 1 <= len(rows) <= 128 and type(item["last"]) is int
                and last == item["last"] <= self.source.end)
        for row in rows:
            self.append(row)
        return "正在比较 F{} / F{}…".format(last, self.source.end)

    def append(self, row):
        require(isinstance(row, list) and len(row) == 5)
        peak, vertex, p95, rms, over = row
        count = self.source.mounted.count
        require(number(peak) and number(p95) and number(rms) and p95 <= peak
                and rms <= peak * (1+1.e-8) and type(vertex) is int and 0 <= vertex < count
                and type(over) is int and 0 <= over <= count and bool(over) == (peak > self.threshold))
        frame = self.source.start + len(self.peak)
        if over:
            self.frames_over += 1
            if self.first is None:
                self.first = frame
        if self.worst is None or peak > self.worst["mm"]:
            self.worst = dict(frame=frame, vertex=vertex, mm=peak)
        self.peak.append(peak)
        self.vertex.append(vertex)
        self.p95.append(p95)
        self.rms.append(rms)
        self.over.append(over)

    def validate(self, result):
        pair = self.source
        src = pair.mounted
        same = pair.a["inputHash"] == pair.b["inputHash"]
        combined = pair.a["combinedInputHash"] == pair.b["combinedInputHash"]
        require(self.verified == 2 and len(self.peak) == pair.end-pair.start+1)
        expected = dict(phase="complete", schemaVersion=1, a=pair.a, b=pair.b,
                        clothId=src.identity, topologyHash=src.topology, vertices=src.count,
                        startFrame=pair.start, endFrame=pair.end, fps=src.fps,
                        sameMemberInput=same, sameSolveInput=same and combined,
                        firstOver=self.first, framesOver=self.frames_over,
                        thresholdMm=self.threshold, worst=self.worst)
        require(result == expected and type(result["sameMemberInput"]) is bool
                and type(result["sameSolveInput"]) is bool and number(result["thresholdMm"])
                and number(result["fps"]) and number(result["worst"]["mm"])
                and all(type(result[k]) is int for k in
                        ("startFrame", "endFrame", "schemaVersion", "framesOver", "vertices"))
                and (self.first is None or type(result["firstOver"]) is int)
                and all(type(result["worst"][k]) is int for k in ("frame", "vertex"))
                and all(type(result[m][k]) is int for m in ("a", "b") for k in ("startFrame", "endFrame")))
