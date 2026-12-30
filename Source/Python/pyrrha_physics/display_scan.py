"""Read-only inspection of final Maya geometry, including paired downstream meshes."""
import json
import math
from time import perf_counter

from maya import cmds
from maya.api import OpenMaya as om

from . import wrap_scene
from .i18n import tr
from .subframes import frame_at


def shape(name):
    nodes = cmds.ls(name, long=True, objectsOnly=True) if name else []
    if len(nodes or []) == 1 and "." not in name:
        if cmds.nodeType(nodes[0]) == "mesh":
            return nodes[0]
        if cmds.objectType(nodes[0], isAType="transform"):
            meshes = cmds.listRelatives(nodes[0], shapes=True, noIntermediate=True, type="mesh", fullPath=True) or []
            if len(meshes) == 1:
                return meshes[0]
    raise ValueError(tr("请指定含单个显示形状的网格。"))


def region(final, kind, indices):
    """Capture a display selection against a polygon topology, independent of its current diagonal."""
    name = shape(final)
    source = json.loads(cmds.pyrInspectDisplay(json.dumps(dict(shape=name, regionSource=True))))
    ids = list(indices)
    if kind not in ("vertices", "faces") or not ids or any(
            type(i) is not int or not 0 <= i < source[kind] for i in ids):
        raise ValueError(tr("请指定最终面上有效的顶点或多边形。"))
    return dict(shape=name, identity=source["identity"], topology=source["topology"],
                kind=kind, ids=sorted(set(ids)))


def selected_region(final):
    name = shape(final)
    selection = om.MGlobal.getActiveSelectionList()
    message = tr("只选择最终面的顶点或面，不能混选其他对象或类型。")
    if not selection.length():
        raise ValueError(message)
    ids = []
    kind = None
    for index in range(selection.length()):
        try:
            path, component = selection.getComponent(index)
        except (RuntimeError, TypeError):
            raise ValueError(message)
        current = {om.MFn.kMeshVertComponent: "vertices",
                   om.MFn.kMeshPolygonComponent: "faces"}.get(component.apiType())
        if path.fullPathName() != name or not current or (kind and kind != current):
            raise ValueError(message)
        kind = current
        ids.extend(om.MFnSingleIndexedComponent(component).getElements())
    return region(name, kind, ids)


def _validated_region(name, value):
    message = tr("选区或最终网格已变化，请重新取选区。")
    if not isinstance(value, dict) or value.get("shape") != name:
        raise ValueError(message)
    fresh = region(name, value.get("kind"), value.get("ids", ()))
    if value != fresh:
        raise ValueError(message)
    return fresh


def label(key):
    return {"input": tr("动画输入"),
            "sim": tr("模拟低模"),
            "raw": tr("原始回绑"),
            "corrected": tr("回绑输出"),
            "final": tr("最终显示")}[key]


def point_source(wrap, final, stage):
    if stage == "final":
        return final
    if stage == "sim":
        return wrap_scene.display(wrap_scene.source(wrap, "driverMesh"))
    if stage == "input":
        return wrap_scene.source(wrap, "inMesh")
    return wrap_scene.display(wrap)


def sampled(options):
    data = json.loads(cmds.pyrInspectDisplay(json.dumps(options, allow_nan=False)))
    rows = data["rows"]
    origin = options["first"]
    begin = options.get("firstIndex", 0)
    unit = om.MTime.uiUnit()

    def expected(i):
        return om.MTime(frame_at(origin, begin+i, options["subdivisions"]), unit).value

    if (data.get("schemaVersion") != (2 if "region" in options else 1) or len(rows) != options["count"]
            or len(data["obstacleTopology"]) != len(options["obstacles"])
            or any(row["frame"] != expected(i) for i, row in enumerate(rows))):
        raise RuntimeError(tr("显示采样与请求不一致。"))
    return data


def scan(final, first, last, obstacles=(), wrap=None, reference=None, gap_mm=1.,
         subdivisions=1, self_check=False, region=None, *, interval_percent=0):
    """Read evaluated geometry and the actual pose from each managed cache.

    Zero includes both endpoints. Otherwise sample once inside each
    subdivision, at the specified percentage of the interval duration.
    """
    if not (type(subdivisions) is int and 1 <= subdivisions <= 128
            and all(math.isfinite(x) for x in (first, last, gap_mm)) and gap_mm >= 0):
        raise ValueError(tr("显示采样参数无效。"))
    if type(interval_percent) is not int or not 0 <= interval_percent <= 99:
        raise ValueError(tr("间隔内位置必须是 0 到 99 之间的整数百分比。"))
    intervals = (last-first)*subdivisions
    if not 0 <= intervals <= 4096 or abs(intervals-round(intervals)) > 1.e-7:
        raise ValueError(tr("请让首尾落在采样时刻上，单次最多检查 4096 个时刻。"))
    count = round(intervals) + (0 if interval_percent else 1)
    if not count:
        raise ValueError(tr("查间隔内部至少需要一个完整的间隔。"))
    if count > 4096:
        raise ValueError(tr("请让首尾落在采样时刻上，单次最多检查 4096 个时刻。"))
    if interval_percent:
        first += interval_percent / (100 * subdivisions)
    name = shape(final)
    other = [shape(n) for n in obstacles]
    if name in other or len(set(other)) != len(other):
        raise ValueError(tr("请移除重复的比较面和最终面本身。"))
    opts = dict(shape=name, first=first, count=count, subdivisions=subdivisions,
                gapMm=gap_mm, reference=reference or "", obstacles=other, wrap=wrap or "", self=bool(self_check))
    if region is not None:
        opts["region"] = _validated_region(name, region)
    before = perf_counter()
    report = sampled(opts)
    report["seconds"] = perf_counter()-before
    report["options"] = opts
    report["units"] = cmds.currentUnit(q=True, time=True)
    report["identities"] = {n: cmds.ls(n, uuid=True)[0] for n in [name, wrap, reference]+other if n}
    return report


