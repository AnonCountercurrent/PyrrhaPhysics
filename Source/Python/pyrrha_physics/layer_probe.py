"""Validate optional pair sections independently of motion playback."""
from hashlib import sha256
import json
import math
from maya import cmds

from . import layer_result, layer_scene
from .layer_result import require
from .i18n import tr


def vector(values):
    require(isinstance(values, (list, tuple)) and len(values) == 3)
    require(all(type(v) in (int, float) and math.isfinite(v) for v in values))
    return values


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def options(settings, members, bodies, limit):
    require(isinstance(settings, dict) and set(settings) == {
        "inner", "collider", "first", "last", "normal", "entry", "originMm", "halfSpanMm", "edgeVertex"})
    require(settings["inner"] in members and settings["collider"] in bodies)
    other, = (k for k in members if k != settings["inner"])
    vertex = settings["edgeVertex"]
    require(type(vertex) is int and -1 <= vertex < members[other], tr("请指定外片的一个边界点。"))
    first, last = settings["first"], settings["last"]
    require(type(first) is int and type(last) is int and 0 <= first <= last <= limit and last-first < 4096,
            tr("请选择解算范围内的 1 至 4096 个采样点。"))
    span = settings["halfSpanMm"]
    require(type(span) in (int, float) and .001 <= span <= 1.e6)
    require(all(abs(x) <= 1.e9 for x in vector(settings["originMm"])))
    n, e = vector(settings["normal"]), vector(settings["entry"])
    require(all(abs(x) <= 1 for x in list(n)+list(e)) and abs(dot(n,n)-1) < 1.e-7
            and abs(dot(e,e)-1) < 1.e-7 and abs(dot(n,e)) < 1.e-7, tr("外法向和进入方向必须垂直。"))
    return json.loads(json.dumps(settings, allow_nan=False))


def for_capture(report, settings):
    first = report["members"][0]
    return options(settings, {m["clothId"]: m["vertices"] for m in report["members"]},
                   {r["colliderId"] for r in report["colliderSelf"]},
                   (first["end"]-first["start"])*report["substeps"])


def targets(garments, report, settings, goal):
    values = for_capture(report, settings)
    i = next(i for i, m in enumerate(report["members"]) if m["clothId"] != values["inner"])
    identity = layer_scene.uid(goal)
    data = json.loads(cmds.pyrProbeTargets(garments[i], garments[1-i], identity, values["collider"],
                                           values["first"], values["last"]))
    require(data["goalId"] == identity and data["colliderId"] == values["collider"] and
            data["clothId"] == report["members"][i]["clothId"] and data["substeps"] == report["substeps"]
            and data["start"] == report["members"][i]["start"] and data["requiredMm"] > 0)
    require(len(data["rows"]) == values["last"]-values["first"]+1)
    for j, row in enumerate(data["rows"], values["first"]):
        require(row["step"] == j and row["strength"] >= 0 and row["gapMm"] >= 0)
    return data


def conflicts(data):
    """Goal strength zero is an inactive animation target, not a constraint."""
    intervals = []
    for row in data["rows"]:
        step = row["step"]
        if row["strength"] > 0 and row["gapMm"] < data["requiredMm"]:
            if not intervals or step != intervals[-1][1]+1:
                intervals.append([step, step])
            else:
                intervals[-1][1] = step
    return [(data["start"] + a/data["substeps"], data["start"] + b/data["substeps"]) for a, b in intervals]


def opening(row, inner_index, key="proxy"):
    """Axial room on this line only. The nearest pair may lie elsewhere on the cloth."""
    body = row[key]
    inner, outer = row["cloth"][inner_index], row["cloth"][1-inner_index]
    if (body["order"] not in ("between", "crossing")
            or any(line["state"] != "measured" for line in (inner, body, outer))
            or len(inner["hits"]) != 1 or len(outer["hits"]) != 1 or len(body["hits"]) != 2):
        return None
    a, b = inner["hits"][0]["depthMm"], outer["hits"][0]["depthMm"]
    low, high = body["hits"]
    lo, hi = low["depthMm"], high["depthMm"]
    if a >= b or lo >= hi or hi <= a or lo >= b or low["sign"] == high["sign"]:
        return None
    near = body["gaps"][inner_index]["requiredMm"]
    far = body["gaps"][1-inner_index]["requiredMm"]
    width, span = b-a, hi-lo
    needed = span + near + far
    return dict(widthMm=width, spanMm=span, requiredMm=needed, spareMm=width-needed,
                innerMm=lo-a-near, outerMm=b-hi-far)


