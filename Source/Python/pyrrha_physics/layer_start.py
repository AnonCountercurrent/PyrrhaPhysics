"""Interpret initial clearances against the actual sampled layers and bodies."""
import math

from . import collider_check, layer_result
from .i18n import tr


def validate(report):
    """Refuse older checkers which only looked at the distance between garments."""
    try:
        count, rows = report["colliders"], report["contacts"]
        if type(count) is not int or not isinstance(rows, list) or len(rows) != 2*count:
            raise ValueError()
        a, b = (layer_result.material(member) for member in report["members"])
        radii = (500 * a["thickness"], 500 * b["thickness"])
        if (not math.isclose(sum(radii), report["requiredMm"]) or report["velocityTolerance"] not in (.005, .00025)
                or not math.isfinite(report["fabricFriction"]) or report["fabricFriction"] < 0):
            raise ValueError()
        keys = set()
        for i, row in enumerate(rows):
            body = row["colliderId"]
            if (type(row["member"]) is not int or row["member"] != i%2 or not isinstance(body, str)
                    or not body or not layer_result.digest(row["topologyHash"])
                    or not row["source"] or not row["collider"]):
                raise ValueError()
            if i%2:
                if any(row[key] != rows[i-1][key] for key in
                       ("colliderId", "collider", "source", "topologyHash", "radiusMm")):
                    raise ValueError()
            elif body in keys:
                raise ValueError()
            keys.add(body)
            for key in ("gapMm", "requiredMm", "radiusMm", "marginMm", "friction"):
                if type(row[key]) not in (int, float) or not math.isfinite(row[key]):
                    raise ValueError()
            if (row["gapMm"] < 0 or row["radiusMm"] < 0 or row["friction"] < 0 or
                    not math.isclose(row["requiredMm"], radii[row["member"]] + row["radiusMm"]) or
                    not math.isclose(row["gapMm"]-row["requiredMm"], row["marginMm"], abs_tol=1.e-9)
                    or row["clear"] is not (row["marginMm"] > 0)):
                raise ValueError()
            for role in ("cloth", "collider"):
                indices = row[role+"Corners"]
                if (type(row[role+"Face"]) is not int or row[role+"Face"] < 0 or len(set(indices)) != 3
                        or len(indices) != 3 or any(type(v) is not int or v < 0 for v in indices)):
                    raise ValueError()
        limit, raw, gap, margin = (report[k] for k in ("layerLimitMm", "requiredMm", "gapMm", "layerMarginMm"))
        precision = report["layerPrecisionMm"]
        if (not all(type(v) in (int, float) and math.isfinite(v) for v in (limit, raw, gap, margin, precision))
                or precision < 0 or raw <= 0 or not math.isclose(raw + precision, limit, abs_tol=1.e-12) or gap < 0
                or not math.isclose(gap-limit, margin, abs_tol=1.e-9)
                or report["layersClear"] is not (margin > 0)):
            raise ValueError()
        proxies = collider_check.validate(report["colliderSelf"], rows)
        clear = all(r["state"] != "blocked" for r in proxies)
        if report["clear"] is not (report["layersClear"] and all(r["clear"] for r in rows) and clear):
            raise ValueError()
    except (KeyError, ValueError, TypeError, IndexError, OverflowError):
        raise ValueError(tr("缺少完整的起始接触检查，请加载与管理器配套的 Maya 插件。")) from None
    return report


def rows(report):
    garments = dict(member=None, gapMm=report["gapMm"], requiredMm=report["layerLimitMm"],
                    marginMm=report["layerMarginMm"], clear=report["layersClear"], friction=report["fabricFriction"])
    proxies = [dict(r, member="self", clear=r["state"] != "blocked")
               for r in collider_check.findings(report["colliderSelf"])]
    return sorted([garments] + report["contacts"] + proxies,
                  key=lambda r: (r["clear"], r.get("state") != "borderline", r["marginMm"]))


def name(item):
    if item["member"] is None:
        return tr("A 与 B")
    parts = item["source"].split("|")
    body = parts[-2] if len(parts) >= 3 else item["collider"]
    if item["member"] == "self":
        return tr("{} 自身").format(body)
    return tr("{} 与 {}").format("AB"[item["member"]], body)


def faces(report, item):
    a, b = report["members"]
    if item["member"] is None:
        first = a["cloth"], report["firstFace"]
        second = b["cloth"], report["secondFace"]
    elif item["member"] == "self":
        first = item["collider"], item["firstFace"]
        second = item["collider"], item["secondFace"]
    else:
        first = (a, b)[item["member"]]["cloth"], item["clothFace"]
        second = item["collider"], item["colliderFace"]
    face = tr("{} 面 {}")
    return tr("{} 与 {}").format(face.format(*first), face.format(*second))


def distance(value):
    if value and abs(value) < 1.e-5:
        return "{:.2g}".format(value)
    return "{:.5f}".format(value).rstrip("0").rstrip(".")


def reading(item, key):
    if key != "marginMm" and abs(item["marginMm"]) < 1.e-5:
        return "{:.11g}".format(item[key])
    return distance(item[key])


def warning(report):
    near = rows(report)[0]
    if near["member"] == "self":
        return collider_check.detail(near) + "\n" + collider_check.advice()
    return (tr("起始帧 {} 的间距 {} mm，需大于 {} mm。请分开{}。")).format(
        report["members"][0]["start"], reading(near, "gapMm"), reading(near, "requiredMm"),
        faces(report, near))
