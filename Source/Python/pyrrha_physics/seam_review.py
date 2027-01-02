"""Ordered chain capture and checked seam preview. No write path to the binding."""
import json
import math

from maya import cmds
from maya.api import OpenMaya as om

from . import mesh_review
from .i18n import tr
from .locate import handle, node_name
from .recorded_source import RecordedSource
from .review_process import ERRORS, ReadOnlyReview
from .support import add_components


class Source:
    def __init__(self, flags):
        self.flags = dict(flags)
        self.node = handle(flags["stitch"]) if "stitch" in flags else None
        self.raw = cmds.pyrPreviewStitch(**flags)
        self.binding = binding = json.loads(self.raw)
        self.a = mesh_review.Source(binding["a"]["cloth"])
        self.b = (self.a if binding["a"]["clothId"] == binding["b"]["clothId"]
                  else mesh_review.Source(binding["b"]["cloth"]))
        for side, owner in (("a", self.a), ("b", self.b)):
            if (owner.info["clothId"] != binding[side]["clothId"]
                    or owner.info["topologyHash"] != binding[side]["topology"]
                    or owner.info["start"] != self.a.info["start"]):
                raise ValueError(tr("请检查两侧布料和拓扑，必要时重建缝线。"))
        self.version = None

    @property
    def path(self):
        return self.version.path if self.version else "-"

    def current(self):
        try:
            if not self.a.current() or not self.b.current():
                return False
            if self.version and not self.version.current():
                return False
            if not math.isclose(cmds.currentTime(q=True), self.binding["frame"], abs_tol=1e-7):
                return False
            if self.node is not None:
                node = node_name(self.node)
                if node != self.flags["stitch"]:
                    return False
                values = ("enabled", "reverseB", "stiffness", "gapMm", "delayFrames",
                          "closeFrames", "zipFrames", "holdFrames")
                b = self.binding
                expected = (b["enabled"], b["reverse"], b["stiffness"], 1000*b["gap"],
                            b["delay"], b["close"], b["zip"], b["hold"])
                if any(not math.isclose(cmds.getAttr(node+"."+key), value, rel_tol=1.e-13)
                       for key, value in zip(values, expected)):
                    return False
            return True
        except ERRORS:
            return False

    def verify(self):
        if not self.current() or cmds.pyrPreviewStitch(**self.flags) != self.raw:
            raise ValueError(tr("预览或场景已改变，请重新检查。"))
        self.a.verify()
        if self.b is not self.a:
            self.b.verify()
        if self.version:
            self.version.verify()
            self._verify_pair(self.version)

    def _verify_pair(self, version):
        if self.a is not self.b:
            peer = self.b if self.a.info["clothId"] == version.identity else self.a
            version.verify_peer(node_name(peer.cloth), peer.info)

    def mounted(self, first, last):
        if not self.binding["saved"] or not self.binding["enabled"]:
            raise ValueError(tr("请核对缝线和已挂载版本。"))
        result = RecordedSource()
        owners = (self.a, self.b)
        if (result.identity not in [m.info["clothId"] for m in owners]
                or not result.start <= first <= last <= result.end or last-first >= 4096):
            raise ValueError(tr("请核对缝线和已挂载版本。"))
        self._verify_pair(result)
        self.version = result
        return dict(manifestSha256=result.digest, clothId=result.identity, outputHash=result.checksum,
                    topologyHash=result.topology, first=first, last=last)

    def point(self, key, selected):
        mesh = self.a if key == "a" else self.b
        ids = self.binding[key]["ids"]
        points = mesh.read(om.MFn.kMeshVertComponent) if selected is None else [selected]
        if len(points) != 1 or points[0] not in ids[1:-1]:
            raise ValueError(tr("请在每侧各选一个内部原顶点。"))
        return points[0]

    def locate(self, t, key, temporary):
        self.verify()
        selection = om.MSelectionList()
        for side, mesh in (("a", self.a), ("b", self.b)):
            if side != key:
                continue
            vertices = [t[1]] if t[5] == (side=="b") else list(dict.fromkeys(t[2:4]))
            add_components(selection, mesh.info["result"], vertices, om.MFn.kMeshVertComponent)
        temporary.show(selection)


class Review(ReadOnlyReview):
    mode = "seam"
    limit = 96 << 20

    def __init__(self, source, options, frames=None):
        super().__init__(source)
        self.options = options
        self.frames = frames

    @property
    def verifying(self):
        return tr("正在校验全部缓存帧…" if self.frames else "正在预览…")

    @property
    def invalid(self):
        return tr("请核对缝线和已挂载版本。" if self.frames else "请核对两侧边链、方向和标志点。")

    def payload(self):
        s = self.source
        s.version = None
        s.verify()
        doc = dict(schemaVersion=1, start=s.a.info["start"], options=self.options)
        if self.frames:
            doc["version"] = s.mounted(*self.frames)
        parts = [json.dumps(doc, allow_nan=False, separators=(",", ":")).encode()[:-1],
                 b',"binding":',s.raw.encode(),b',"mesh":',s.a.snapshot()]
        if s.b is not s.a:
            parts.extend([b',"other":',s.b.snapshot()])
        parts.append(b'}')
        return b''.join(parts)

    def validate(self, r):
        s, b = self.source, self.source.binding
        if (r["schemaVersion"] != 1 or r["stampA"] != s.a.info["stamp"] or r["stampB"] != s.b.info["stamp"]
                or r["id"] != b["id"] or r["reverse"] != (self.options["flip"] != b["reverse"])
                or r["trial"] != bool(self.options["flip"] or self.options["marks"])
                or r["saved"] != b["saved"] or r["enabled"] != b["enabled"]
                or ("gaps" in r) != bool(self.frames) or ("locked" in self.options) != ("choices" in r)
                or not 1 <= len(r["lines"]) <= 250000):
            raise ValueError(self.invalid)
        for i, line in enumerate(r["lines"]):
            if (len(line) != 15 or line[0] != i or not 0 <= line[4] <= 1 or not 0 <= line[6] <= 1
                    or line[9] < 1 or line[10] < line[9] or not 0 <= line[7] < math.inf
                    or any(not 0 <= value <= 1 for value in line[11:])):
                raise ValueError(self.invalid)
        if self.frames:
            g = r["gaps"]
            if (r["trial"] or g["job"] != s.version.job or g["hash"] != s.version.checksum
                    or (g["first"],g["last"]) != self.frames
                    or not len(g["maxMm"]) == len(g["frame"]) == len(r["lines"])):
                raise ValueError(self.invalid)
        if "choices" in r:
            if [c["method"] for c in r["choices"]] != ["long","short","split","scatter"]:
                raise ValueError(self.invalid)
            for c in r["choices"]:
                for side in (("a","b") if s.a is not s.b else ("a",)):
                    view = c[side]["view"]
                    if view["width"] != 1440 or view["height"] != 768 or len(view["image"]) != 1440*768:
                        raise ValueError(self.invalid)
