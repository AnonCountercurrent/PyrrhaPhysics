"""Read only the recorded Grab channel, with no live painting or key values."""
import json
import math

from maya import cmds
from . import scene
from .recorded_source import RecordedSource
from .i18n import tr
from .locate import handle, node_name
from .review_process import ERRORS, ReadOnlyReview


class Source(RecordedSource):
    def __init__(self, node):
        self.channel = handle(node)
        self.uid = cmds.ls(node, uuid=True)[0]
        super().__init__()
        self.physics = self.document.get("physics", {})
        drives = self.physics.get("drives", [])
        if not any(d["id"] == self.uid and d["kind"] == "grab" for d in drives):
            raise ValueError(tr("请核对绑定、所选顶点、固定点及当前版本的帧段。"))
        self.bodies = tuple(row["id"] for row in self.physics.get("colliders", []))
        self.substeps = self.physics["substeps"]
        self.rate = self.substeps if "subframePositions" in self.document else 1

    def current(self):
        if not super().current():
            return False
        try:
            node = node_name(self.channel)
            return (node in scene.constraints(node_name(self.owner))
                    and cmds.ls(node, uuid=True) == [self.uid]
                    and cmds.getAttr(node+".constraintType", asString=True) == "Grab")
        except ERRORS:
            return False

    def query(self, vertex, first, last, body="", band=.5, detail=False):
        self.verify()
        if (not self.start <= first <= last <= self.end or (last-first)*self.rate >= 4096
                or not 0 <= vertex < self.count or (body and body not in self.bodies)
                or not math.isfinite(band) or not 0 <= band <= 1.e6):
            raise ValueError(tr("请缩短帧段，最多检查 4096 个样本。"))
        return dict(schemaVersion=1, manifestSha256=self.digest, clothId=self.identity,
                    outputHash=self.checksum, topologyHash=self.topology, channel=self.uid,
                    body=body, vertex=vertex, first=first, last=last, bandMm=band, detailOnly=detail)


class Review(ReadOnlyReview):
    mode = "grip"
    limit = 24 << 20

    def __init__(self, source, request):
        super().__init__(source)
        self.request = request

    def payload(self):
        return json.dumps(self.request, allow_nan=False).encode("utf-8")

    def validate(self, report):
        q = self.request
        s = self.source
        rows = report["timeline"]
        ids = [p["vertex"] for p in report["points"]]
        n = len(rows)
        expected = (q["last"]-q["first"])*s.rate + 1
        step = (q["first"]-s.start)*s.substeps
        stride = s.substeps//s.rate
        if (report["phase"] != "complete" or report["schemaVersion"] != 1 or report["request"] != q
                or report["jobId"] != s.job or report["inputHash"] != s.input_hash
                or report["start"] != s.start or report["end"] != s.end or report["substeps"] != s.substeps
                or report["stride"] != stride or n != expected or not 1 <= n <= 4096
                or report["surface"] not in ("frames", "missing", "unselected")
                or (report["surface"] == "unselected") != (not q["body"])
                or report["surfaceSamples"] != (q["last"]-q["first"]+1 if report["surface"] == "frames" else 0)
                or not ids or ids != sorted(set(ids)) or ids[0] < 0 or ids[-1] >= s.count
                or report["vertex"] not in ids or report["pointCount"] > s.count
                or (q["detailOnly"] and ids != [q["vertex"]])
                or (not q["detailOnly"] and len(ids) != report["pointCount"])
                or (q["vertex"] in ids and report["vertex"] != q["vertex"])):
            raise ValueError(self.invalid)
        for i, row in enumerate(rows):
            has_body = report["surface"] == "frames" and i % s.rate == 0
            if (row["step"] != step+i*stride or not 0 <= row["strength"] <= 1
                    or ("contact" in row) != has_body
                    or ("errorMm" in row) != (row["strength"] > 0)
                    or ("nearCount" in row) != (has_body and not q["detailOnly"])
                    or not 0 <= row.get("nearCount", 0) <= report["pointCount"]):
                raise ValueError(self.invalid)
        if (report["activeSamples"] != sum(r["strength"] > 0 for r in rows)
                or report["fullSamples"] != sum(r["strength"] == 1 for r in rows)):
            raise ValueError(self.invalid)
