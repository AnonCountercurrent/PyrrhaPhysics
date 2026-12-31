"""Validate two independent closest segments against the original failed sample."""
import json
import math
import struct

from .i18n import tr
from . import failure
from .failure import integer, number, require
from .section import cross, dot, vector

INVALID = "夹层复核失败。请核对原任务和首错记录，确认已安装配套的复核工具。"
MODES = ("target", "proxy")
STATES = ("measured", "empty", "coincident", "endpoint", "grazing", "ambiguous", "crowded")


def options(event, first, second):
    item = event["failure"]
    bodies = item["colliders"]
    require(integer(first, 0, len(bodies)) and integer(second, 0, len(bodies)) and first != second)
    return dict(schemaVersion=1, recordSha256=event["recordSha256"], inputHash=item["inputHash"],
                jobId=item["jobId"], colliderId=bodies[first]["id"], otherColliderId=bodies[second]["id"],
                **failure.group_options(event))


def difference(p, q):
    return [x-y for x,y in zip(p,q)]


def norm(p):
    return math.sqrt(dot(p, p))


def triplet(file, offset, item, form):
    file.seek(offset + 12*item)
    raw = file.read(12)
    require(len(raw) == 12)
    return struct.unpack(form, raw)


def triangle(binary, faces, base, index, vertex_count, face_offset=0):
    ids = triplet(faces, 0, face_offset+index, "<3I")
    require(len(set(ids)) == 3 and max(ids) < vertex_count)
    return ids, [triplet(binary, base, i, "<3f") for i in ids]


def on_triangle(point, vertices):
    edges = [difference(vertices[(i+1)%3], vertices[i]) for i in range(3)]
    normal = cross(edges[0], edges[1])
    length = norm(normal)
    require(length > 0 and abs(dot(normal, difference(point, vertices[0]))) <= 1.e-9*length)
    for p,edge in zip(vertices,edges):
        require(dot(cross(edge, difference(point,p)), normal) >= -1.e-7*length*length)


def independent_count(hits):
    groups = {frozenset():0}
    for h in hits:
        ids = frozenset(h["vertices"])
        for used,count in list(groups.items()):
            if ids.isdisjoint(used):
                groups[ids|used] = max(groups.get(ids|used, 0), count+1)
    return max(groups.values())


def check_hit(hit, data, p, delta, span, binary, faces, origin):
    require(integer(hit["face"], 0, data["triangles"]))
    ids = hit["vertices"]
    require(isinstance(ids, list) and len(ids) == 3 and all(integer(v,0,data["vertices"]) for v in ids))
    original, xyz = triangle(binary, faces, origin, hit["face"], data["vertices"])
    require(tuple(ids) == original)
    w = vector(hit["barycentric"])
    require(min(w) >= -1.e-9 and abs(sum(w)-1.) <= 1.e-9)
    normal = cross(difference(xyz[1], xyz[0]), difference(xyz[2], xyz[0]))
    require(integer(hit["sign"], -1, 2) and hit["sign"]*dot(normal, delta) > 0)
    number(hit["distanceMm"])
    distance = hit["distanceMm"]
    require(1.e-6 < distance < span-1.e-6)
    position = [p[k] + (distance/span)*delta[k] for k in range(3)]
    reconstructed = [sum(w[i]*xyz[i][k] for i in range(3)) for k in range(3)]
    require(norm(difference(position, reconstructed)) <= 1.01e-9)


