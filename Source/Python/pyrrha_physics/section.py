"""Bind cross-sections to a verified diagnostic, its exact witness and original surface IDs."""
import json
import math

from .i18n import tr
from . import failure
from .failure import require, integer, number

MODES = ("target", "proxy", "tracking")
KINDS = ("cut", "tangent", "edge", "coplanar")
INVALID = "剖面复核失败。请核对原任务和首错记录，或缩小截取范围。"


def options(event, index, mode, angle, radius):
    report = event["failure"]
    require(integer(index, 0, len(report["colliders"])) and mode in MODES)
    require(integer(angle, 0, 180) and .01 <= radius <= 10000)
    return dict(schemaVersion=1, jobId=report["jobId"], inputHash=report["inputHash"],
                recordSha256=event["recordSha256"], colliderId=report["colliders"][index]["id"],
                mode=mode, angleDegrees=angle, radiusMm=radius, **failure.group_options(event))


def vector(values):
    require(isinstance(values, list) and len(values) == 3)
    require(all(type(v) in (float, int) and math.isfinite(v) for v in values))
    return values


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(u, v):
    return [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]


def check_frame(data, expected):
    a, b, center, x, y, z = [vector(data[k]) for k in
                              ("firstM", "secondM", "centerM", "horizontal", "vertical", "normal")]
    for axis in (x, y, z):
        number(dot(axis, axis), 1)
    for u, v in ((x, y), (y, z), (z, x)):
        number(dot(u, v), 0)
    number(dot(cross(x, y), z), 1)
    angle = math.radians(data["options"]["angleDegrees"])
    # Projection of the reference axis onto the oriented plane frame.
    ref = 0 if abs(y[0]) < .85 else 1
    length = math.sqrt(1 - y[ref]**2)
    number(x[ref], math.cos(angle)*length)
    number(z[ref], math.sin(angle)*length)
    for i in range(3):
        number(center[i], (a[i] + b[i]) * .5)
        require(abs((b[i] - a[i])*1000 - y[i]*expected) < 1.e-7 + expected * 1.e-10)
    number(data["distanceMm"], expected)
    number(data["radiusMm"])
    radius = max(data["options"]["radiusMm"], .65 * expected)
    require(math.isclose(data["radiusMm"], radius, rel_tol=1.e-10, abs_tol=1.e-7))


def line_distance(x, y, segment):
    x1, y1, x2, y2 = segment[2:]
    dx, dy = x2-x1, y2-y1
    size = dx*dx + dy*dy
    t = min(1., max(0., ((x-x1)*dx + (y-y1)*dy)/size)) if size else 0.
    return math.hypot(x - (x1 + t*dx), y - (y1 + t*dy))


def includes(surface, face, y):
    return any(line[0] == face and line_distance(0., y, line) < 1.e-6 for line in surface["lines"])


def validate(event, parent, request):
    try:
        require(event["schemaVersion"] == 1 and event["phase"] == "complete")
        failure.same_record(event, parent)
        report, data = event["failure"], event["section"]
        require(data["options"] == request)
        bodies = report["colliders"]
        selected, = (body for body in bodies if body["id"] == request["colliderId"])
        mode = request["mode"]
        expected = selected["trackingMm"] if mode == "tracking" else selected[mode]["distanceMm"]
        check_frame(data, expected)
        layers = [("cloth", report["clothId"], report["triangles"])]
        for item in bodies:
            layers.extend((key, item["id"], item["triangles"]) for key in ("target", "proxy"))
        require(len(layers) == len(data["surfaces"]))
        total = 0
        for (kind, uid, faces), surface in zip(layers, data["surfaces"]):
            require(surface["type"] == kind and surface["id"] == uid)
            lines = surface["lines"]
            require(isinstance(lines, list))
            total += len(lines)
            require(total <= 32768)
            last = -1
            for face, cut, x1, y1, x2, y2 in lines:
                require(integer(face, 0, faces) and face >= last and cut in KINDS)
                require(cut != "tangent" or (x1, y1) == (x2, y2))
                require(all(type(v) in (float, int) and abs(v) <= data["radiusMm"]
                            for v in (x1, y1, x2, y2)))
                last = face
        if mode != "tracking":
            pair = selected[mode]
            partner = 1 + 2 * bodies.index(selected) + int(mode == "proxy")
            require(includes(data["surfaces"][0], pair["clothFace"], -.5 * expected))
            require(includes(data["surfaces"][partner], pair["colliderFace"], .5 * expected))
    except failure.ERRORS:
        raise ValueError(INVALID) from None


class Review(failure.Review):
    mode = "contact-section"
    limit = 8 << 20
    live = set()

    @property
    def invalid(self):
        return tr(INVALID)

    @property
    def verifying(self):
        return tr("正在核对首错记录与原始拓扑…")

    def __init__(self, source, event, request):
        super().__init__(source)
        self.parent_event = event
        self.request = request

    def payload(self):
        return json.dumps(self.request, allow_nan=False, separators=(",", ":")).encode("utf-8")

    def describe(self, item):
        if item["phase"] == "sectioning":
            return tr("正在提取剖面…")
        return super().describe(item)

    def validate(self, result):
        validate(result, self.parent_event, self.request)
