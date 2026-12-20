"""Read-only risk presentation and scene-aware navigation for motion maps."""
import re

from maya import cmds
from maya.api import OpenMaya as om

from . import clip_report, scene
from .atlas_meta import require
from .environment import identity
from .pose_report import label


def preview_list(ref=None):
    choices = []
    for node in cmds.ls(type="pyrFitClip") or []:
        if ref and (cmds.getAttr(node+".clipId") != ref.id or cmds.getAttr(node+".manifestHash") != ref.stamp):
            continue
        for item in cmds.listConnections(node+".outValid", source=False, destination=True, shapes=True, type="mesh") or []:
            for shape in cmds.ls(item, long=True, type="mesh") or []:
                if cmds.isConnected(node+".outValid", shape+".visibility"):
                    choices.append((identity(shape), shape))
    return sorted(set(choices), key=lambda pair:pair[1])


def scene_match(doc):
    rate = om.MTime(1, om.MTime.kSeconds).asUnits(om.MTime.uiUnit())
    require(abs(rate-doc["fps"]) < 1.e-5, "请先切回 {:g} fps 的场景。".format(doc["fps"]))
    source = doc["source"]
    cloth = cmds.ls(source["clothId"], type="pyrCloth") or []
    cache = scene.cache_for(cloth[0]) if len(cloth) == 1 else None
    require(cache and identity(cache) == source["cacheId"] and cmds.getAttr(cache+".enabled")
            and cmds.getAttr(cache+".manifestPath").replace("\\", "/")
            == "cache/pyrrha/"+source["jobId"]+"/result.json", "请打开同一衣件并挂载原物理版本。")
    preview = clip_report.mesh_name(doc["previewId"])
    reader = cmds.ls(doc["readerId"], type="pyrFitClip") or []
    require(preview and len(reader) == 1 and cmds.isConnected(reader[0]+".outValid", preview+".visibility")
            and cmds.getAttr(reader[0]+".enabled") and cmds.getAttr(reader[0]+".clipId") == doc["clipId"]
            and cmds.getAttr(reader[0]+".manifestHash") == doc["clipSha256"]
            and cmds.getAttr(reader[0]+".boundReceiverId") == doc["template"]["shapeId"]
            and clip_report.mesh_name(doc["template"]["shapeId"])
            and clip_report.mesh_name(source["shapeId"]), "请打开含原拟合预览的场景。")
    return preview, reader[0]


def size(amount):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return "{:.2f} {}".format(amount, unit)
        amount /= 1024


def display_name(shape):
    text = label(shape)
    return text if len(text) <= 28 else text[:15]+"…"+text[-12:]


def preparation(clip, shape):
    first, last = (clip["request"][k] for k in ("firstFrame", "lastFrame"))
    original = clip_report.mesh_name(clip["receiver"]["shapeId"])
    high = clip_report.mesh_name(clip["source"]["shapeId"])
    return "\n".join([
        "已复核片段  "+clip["id"][:12],
        "{}  →  {}".format(display_name(high) if high else "高模缺失", display_name(shape)),
        "原低模  {}    ·    UV  {}".format(display_name(original) if original else "缺失", clip["receiver"]["uvSet"]),
        "第 {} 至 {} 帧    ·    {} 帧    ·    {:g} fps".format(first, last, last-first+1, clip["fps"]),
        "",
        "采集时会检查实际预览、原始网格、碰撞目标和子步中点。",
        "",
        "检查完成后，请核对各帧的几何偏差与法线风险。确认后每帧输出三份数据，"
        "包括完整法线、风险遮罩和毫米偏差。原网格和材质保持不变。"])


