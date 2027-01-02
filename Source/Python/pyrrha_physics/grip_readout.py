"""Labels and counts derived only from one authenticated grip report."""
import math
from .i18n import tr
from .grip_plot import frame


STATUS = {
    "away": "离带", "ambiguous": "对应不唯一", "grazing": "擦边", "degenerate": "退化面",
    "fold": "折角", "flip": "翻面", "nonadjacent": "跨非邻面", "restart": "重新接触",
    "tracked": "整帧间相对位移", "start": "起点",
}


def _mm(v):
    return "—" if v is None else "{:.3f} mm".format(v)


def peak_label(report, point, phase):
    peak = point[phase]
    if peak is None:
        return tr("此段不施力。")
    return "#{}   {}   F{:.12g}".format(point["vertex"], _mm(peak["mm"]), frame(report, peak["step"]))


def summary(report, point):
    phase = "full" if report["fullSamples"] else "active"
    title = tr("满强度最坏点") if phase == "full" else tr("生效段最坏点")
    lines = []
    if report["activeSamples"]:
        worst = max(report["points"], key=lambda p: p[phase]["mm"])
        lines.append("{}   {}    ·    {}   {}".format(title, peak_label(report, worst, phase),
                                                     tr("当前顶点"), peak_label(report, point, phase)))
        lines.append("{}   {} / {}    ·    {}   {} / {}".format(
            tr("满强度样本"), report["fullSamples"], len(report["timeline"]),
            tr("生效样本"), report["activeSamples"], len(report["timeline"])))
    else:
        lines.append(tr("此段不施力。"))
    if report["surface"] == "frames":
        lines.append(tr("碰撞面只记录整帧。接近不代表受力。") + " " + tr("子步支撑未记录。"))
    else:
        lines.append(tr("实算净距")+" · "+(tr("未记录") if report["surface"] == "missing"
                                          else tr("选择碰撞体"))+"    "+tr("子步支撑未记录。"))
    return "\n".join(lines)


def columns(report):
    measured = report and report["surfaceSamples"]
    def peak(phase):
        def key(point):
            v = point[phase]
            return (v["mm"], v["step"]) if v else None
        return key
    def at(value):
        return "{:.3f}   F{:.12g}".format(value[0], frame(report,value[1]))
    return [
        (tr("抓点号"), lambda p: p["vertex"], str),
        (tr("权重"), lambda p: p["weight"], "{:.5g}".format),
        (tr("满强度单点峰值")+" · mm", peak("full"), at),
        (tr("生效段峰值")+" · mm", peak("active"), at),
        (tr("带内"), lambda p: p["near"] if measured else None, lambda n: "{}/{}".format(n, measured)),
        (tr("对应不唯一"), lambda p: p["ambiguous"] if measured else None, str),
        (tr("连续区间"), lambda p: p["intervals"] if measured else None,
         lambda n: "{}/{}".format(n, measured-1)),
    ]


def detail(report, point, row):
    lines = [tr("顶点 {} · 权重 {:.3f} · 绑定帧 {:g} · {} 个驱动点").format(
        point["vertex"], point["weight"], report["bindFrame"], report["pointCount"]) +
        tr(" · 抓取刚度 ×{:g}").format(report["grabStiffness"]),
        tr("当前折算静止面积 {:.3f} mm²").format(report["areaMm2"]) +
        "    ·    #{}   {:.4g} mm²".format(point["vertex"], point["areaMm2"])]
    line = tr("强度 {:.3f}").format(row["strength"])
    if row["strength"]:
        line += "    ·    "+tr("目标偏差")+"   "+_mm(row["errorMm"])
        lines.extend([line, tr("目标减实算 XYZ · {:+.3f}, {:+.3f}, {:+.3f} mm").format(*row["deltaMm"])])
    else:
        lines.append(line+"    "+tr("此刻不施力。"))
    mix = row["combined"]
    if mix["channels"] > int(row["strength"] > 0):
        difference = math.sqrt(sum((x-y)**2 for x,y in zip(row["targetMm"],mix["targetMm"])))
        lines.append(tr("F{:g} · {} 个点驱动 · 合成目标距本通道 {:.3f} mm").format(
            frame(report,row["step"]),mix["channels"],difference))
        lines.append(tr("合成目标减实算 XYZ · {:+.3f}, {:+.3f}, {:+.3f} mm").format(*mix["deltaMm"]))
    if mix["slides"]:
        lines.append(tr("合成目标不计入限滑圆盘和单向托举。"))
    c = row.get("contact")
    if c is None:
        lines.append(tr("实算净距")+" · "+tr("未记录"))
        return "\n".join(lines)
    lines.append("{}   {} / {}    ·    {}   {} / {}".format(
        tr("带内点数"), row["nearCount"], report["pointCount"],
        tr("连续区间"), point["intervals"], report["surfaceSamples"]-1))
    for title, gap, face, ambiguous in (("动画目标", "targetGapMm", "targetFace", "targetAmbiguous"),
                                        ("求解代理", "gapMm", "face", "ambiguous")):
        label = "{}   {}     {} #{}".format(tr(title), _mm(c[gap]), tr("最近面"), c[face])
        if c[ambiguous]:
            label += "  ·  "+tr("对应不唯一")
        elif face == "face":
            label += "   ({:.4f}, {:.4f}, {:.4f})".format(*c["barycentric"])
        lines.append(label)
    lines.append("{}    {} / {}".format(tr("代理让位 · 法向 / 切向"),
                                        _mm(c.get("normalMm")), _mm(c.get("tangentMm"))))
    motion = tr("整帧间相对位移")+"    "
    if "netMm" in c:
        motion += "#{}    {}   {} / {}    ({:+.3f}, {:+.3f}) mm".format(
            c["segment"], tr("净移 / 路程"), _mm(math.hypot(*c["netMm"])), _mm(c["pathMm"]), *c["netMm"])
    else:
        motion += tr("无法判断")+"  ·  "+tr(STATUS[c["status"]])
    lines.append(motion)
    return "\n".join(lines)
