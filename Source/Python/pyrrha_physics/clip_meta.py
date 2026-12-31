"""Small, pinned references and strict progress for native motion fits."""
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path

from .atlas_meta import current, integer, plain, require, token
from .i18n import tr


def stamp(root, path):
    plain(root, path)
    require(path.is_file() and path.stat().st_size == 65, tr("校验文件大小有变。"))
    with path.open("rb") as fp:
        raw = fp.read(66)
    require(len(raw) == 65 and raw[-1:] == b"\n", tr("校验文件不完整。"))
    return token(raw[:-1].decode("ascii"))


@dataclass(frozen=True)
class Ref:
    project: Path
    id: str
    stamp: str

    @property
    def folder(self):
        return self.project / "data" / "pyrrha" / "fitClips" / token(self.id, 32)

    def check(self):
        require(self.project == current(), tr("请选择当前工程的连续片段。"))
        require(stamp(self.project, self.folder / "clip.sha256") == token(self.stamp),
                tr("片段已变更，请重新选择并复核。"))


def inspect_args(ref):
    return ["inspect-clip", "--project", str(ref.project), "--id", ref.id, "--manifest", ref.stamp]


def catalog():
    return discover("fitClips", "clip.sha256", Ref)


def discover(branch, name, reference):
    """Read at most 65 bytes per candidate. Never approve from discovery."""
    root = current()
    base = root / "data" / "pyrrha" / branch
    if not base.exists():
        return [], 0
    rows = []
    skipped = 0
    for folder in plain(root, base).iterdir():
        if folder.name.startswith(".") and "partial" in folder.name:
            continue
        try:
            key = token(folder.name, 32)
            side = folder / name
            ref = reference(root, key, stamp(root, side))
            rows.append((side.stat().st_mtime_ns, ref))
        except (OSError, ValueError, RuntimeError):
            skipped += 1
    rows.sort(key=lambda row:(row[0], row[1].id), reverse=True)
    return [ref for _, ref in rows], skipped


def snapshot(root, key, expected):
    path = root / "data" / "pyrrha" / "bakes" / token(key, 32) / "snapshot.json"
    require(stamp(root, path.with_suffix(".sha256")) == token(expected),
            tr("采集快照已改变，请重新采集。"))
    return plain(root, path)


def options(info, first, last, correction=1.5, **settings):
    from .fit_run import options as single
    require(info["source"]["backend"] == "uipc.cuda", tr("请使用已挂载的物理解算结果。"))
    require(1 <= integer(last) - integer(first) < 4096, tr("请选择 2 至 4096 个连续整数帧。"))
    frames = info["frames"]
    require(first in frames and frames[frames.index(first):frames.index(first)+last-first+1]
            == list(range(first, last+1)), tr("请先采集完整的连续区间，不能跳帧。"))
    require(type(correction) in (int, float) and .001 <= correction <= 1.5,
            tr("子步修正上限应为 0.001 至 1.5 mm。"))
    params = single(info, first, **settings)
    require(min(params["clearanceMm"], params["budgetMm"]) >= .001, tr("间隙和位移预算至少为 0.001 mm。"))
    params.pop("frame")
    params.setdefault("refinement", "none")
    params.update(schemaVersion=2, firstFrame=first, lastFrame=last, maxCorrectionMm=correction)
    return params


def compact(params):
    small = params.copy()
    indices = small.pop("locked")
    raw = json.dumps(indices, separators=(",", ":")).encode("ascii")
    return dict(small, lockedCount=len(indices), lockedSha256=sha256(raw).hexdigest())


def receipt(doc, verified):
    result = {k:doc[k] for k in ("id", "manifestSha256", "snapshotSha256",
                                  "accepted", "firstRejectedFrame")}
    req = doc["request"]
    return dict(result, firstFrame=req["firstFrame"], lastFrame=req["lastFrame"],
                phase="complete", verified=verified)


def check_summary(doc, ref):
    require(doc["phase"] == "summary" and doc["id"] == ref.id and doc["manifestSha256"] == ref.stamp
            and integer(doc["version"]) == 2 and doc["source"]["backend"] == "uipc.cuda"
            and doc["receiver"]["kind"] == "mesh", tr("当前片段版本、摘要或接收方式不匹配。"))
    req = doc["request"]
    first, last = integer(req["firstFrame"]), integer(req["lastFrame"])
    steps = integer(doc["substeps"])
    require(integer(req["schemaVersion"]) == 2 and 1 <= steps <= 128 and 1 <= last-first < 4096
            and steps*(last-first) <= 16384 and req["refinement"] in ("none", "bind-area")
            and 0 <= integer(req["lockedCount"]) <= integer(doc["receiver"]["vertices"]),
            tr("连续片段的帧数、子步或参数无效。"))
    token(req["lockedSha256"])
    bad = doc["firstRejectedFrame"]
    require(doc["accepted"] is (bad is None) and (bad is None or first <= integer(bad) <= last),
            tr("拟合报告的拒绝帧有误。"))
    stats = doc["metrics"]

    def point(item, substep=False):
        require(first <= integer(item["frame"]) <= last-int(substep)
                and type(item["mm"]) in (int, float) and 0 <= item["mm"] and math.isfinite(item["mm"])
                and (not substep or 1 <= integer(item["substep"]) <= steps), tr("误差报告不完整。"))

    for name in ("p95", "beforeP95", "maximum", "movement"):
        point(stats[name])
    require(("motion" in stats) == doc["accepted"], tr("连续片段检查结果不完整。"))
    if doc["accepted"]:
        motion = stats["motion"]
        point(motion["correction"], True)
        point(motion["selfLower"], True)
        if motion["targetLower"] is not None:
            point(motion["targetLower"], True)
    return snapshot(ref.project, doc["snapshotId"], doc["snapshotSha256"])


class Timeline:
    """Accept exactly one consecutive pass through the worker protocol."""
    def __init__(self, key, expected, params, replay):
        self.key, self.expected, self.replay = key, expected, replay
        self.first, self.last = params["firstFrame"], params["lastFrame"]
        self.total = self.last-self.first+1
        self.completed = -1
        self.rejected = None
        self.next = "checking"

    def feed(self, row):
        phase = row["phase"]
        require(phase == self.next, tr("连续拟合进度乱序。"))
        if phase == "checking":
            self.next = "targets"
        elif phase == "targets":
            self.next = "fitting"
        elif phase == "fitting":
            require(integer(row["total"]) == self.total and
                    integer(row["completed"]) == self.completed+1, tr("拟合帧数异常。"))
            self.completed += 1
            if self.completed:
                require(integer(row["frame"]) == self.first+self.completed-1
                        and type(row["accepted"]) is bool, tr("拟合帧号或结果有误。"))
                if not row["accepted"] and self.rejected is None:
                    self.rejected = row["frame"]
            else:
                require(1 <= integer(row["workers"]) <= min(4, self.total), tr("拟合并行数异常。"))
            if self.completed == self.total:
                self.next = "comparing" if self.replay else "publishing"
        elif phase == "complete":
            require(row["id"] == self.key and row["snapshotSha256"] == self.expected
                    and row["verified"] is self.replay and row["accepted"] is (self.rejected is None)
                    and integer(row["firstFrame"]) == self.first and integer(row["lastFrame"]) == self.last
                    and (row["firstRejectedFrame"] is None if self.rejected is None
                         else integer(row["firstRejectedFrame"]) == self.rejected), tr("片段回执与拟合进度不符。"))
            token(row["manifestSha256"])
            self.next = None
        else:
            self.next = "complete"
