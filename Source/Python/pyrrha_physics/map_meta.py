"""References, receipts and ordered progress for motion texture packages."""
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from pathlib import Path
from uuid import UUID

from . import clip_meta
from .atlas_meta import current, integer, require, token
from .i18n import tr


@dataclass(frozen=True)
class Ref:
    project: Path
    id: str
    stamp: str

    @property
    def folder(self):
        return self.project / "data" / "pyrrha" / "clipMaps" / token(self.id, 32)

    def check(self):
        require(self.project == current(), tr("请选择当前工程的连续贴图。"))
        require(clip_meta.stamp(self.project, self.folder / "motion.sha256") == token(self.stamp),
                tr("贴图清单已变更，请重新选择并复算。"))


def catalog():
    return clip_meta.discover("clipMaps", "motion.sha256", Ref)


def program():
    from .baking import executable
    return Path(executable())


def signature(exe):
    with exe.open("rb") as stream:
        digest = sha256()
        for block in iter(lambda:stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_args(ref):
    return ["inspect-motion-index", "--project", str(ref.project), "--id", ref.id, "--batch", ref.stamp]


def receiver(project, key, expected):
    folder = project / "data" / "pyrrha" / "clipReceivers" / token(key, 32)
    require(clip_meta.stamp(project, folder / "receiver.sha256") == token(expected),
            tr("预览采集已变更，请重新检查。"))
    return folder


def sources(root, report):
    clip_meta.Ref(root, report["clipId"], report["clipSha256"]).check()
    clip_meta.snapshot(root, report["snapshotId"], report["snapshotSha256"])
    return receiver(root, report["receiverId"], report["receiverSha256"])


def report_check(doc):
    first, last = integer(doc["firstFrame"]), integer(doc["lastFrame"])
    count, steps = integer(doc["count"]), integer(doc["substeps"])
    require(doc["format"] == "pyrrha.clipMapReview" and integer(doc["version"]) == 1
            and 2 <= count == last-first+1 <= 4096 and 1 <= steps <= 128
            and steps*(count-1) <= 16384 and doc["source"]["backend"] == "uipc.cuda"
            and doc["template"]["kind"] == "mesh" and doc["template"]["uvSet"]
            and type(doc["fps"]) in (float, int) and 0 < doc["fps"] < 100000,
            tr("贴图采样区间、来源或格式无效。"))
    for key in ("snapshot", "receiver", "clip"):
        token(doc[key+"Id"], 32)
        token(doc[key+"Sha256"])
    token(doc["samplesSha256"])
    token(doc["source"]["jobId"], 32)
    for value in (doc["previewId"], doc["readerId"], doc["template"]["shapeId"],
                  doc["source"]["shapeId"], doc["source"]["clothId"], doc["source"]["cacheId"]):
        require(type(value) is str and str(UUID(value)) == value.lower(), tr("场景节点编号无效。"))
    require(type(doc["template"]["uvSet"]) is str and len(doc["template"]["uvSet"]) <= 1024,
            tr("UV 集名称无效。"))
    tex = doc["texture"]
    w, h, bits = (integer(tex[k]) for k in ("width", "height", "bits"))
    green = "negativeBitangent" if tex["invertGreen"] else "bitangent"
    require(1 <= w <= 8192 and 1 <= h <= 8192 and bits in (8, 16)
            and type(tex["invertGreen"]) is bool and 0 <= integer(tex["padding"]) <= 64
            and type(tex["deviationMm"]) in (float, int) and 0 < tex["deviationMm"]
            and isfinite(tex["deviationMm"]) and doc["colorSpace"] == "linear"
            and doc["origin"] == "upperLeft" and integer(doc["paddingDigits"]) == 4
            and integer(doc["fileFrameStart"]) == 1
            and doc["normalChannels"] == ["tangent", green, "normal"]
            and doc["riskChannels"] == ["covered", "nonPositiveZ", "beyondThreshold"]
            and doc["deviationBytes"] == w*h*count*4
            and doc["uncompressedBytes"] == w*h*count*(7 + 3*bits//8), tr("贴图通道或尺寸不匹配。"))
    covered = integer(doc["mapping"]["covered"])
    require(0 < covered <= w*h, tr("贴图覆盖像素无效。"))
    if "seamPadding" in doc:
        seam = doc["seamPadding"]
        require(type(seam) is dict and set(seam) == {"algorithm", "version", "pixels"}
                and seam["algorithm"] == "cutLinear" and integer(seam["version"]) == 1
                and tex["padding"] > 0 and integer(doc["mapping"]["seams"]) > 0
                and 0 < integer(seam["pixels"]) <= integer(doc["mapping"]["padded"]) <= w*h-covered,
                tr("无法核对 UV 切缝补样方式或像素数量。"))
    for name in ("beyondThreshold", "nonPositiveZ", "opposedNormals", "maxAngleDegrees", "maxDistanceMm"):
        peak = doc["peaks"][name]
        value = peak["value"]
        require(first <= integer(peak["frame"]) <= last and type(value) in (int, float)
                and isfinite(value) and value >= 0 and
                (value <= 180 if name == "maxAngleDegrees" else
                 name == "maxDistanceMm" or integer(value) <= covered), tr("风险统计不完整。"))


def check_summary(row, ref):
    require(row["phase"] == "summary" and row["verified"] is False
            and row["id"] == ref.id and row["batchSha256"] == ref.stamp, tr("贴图摘要与所选记录不符。"))
    token(row["reviewSha256"])
    report_check(row["report"])
    return sources(ref.project, row["report"])


def _progress(mode, first, count):
    yield "validating", 0, 0, 0
    yield "mapping", 0, count, first
    yield "rasterizing", 0, count, first
    phase = dict(inspect="inspectingMotion", render="renderingMotion", verify="checkingMotion")[mode]
    for i in range(count):
        yield phase, i, count, first+i
    if mode == "inspect":
        return
    if mode == "verify":
        yield "checkingFit", 0, count, first
        for i in range(1, count+1):
            yield "checkingFit", i, count, first+i-1
    for i in range(count):
        yield "checkingFiles", i, count, first+i
    yield "verifiedMotion" if mode == "verify" else "publishingMotion", count, count, first+count-1


class Timeline:
    def __init__(self, mode, first, count):
        self.mode = mode
        self._rows = _progress(mode, first, count)
        self.done = False

    def feed(self, row):
        expected = next(self._rows, None)
        require(not self.done, tr("连续贴图任务重复完成。"))
        if expected is None:
            require(row["phase"] == "complete" and row["verified"] is (self.mode == "verify"),
                    tr("连续贴图回执不完整。"))
            token(row["reviewSha256"])
            if self.mode != "inspect":
                token(row["id"], 32)
                token(row["batchSha256"])
                require(type(row["bytes"]) is int and row["bytes"] > 0, tr("贴图文件大小错误。"))
            self.done = True
            return
        actual = (row["phase"], integer(row["completed"]), integer(row["total"]), integer(row["frame"]))
        require(expected == actual, tr("连续贴图进度与采样区间不符。"))