def tightest(rows, inner_index):
    """First smallest single-side margin in the overlapping proxy sections."""
    candidates = []
    for i, row in enumerate(rows):
        room = opening(row, inner_index)
        if room is not None:
            candidates.append((min(room["innerMm"], room["outerMm"]), i))
    return min(candidates)[1] if candidates else None


def physical(record, settings):
    members = record.mapping["members"]
    physics = record.doc["physics"]
    sub = physics["substeps"]
    by_id = {m["clothId"]: m["vertexCount"] for m in members}
    bodies = {b["id"]: b for b in physics.get("colliders", [])}
    options(settings, by_id, bodies, (record.mapping["endFrame"]-record.mapping["startFrame"])*sub)
    return bodies[settings["collider"]]


def section(data, count, vertices, span):
    require(data["state"] in ("measured", "empty", "coincident", "endpoint", "grazing", "ambiguous", "crowded"))
    hits = data["hits"]
    require(isinstance(hits, list) and len(hits) <= 12 and bool(hits) == (data["state"] == "measured"))
    last = -span
    for hit in hits:
        require(last < hit["depthMm"] < span and hit["sign"] in (-1, 1))
        require(type(hit["face"]) is int and 0 <= hit["face"] < count)
        require(len(set(hit["vertices"])) == len(hit["vertices"]) == 3)
        require(all(type(v) is int and 0 <= v < vertices for v in hit["vertices"]))
        bary = vector(hit["barycentric"])
        require(abs(sum(bary)-1) < 1.e-7 and min(bary) >= -1.e-7)
        last = hit["depthMm"]


def validate(record, settings, rows, stride=1):
    body = physical(record, settings)
    members = record.mapping["members"]
    spec = {d["clothId"]: d["physics"]["material"] for d in (record.doc, record.peer)}
    require(len(rows) == (settings["last"]-settings["first"])//stride + 1)
    for j, row in enumerate(rows):
        require(type(row["step"]) is int and row["step"] == settings["first"]+stride*j)
        require(math.isfinite(row["trackingMm"]) and row["trackingMm"] >= 0)
        require(type(row["trackingVertex"]) is int and 0 <= row["trackingVertex"] < body["vertexCount"])
        require(len(row["cloth"]) == 2)
        for m, line in zip(members, row["cloth"]):
            section(line, m["faceCount"], m["vertexCount"], settings["halfSpanMm"])
        if settings["edgeVertex"] >= 0:
            vector(row["edgeMm"])
        for key in ("target", "proxy"):
            data = row[key]
            section(data, body["faceCount"], body["vertexCount"], settings["halfSpanMm"])
            if settings["edgeVertex"] >= 0:
                require(math.isfinite(data["pastEdgeMm"]))
            require(data["order"] in ("between", "inside", "outside", "crossing", "missing",
                                      "reversed", "fold", "ambiguous"))
            require(len(data["gaps"]) == 2)
            for m, pair in zip(members, data["gaps"]):
                required = 1000*(body["radius"]+.5*spec[m["clothId"]]["thickness"])
                gap = pair["gapMm"]
                require(math.isfinite(gap) and gap >= 0 and math.isclose(pair["requiredMm"], required))
                require(math.isclose(pair["marginMm"], gap-required, abs_tol=1.e-8))
                require(type(pair["clothFace"]) is int and 0 <= pair["clothFace"] < m["faceCount"])
                require(type(pair["bodyFace"]) is int and 0 <= pair["bodyFace"] < body["faceCount"])
                a, b = vector(pair["clothMm"]), vector(pair["bodyMm"])
                require(math.isclose(math.sqrt(sum((x-y)**2 for x, y in zip(a, b))), gap, abs_tol=1.e-6))
    return rows


def recorded(record):
    trace = record.mapping.get("probe")
    require(trace, tr("此版本未记录成功子步的截面。可复核整数帧。"))
    require(trace["schemaVersion"] == 1 and layer_result.digest(trace["sha256"]))
    path = record.group / "probe.jsonl"
    layer_result._direct(record.group.parent, path)
    require(0 < trace["samples"] <= 4096 and path.stat().st_size <= trace["samples"]*24576)
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == trace["sha256"], tr("截面记录已变化。"))
    rows = [json.loads(line) for line in raw.splitlines()]
    require(len(rows) == trace["samples"])
    return validate(record, trace["settings"], rows)


def frames(record, settings):
    physical(record, settings)
    relative = "cache/pyrrha/{}/result.json".format(record.path.parent.name)
    data = json.loads(cmds.pyrProbeLayerFrames(relative, json.dumps(settings, allow_nan=False)))
    require(data["mappingHash"] == record.doc["layers"]["mappingHash"])
    return validate(record, settings, data["rows"], record.doc["physics"]["substeps"])