def playback_grid(final, first, obstacles=()):
    """Use the rates reported by the actual nodes, even after editing solver settings."""
    sample = scan(final, first, first, obstacles)["rows"][0]
    rates = {entry["rate"] for entry in sample.get("playback", []) if "rate" in entry}
    if not rates:
        raise ValueError(tr("首帧没有正在回放的布料缓存。可手动设置每帧等分数。"))
    grid = 1
    for rate in rates:
        grid = grid * rate // math.gcd(grid, rate)
        if grid > 128:
            raise ValueError(tr("这些缓存需要超过 128 等分才能覆盖全部样本，请分开检查。"))
    return grid


def clearance(stage, obstacle=None):
    """Read one comparison mesh, or the closest pair and counts across all meshes."""
    if obstacle is None:
        return stage.get("nearest")
    entries = stage.get("objects", ())
    if type(obstacle) is not int or not 0 <= obstacle < len(entries):
        raise ValueError(tr("请从报告中选择有效的比较网格。"))
    return dict(entries[obstacle], obstacle=obstacle)


def worst(report, stage, metric, *, obstacle=None):
    """Return the index of the first worst sample, or None for an unchecked property."""
    ranks = {}
    for i, row in enumerate(report["rows"]):
        surface = row["stages"][stage]
        data = clearance(surface, obstacle) if metric == "nearest" else surface.get(metric)
        if data is None:
            continue
        if metric == "nearest":
            ranks[i] = (-data["mm"], data["touching"], data["near"])
        elif isinstance(data, dict):
            ranks[i] = data["mm"]
        else:
            ranks[i] = data
    return max(ranks, key=ranks.get) if ranks else None


def verify(report, index, *, include_baseline=True):
    message = tr("场景或采样已变化，请重新检查。")
    if (cmds.currentUnit(q=True, time=True) != report["units"]
            or any(cmds.ls(n, uuid=True) != [identity] for n, identity in report["identities"].items())):
        raise RuntimeError(message)
    if "region" in report["options"]:
        _validated_region(report["options"]["shape"], report["options"]["region"])
    rows = report["rows"]
    index = range(len(rows))[index]  # Match rows[index], including negative indices.
    lo, hi = max(0, index-1), min(len(rows), index+2)
    windows = [(lo, hi)]
    # Stretch uses the first sampled pose even far from the selected row.
    # Keep its original time grid, including offsets inside intervals.
    if include_baseline and lo:
        windows.append((0, 1))
    for start, stop in windows:
        actual = sampled(dict(report["options"], firstIndex=start, count=stop-start))
        if (actual["topology"] != report["topology"] or actual["obstacleTopology"] != report["obstacleTopology"]
                or any(a["sampleKey"] != b["sampleKey"] or a.get("playback") != b.get("playback")
                       for a, b in zip(actual["rows"], rows[start:stop]))):
            raise RuntimeError(message)


def locate(report, index, stage, metric, *, obstacle=None):
    """Only this explicit navigation changes Maya time or selection."""
    row = report["rows"][index]
    opts = report["options"]
    data = row["stages"][stage]
    verify(report, index, include_baseline=metric == "stretchFace")
    name = point_source(opts["wrap"], opts["shape"], stage)
    if metric in ("nearest", "obstacle"):
        pair = clearance(data, obstacle)
        if metric == "obstacle":
            name = opts["obstacles"][pair["obstacle"]]
            ids = [pair["obstacleFace"]]
        else:
            ids = [pair["face"]]
        part = "f"
    elif metric == "selfPair":
        part, ids = "f", data[metric]
    elif metric in ("turnFace", "stretchFace"):
        part, ids = "f", [data[metric]]
    else:
        part, ids = "vtx", [data[metric]["vertex"]]
    if not name or not cmds.objExists(name):
        raise RuntimeError(tr("无法找到对应的网格。"))
    selection = ["{}.{}[{}]".format(name, part, v) for v in sorted(set(ids))]
    cmds.currentTime(row["frame"])
    cmds.select(selection, replace=True)
    return selection
