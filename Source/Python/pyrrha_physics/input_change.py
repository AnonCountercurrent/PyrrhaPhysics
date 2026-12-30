"""Explain the first different sample without changing fingerprint semantics."""
import json

from maya import cmds

from . import layer_result
from .i18n import tr


def field_title(field):
    return {
        "timeline": tr("帧范围或帧率"),
        "backend": tr("解算后端"),
        "topology": tr("布料拓扑"),
        "substeps": tr("子步数"),
        "initialization": tr("初始状态"),
        "restFrame": tr("静止帧"),
        "fixedWorldVertices": tr("固定点"),
        "material": tr("物理材质"),
        "selfContact": tr("自接触"),
        "gravityY": tr("重力"),
        "solver": tr("解算设置"),
        "stitches": tr("缝线设置"),
        "colliders": tr("碰撞体设置"),
        "drives": tr("驱动设置"),
        "binding": tr("驱动绑定"),
        "weights": tr("驱动权重"),
        "source": tr("输入网格位置"),
        "rest": tr("起始网格位置"),
        "motion": tr("碰撞体位置"),
        "strength": tr("驱动强度"),
        "target": tr("驱动目标"),
        "normal": tr("滑动法线"),
    }.get(field, tr("输入设置"))


def _name(uid):
    if uid == "follow":
        return tr("动画跟随")
    nodes = cmds.ls(uid, long=True) or []
    value = nodes[0].rsplit("|", 1)[-1] if len(nodes) == 1 else uid[:12]
    return value if len(value) <= 30 else value[:18] + "…" + value[-10:]


class Comparison:
    """Keep a change tied to the exact job and garment that was checked."""
    def __init__(self, *documents):
        self.reference = {doc["clothId"]: (doc["jobId"], doc.get("inputHash")) for doc in documents}
        self.changes = {}

    def flags(self, identities):
        if set(identities) != set(self.reference):
            raise ValueError(tr("衣件已更改，请刷新版本。"))
        return {flag: self.reference[uid][0]
                for uid, flag in zip(identities, ("referenceJob", "peerReferenceJob"))
                if layer_result.valid_id(self.reference[uid][0])}

    def consume(self, uid, value):
        job, expected = self.reference[uid]
        change = {"field": "unavailable"}
        if layer_result.valid_id(job):
            data = json.loads(value)
            value = data["inputHash"]
            if data.get("schemaVersion") == 1 and data.get("referenceHash") == expected:
                change = data["change"]
        if not layer_result.digest(value):
            raise ValueError(tr("输入摘要无效。"))
        if value == expected:
            change = {"field": "same"}
        elif change.get("field") == "same":
            change = {"field": "unavailable"}
        self.changes[uid] = change
        return value

    def matches(self, *documents):
        return (self.reference.keys() == self.changes.keys()
                and self.reference == {d["clothId"]: (d["jobId"], d.get("inputHash")) for d in documents})

    def describe(self, start, substeps):
        affected = [(c, uid) for uid, c in self.changes.items() if c["field"] != "same"]
        if not affected:
            return tr("输入一致。仅换颜色或贴图可刷新显示。若改了 Wrap 或停姿，请重查显示面并更新输出。")
        action = (tr("两件需完整重算，旧版保留。")
                  if len(self.reference) > 1 else tr("需完整重算，旧版保留。"))
        if any(c["field"] == "unavailable" for c, _ in affected):
            return tr("输入已变，旧输入不足以定位首差。") + " " + action
        change, uid = min(affected, key=lambda item: item[0]["step"])
        frame = "{:.6f}".format(start + change["step"] / substeps).rstrip("0").rstrip(".")
        what = [tr("首个差异 F{}").format(frame)]
        if len(self.reference) > 1:
            what.append(_name(uid))
        what.append(field_title(change["field"]))
        if "id" in change:
            what.append(_name(change["id"]))
        if "vertex" in change:
            what.append("v[{}]".format(change["vertex"]))
        if "before" in change:
            what.append("{:.7g} → {:.7g}".format(change["before"], change["after"]))
        return " · ".join(what) + "\n" + action