def describe(doc, actual=None):
    preview = clip_report.mesh_name(doc["previewId"])
    dest = display_name(preview) if preview else "预览 "+doc["previewId"][:8]
    tex = doc["texture"]
    channel = "−Y" if tex["invertGreen"] else "+Y"
    pixels = tex["width"]*tex["height"]
    covered = doc["mapping"]["covered"]
    lines = [
        "{}    ·    UV  {}".format(dest, doc["template"]["uvSet"]),
        "第 {} 至 {} 帧    ·    {} 帧    ·    {:g} fps".format(
            doc["firstFrame"], doc["lastFrame"], doc["count"], doc["fps"]),
        "{} × {}    ·    线性 RGB{}    ·    {}    ·    扩边 {} px".format(
            tex["width"], tex["height"], tex["bits"], channel, tex["padding"]),
        "覆盖 {:,} 像素（{:.2%}）    ·    {} 份数据".format(covered, covered/pixels, 3*doc["count"]),
        "未压缩 {}    ·    偏差数据 {}".format(size(doc["uncompressedBytes"]), size(doc["deviationBytes"]))]
    if "seamPadding" in doc:
        lines.append("UV 切缝补样    ·    每帧 {:,} 个候选像素".format(doc["seamPadding"]["pixels"]))
    else:
        lines.append("扩边方式    ·    最近纹素" if tex["padding"] else "未启用扩边")
    if actual:
        lines.append("整包占用 "+size(actual))
    tip = [preview or doc["previewId"], "物理版本  "+doc["source"]["jobId"],
           "片段  "+doc["clipId"], "预览采集  "+doc["receiverId"], "采样  "+doc["samplesSha256"]]
    return "\n".join(lines), "\n".join(tip)


def problem(message):
    value = clip_report.problem(message)
    frame = re.search(r"Clip map frame (-?\d+)", str(message))
    prefix = "第 {} 帧 · ".format(frame[1]) if frame else ""
    for sample, advice in (("independent replay", "拟合复算不一致，请核对片段来源。"),
                           ("space for deviation", "磁盘空间不足，请为整组贴图与临时文件预留空间。"),
                           ("no uv cuts", "当前贴图没有 UV 切缝。请关闭切缝补样后重新检查。"),
                           ("no eligible seam", "没有可补样的切缝像素。请关闭补样，或检查 UV 岛间距和分辨率。"),
                           ("nonzero texture padding", "原贴图未留扩边，请关闭切缝补样或重新采集带扩边的姿势。"),
                           ("invalid clip seam padding", "这组贴图的切缝补样记录无效，请核对原始包。"),
                           ("pixel", "像素与独立重算不符，请检查原始贴图。"),
                           ("png", "图片文件不完整或格式不符，请检查原始图片。"),
                           ("fitted preview", "请检查独立预览、读取节点和网格连接。"),
                           ("checksum", "校验失败，请恢复完整的工程文件。")):
        if sample in str(message).lower():
            return prefix+advice
    return prefix+value if frame and frame[0] not in value else value


def image_number(doc, frame):
    return "{:04d}".format(frame-doc["firstFrame"]+1)


class Risks(clip_report.MetricGrid):
    def __init__(self):
        super().__init__(5)

    def show_result(self, doc):
        if self.doc is doc:
            return
        self.doc = doc
        self.title.setText("各项峰值    ·    点击帧号定位")
        names = [("超出 {:g} mm".format(doc["texture"]["deviationMm"]), "beyondThreshold"),
                 ("非正 Z", "nonPositiveZ"), ("法线相背", "opposedNormals"),
                 ("最大偏差", "maxDistanceMm"), ("最大夹角", "maxAngleDegrees")]
        self.data = []
        for (caption, field), (name, value, link) in zip(names, self.entries):
            stat = doc["peaks"][field]
            n, frame = stat["value"], stat["frame"]
            self.data.append((caption, stat, field))
            name.setText(caption)
            value.setText("{:.3f} mm".format(n) if field == "maxDistanceMm" else
                          "{:.2f}°".format(n) if field == "maxAngleDegrees" else "{:,} px".format(n))
            number = image_number(doc, frame)
            link.setText("第 {} 帧  ·  {}".format(frame, number))
            link.setToolTip("跳到第 {} 帧，图像编号 {}".format(frame, number))
        notice = ("存在非正 Z 像素。请保留完整 RGB，按正 Z 重建会丢失折叠方向。"
                  if doc["peaks"]["nonPositiveZ"]["value"] else "未检测到非正 Z 像素。")
        self.hint.setText(notice+" 法线贴图无法修正轮廓或间隙。")
