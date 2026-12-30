"""Start-frame self-contact of active collision meshes, independent of cloth contact."""
import math
from maya import cmds
from maya.api import OpenMaya as om

from . import layer_result
from .i18n import tr


def validate(items, contacts=None):
    try:
        if not isinstance(items, list) or (contacts is not None and len(items)*2 != len(contacts)):
            raise ValueError()
        seen = set()
        for i, item in enumerate(items):
            state, identity = item["state"], item["colliderId"]
            if (not all(isinstance(item[k], str) and item[k] for k in ("colliderId", "source", "collider"))
                    or identity in seen or not layer_result.digest(item["topologyHash"])):
                raise ValueError()
            seen.add(identity)
            if contacts is not None and any(item[k] != contacts[i*2][k] for k in
                                            ("colliderId", "source", "collider", "topologyHash", "radiusMm")):
                raise ValueError()

            def length(key):
                x = item[key]
                if type(x) not in (int, float) or not math.isfinite(x):
                    raise ValueError()
                return x

            radius = length("radiusMm")
            if radius < 0 or (state == "zeroRadius" and radius):
                raise ValueError()
            if state in ("off", "zeroRadius"):
                if any(k in item for k in ("conflicts", "gapMm", "requiredMm")):
                    raise ValueError()
                continue
            required, tol, count = length("requiredMm"), length("toleranceMm"), item["conflicts"]
            if (radius <= 0 or not math.isclose(required, 2*radius) or type(count) is not int or count < 0
                    or not math.isclose(tol, max(1.e-7, required*1.e-6))):
                raise ValueError()
            if state == "clear":
                if count or "gapMm" in item:
                    raise ValueError()
                continue
            if state not in ("blocked", "borderline"):
                raise ValueError()
            gap, margin = length("gapMm"), length("marginMm")
            if (gap < 0 or not math.isclose(gap-required, margin, abs_tol=1.e-9)
                    or (state == "blocked" and (not count or margin > -tol+1.e-12))
                    or (state == "borderline" and abs(margin) > tol+1.e-12)):
                raise ValueError()
            corners = item["firstCorners"] + item["secondCorners"]
            if (any(type(item[k]) is not int or item[k] < 0 for k in ("firstFace", "secondFace"))
                    or item["firstFace"] >= item["secondFace"] or len(set(corners)) != 6
                    or any(len(item[k]) != 3 for k in ("firstCorners", "secondCorners"))
                    or any(type(v) is not int or v < 0 for v in corners)):
                raise ValueError()
    except (KeyError, ValueError, TypeError, IndexError, OverflowError):
        raise ValueError(tr("缺少完整的起始接触检查，请加载与管理器配套的 Maya 插件。")) from None
    return items


def findings(items):
    return sorted((r for r in items if r["state"] in ("blocked", "borderline")),
                  key=lambda r: (r["state"] != "blocked", r["marginMm"]))


def summary(items):
    if not items:
        return ""
    parts = []
    for state, label in (("clear", tr("通过")), ("blocked", tr("阻断")), ("borderline", tr("临界")),
                         ("off", tr("关闭跳过")), ("zeroRadius", tr("零半径跳过"))):
        names = [r["source"].split("|")[-2] for r in items if r["state"] == state]
        if names:
            parts.append("{} {}".format(label, len(names) if state == "clear" else ", ".join(names)))
    return tr("代理自身间距 · ") + " · ".join(parts)


def advice():
    return tr("请检查代理局部网格。若代理不变形，可仅关闭它的自身接触，保留布与代理接触。")


def detail(item):
    return tr("{} 自身面 {} 和 {} · 半径 {:.5g} mm · 冲突 {} 对\n间距 {:.6g} mm，要求大于 {:.6g} mm，余量 {:+.6g} mm。").format(
        item["source"].split("|")[-2], item["firstFace"], item["secondFace"], item["radiusMm"],
        item["conflicts"], item["gapMm"], item["requiredMm"], item["marginMm"])


def select(item, frame):
    if abs(cmds.currentTime(q=True)-frame) > 1.e-6:
        raise RuntimeError(tr("时间已变化，请重新检查。"))
    path = om.MSelectionList().add(item["source"]).getDagPath(0)
    mesh = om.MFnMesh(path)
    fn = om.MFnSingleIndexedComponent()
    data = fn.create(om.MFn.kMeshPolygonComponent)
    for key in ("first", "second"):
        index = item[key+"Face"]
        if not 0 <= index < mesh.numPolygons or list(mesh.getPolygonVertices(index)) != item[key+"Corners"]:
            raise RuntimeError(tr("显示网格的面序与采集不一致。"))
        fn.addElement(index)
    om.MGlobal.selectCommand(om.MSelectionList().add((path, data)), om.MGlobal.kReplaceList)
