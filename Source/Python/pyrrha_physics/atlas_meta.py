"""Bounded project metadata. Catalog entries still need the native worker's full checks."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from .i18n import tr


def require(ok, message):
    if not ok:
        raise ValueError(message)


def token(value, size=64):
    require(type(value) is str and len(value) == size and
            not set(value).difference("0123456789abcdef"), tr("编号或摘要格式错误。"))
    return value


def names(items, low=1, high=16):
    require(not isinstance(items, (str, bytes)), tr("请提供名称列表。"))
    items = tuple(items)
    for name in items:
        require(isinstance(name, str) and 0 < len(name.encode("utf8")) <= 128 and
                name.strip() == name and "/" not in name and "\\" not in name and
                all(ord(ch) >= 32 and ord(ch) != 127 for ch in name), tr("姿势或区域名无效。"))
    require(low <= len(items) <= high and len(set(items)) == len(items), tr("名称重复或数量超限。"))
    return items


def integer(frame):
    require(type(frame) is int and -2**31 <= frame < 2**31, tr("帧号必须是 32 位整数。"))
    return frame


def current(project=None):
    if project is None:
        from .scene import project as maya_project
        project = maya_project()
    return Path(project).resolve(strict=True)


def plain(root, path):
    part = root
    for name in path.relative_to(root).parts:
        require(name not in ("..", "."), tr("路径超出工程。"))
        part = part / name
        info = os.lstat(str(part))
        require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and not stat.S_ISLNK(info.st_mode), tr("路径包含重定向。"))
    require(path.resolve(strict=True) == path, tr("文件指向了其他位置。"))
    return path


def _block(root, path, maximum):
    path = plain(root, path)
    require(path.is_file() and path.stat().st_size <= maximum, tr("清单类型或大小错误。"))
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    require(len(data) <= maximum, tr("清单过大。"))
    return data


def _object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), tr("清单键重复。"))
    return obj


def _invalid(value):
    raise ValueError(tr("无效的数值 {}").format(value))


def read(root, path, kind, maximum, expected=None):
    data = _block(root, path, maximum << 20)
    stamp = sha256(data).hexdigest()
    side = _block(root, path.with_suffix(".sha256"), 65)
    require(side == (stamp + "\n").encode("ascii") and (expected is None or stamp == expected),
            tr("文件已改变，请重新检查。"))
    doc = json.loads(data.decode("utf8"), object_pairs_hook=_object, parse_constant=_invalid)
    versions = (1, 2) if kind == "normalMixOutput" else (1,)
    require(doc["format"] == "pyrrha." + kind and type(doc["version"]) is int and
            doc["version"] in versions, tr("清单版本或格式不符。"))
    return doc, stamp


def write(root, branch, file, request, maximum, version=1):
    require(root == current(), tr("请切回原工程。"))
    key = uuid4().hex
    doc = dict(request, id=key, version=version)
    data = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf8")
    require(len(data) <= maximum << 20, tr("请求过大，请缩短序列或减少区域。"))
    stamp = sha256(data).hexdigest()
    folder = root
    for name in ("data", "pyrrha", branch):
        folder = folder / name
        folder.mkdir(exist_ok=True)
        plain(root, folder)
    folder = folder / key
    folder.mkdir()
    path = plain(root, folder) / file
    with path.open("xb") as stream:
        stream.write(data)
    with path.with_suffix(".sha256").open("xb") as stream:
        stream.write((stamp + "\n").encode("ascii"))
    return path, stamp


@dataclass(frozen=True)
class Candidate:
    project: Path
    id: str
    frame: int
    snapshot: str
    batch: str
    nodes: tuple
    layout: str
    vertices: int
    uv: str
    width: int
    height: int
    bits: int
    padding: int
    green: bool
    covered: int
    back: int
    beyond: int
    contested: int

    @property
    def shape(self):
        return self.nodes[2]

    def entry(self, name):
        return dict(name=name, frame=self.frame, snapshotId=self.id,
                    snapshotSha256=self.snapshot, batchSha256=self.batch)


def _pose_files(root, folder, record):
    name = "frame-{}".format(integer(record["frame"]))
    require(record["directory"] == name, tr("原图目录与帧号不符。"))
    path = plain(root, folder / "textures" / name)
    required = {"pose.json", "pose.sha256", "normal.png", "risk.png", "deviation.f32"}
    with os.scandir(str(path)) as entries:
        for entry in entries:
            if entry.name in required and entry.is_file(follow_symlinks=False):
                details = entry.stat(follow_symlinks=False)
                if details.st_size and not (getattr(details, "st_file_attributes", 0)
                                            & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    required.remove(entry.name)
    require(not required, tr("原图缺失或被重定向 {}").format(name))


def candidates(root, key):
    folder = root / "data" / "pyrrha" / "bakes" / token(key, 32)
    snapshot, stamp = read(root, folder / "snapshot.json", "bakeInput", 64)
    batch, digest = read(root, folder / "textures" / "batch.json", "bakeBatch", 64)
    report = batch["report"]
    capture = report["capture"]
    require(report["snapshotSha256"] == stamp and capture["id"] == key and
            {k: v for k, v in snapshot.items() if k not in ("layoutSha256", "samples")} == capture,
            tr("批次来源与快照不符。"))
    frames = tuple(integer(f) for f in capture["frames"])
    require(frames and frames == tuple(sorted(set(frames))) and
            all(tuple(x["frame"] for x in seq) == frames for seq in (
                batch["poses"], report["samples"])), tr("批次帧不完整。"))
    src, dest, tex = capture["source"], capture["receiver"], capture["texture"]
    nodes = (src["shapeId"], src["clothId"], dest["shapeId"], dest["wrapId"], dest["bindingHash"])
    layout = token(snapshot["layoutSha256"])
    result = []
    for sample, record in zip(report["samples"], batch["poses"]):
        _pose_files(root, folder, record)
        stats = sample["stats"]
        entry = Candidate(root, key, sample["frame"], stamp, digest, nodes, layout, dest["vertices"],
                          dest["uvSet"], tex["width"], tex["height"], tex["bits"], tex["padding"],
                          tex["invertGreen"], stats["covered"], stats["nonPositiveZ"],
                          stats["beyondThreshold"], stats["contestedPadding"])
        require(all(type(v) is int and v >= 0 for v in (entry.width, entry.height, entry.vertices,
                entry.bits, entry.padding, entry.covered, entry.back, entry.beyond, entry.contested))
                and 0 < entry.covered <= entry.width * entry.height and entry.bits in (8, 16)
                and type(entry.green) is bool and all(type(v) is str for v in nodes + (entry.uv,)),
                tr("快照字段无效。"))
        result.append(entry)
    return tuple(result)


@dataclass(frozen=True)
class AtlasRef:
    project: Path
    id: str
    stamp: str
    poses: tuple
    regions: tuple
    uv: str
    width: int
    height: int

    @property
    def path(self):
        return self.project / "data" / "pyrrha" / "atlases" / token(self.id, 32) / "atlas" / "atlas.json"

    def check(self):
        ref, doc = atlas_info(self.project, self.id, token(self.stamp))
        require(ref == self, tr("图层顺序或区域已变。"))
        return doc


def atlas_info(root, key, expected=None):
    path = root / "data" / "pyrrha" / "atlases" / token(key, 32) / "atlas" / "atlas.json"
    doc, stamp = read(root, path, "normalAtlas", 4, expected)
    report = doc["report"]
    require(report["id"] == key, tr("图层目录不符。"))
    packet = plain(root, path.parent / "layers.bin")
    require(packet.is_file() and packet.stat().st_size == report["archiveBytes"], tr("图层数据不完整。"))
    labels = names((p["name"] for p in report["poses"]), 2, 65)
    tex = report["material"]["texture"]
    size = integer(tex["width"]), integer(tex["height"])
    uv = report["material"]["uvSet"]
    require(min(size) > 0 and isinstance(uv, str), tr("图层尺寸或 UV 无效。"))
    return AtlasRef(root, key, stamp, labels, names(report["regions"]), uv, *size), doc


@dataclass(frozen=True)
class MixRef:
    atlas: AtlasRef
    id: str
    stamp: str

    @property
    def project(self):
        return self.atlas.project

    @property
    def path(self):
        return self.project / "data" / "pyrrha" / "mixes" / token(self.id, 32) / "textures" / "mixed.json"

    def sequence(self):
        """Project-relative first normal path and (scene frame, file extension) pairs."""
        require(self.project == current(), tr("请切回原工程。"))
        doc = self.check()
        rows = doc["outputs"]
        require(doc["version"] == 2 and doc["request"]["naming"] == "sequence" and rows and
                len(rows) == len(doc["request"]["samples"]), tr("旧版贴图请按新版序号格式重新输出。"))
        keys = []
        for i, (row, sample) in enumerate(zip(rows, doc["request"]["samples"]), 1):
            frame = integer(row["frame"])
            require(integer(row["fileFrame"]) == i and frame == integer(sample["frame"]) and
                    (not keys or keys[-1][0] < frame) and
                    row["normal"]["path"] == "normal.%04d.png" % i, tr("帧号与纹理文件不对应。"))
            keys.append((frame, i))
        first = self.path.parent / "normal.0001.png"
        return plain(self.project, first).relative_to(self.project), tuple(keys)

    def check(self):
        doc, _ = read(self.project, self.path, "normalMixOutput", 32, token(self.stamp))
        require(doc["request"]["version"] == doc["version"] and
                doc["request"]["id"] == self.id and
                doc["request"]["atlasSha256"] == self.atlas.stamp, tr("混合结果来自其他图层或请求。"))
        return doc


@dataclass(frozen=True)
class Catalog:
    poses: tuple
    atlases: tuple
    skipped: tuple


def catalog(project=None):
    """Read metadata only. Incomplete folders are included in skipped."""
    root = current(project)
    poses, atlases, skipped = [], [], []
    for branch in ("bakes", "atlases"):
        folder = root / "data" / "pyrrha" / branch
        try:
            children = sorted(plain(root, folder).iterdir(), key=lambda p: p.name)
        except FileNotFoundError:
            continue
        for child in children:
            try:
                if branch == "bakes":
                    poses.extend(candidates(root, child.name))
                else:
                    atlases.append(atlas_info(root, child.name)[0])
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
                skipped.append((branch, child.name, str(exc)))
    return Catalog(tuple(poses), tuple(atlases), tuple(skipped))