def check_line(line, name, data, bodies, self_contact, files, origin):
    binary, cloth_faces, surfaces = files
    span = line["spanMm"]
    number(span)
    p, q = vector(line["firstM"]), vector(line["secondM"])
    delta = difference(q, p)
    number(span, norm(delta)*1000)
    for key,point,(body,base,offset) in zip(("firstFace","secondFace"), (p,q), bodies):
        index = line[key]
        require(integer(index, 0, body["triangles"]))
        start = base + (12*body["vertices"] if name == "proxy" else 0)
        _, tri = triangle(binary, surfaces, start, index, body["vertices"], offset)
        on_triangle(point, tri)
    state, hits, selected = line["state"], line["hits"], line["selected"]
    require(state in STATES and isinstance(hits,list) and isinstance(selected,list))
    require((state == "coincident") == (span <= 1.e-6))
    if state != "measured":
        require(not hits and not selected and line["requiredMm"] is None and line["slackMm"] is None)
        return
    require(1 <= len(hits) <= 12 and len({h["face"] for h in hits}) == len(hits))
    previous = 0.
    for hit in hits:
        check_hit(hit, data, p, delta, span, binary, cloth_faces, origin)
        require(hit["distanceMm"]-previous > 1.e-6)
        previous = hit["distanceMm"]
    require(all(integer(i, 0, len(hits)) for i in selected))
    require(selected == sorted(set(selected)))
    require(len(selected) == (independent_count(hits) if self_contact else 1))
    require(len({v for i in selected for v in hits[i]["vertices"]}) == 3*len(selected))
    eps = data["toleranceMm"]
    if "secondFaceBase" in data:
        offsets = [bodies[0][0]["radiusMm"]]
        offsets.extend(.5 * failure.thickness(data, hits[i]["face"]) for i in selected)
        offsets.append(bodies[1][0]["radiusMm"])
        required = sum(max(0., a + b - eps) for a, b in zip(offsets, offsets[1:]))
    else:
        # A homogeneous report already provides each endpoint clearance.
        required = sum(max(0., b["requiredMm"] - eps) for b, _, _ in bodies)
        required += max(0., data["thicknessMm"] - eps) * (len(selected) - 1)
    number(line["requiredMm"], required)
    number(line["slackMm"], span-required)


def validate(event, source, parent, request):
    try:
        require(integer(event["schemaVersion"],1,2) and event["phase"] == "complete")
        failure.same_record(event, parent)
        data, result = parent["failure"],event["gap"]
        require(result["options"] == request and integer(result["options"]["schemaVersion"],1,2))
        policy = source.doc["physics"].get("selfContact", True)
        require(type(policy) is bool and result["selfContact"] is policy)
        source.verify()
        origin = source.check_record(parent)
        start = origin + data["vertices"]*12
        offset = 0
        layout = {}
        for body in data["colliders"]:
            layout[body["id"]] = (body, start, offset)
            start += body["vertices"]*24
            offset += body["triangles"]
        pair = [layout[request[k]] for k in ("colliderId","otherColliderId")]
        require(pair[0][0]["id"] != pair[1][0]["id"])
        inputs = source.directory / "input"
        # At most 24 recorded cloth hits and four endpoint triangles, independent of mesh size.
        with source.record.open("rb") as binary, (inputs/"triangles.bin").open("rb") as cloth, \
                (inputs/"colliderTriangles.bin").open("rb") as surfaces:
            for name in MODES:
                check_line(result[name], name, data, pair, policy, (binary, cloth, surfaces), origin)
                if "layers" in parent:
                    from .layer_failure import address
                    for hit in result[name]["hits"]:
                        member = parent["layers"]["members"][address(parent["layers"], hit["face"])[0]]
                        base = member["vertexBase"]
                        require(all(base <= v < base + member["vertexCount"] for v in hit["vertices"]))
    except failure.ERRORS:
        raise ValueError(INVALID) from None


class Review(failure.Review):
    mode = "contact-gap"
    limit = 2 << 20
    live = set()

    @property
    def invalid(self):
        return tr(INVALID)

    @property
    def verifying(self):
        return tr("正在核对失败记录与原始拓扑…")

    def __init__(self, source, parent, request):
        super().__init__(source)
        self.parent_event = parent
        self.request = request

    def payload(self):
        return json.dumps(self.request, allow_nan=False, separators=(",", ":")).encode("utf-8")

    def describe(self, item):
        if item["phase"] == "measuring":
            return tr("正在测量两条最短线和沿线布面…")
        return super().describe(item)

    def validate(self, result):
        validate(result, self.source, self.parent_event, self.request)
