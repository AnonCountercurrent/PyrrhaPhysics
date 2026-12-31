"""Present integer maxima, interval bounds and separate Maya evidence."""
import re

from maya import cmds
from PySide2 import QtCore, QtWidgets

from .diagnostics import single_line
from .fit_dialog import info
from .i18n import tr
from .pose_report import label
from .widgets import button


def problem(message):
    raw = single_line(message)
    location = re.search(r"from frame (-?\d+), substep (\d+) of (\d+)", raw)
    frame = re.search(r"Fit clip frame (-?\d+)", raw)
    prefix = (tr("第 {} 帧起 · 子步 {}/{} · ").format(*location.groups()) if location else
              tr("第 {} 帧 · ").format(frame[1]) if frame else "")
    for needle, text in (
            ("version 2 fit clip", tr("此包只有整数帧。请从连续快照重新拟合。")),
            ("possible crossing", tr("线性路径可能穿面，请缩短动作跨度或检查碰撞目标。")),
            ("insufficient midpoint", tr("实际中点间隙不足，请检查碰撞体动画。")),
            ("correction budget", tr("子步修正超限，请检查接触动作或调整修正预算。")),
            ("input edited", tr("场景已修改，请重新检查。")),
            ("incomplete motion", tr("还未检查完整段。")),
            ("stop playback", tr("请先暂停播放。")),
            ("differs on", tr("独立重算不一致，请检查源缓存和片段文件。")),
            ("different physical", tr("请重新挂载原物理版本并核对帧率。")),
            ("frame rate", tr("请将场景帧率设为缓存帧率。")),
            ("changed", tr("输入或文件有变，请重新核对。")),
            ("too many motion", tr("采样区间超过 16384 个，请缩短帧段。")),
            ("winerror 2", tr("缺少快照或片段文件，请恢复完整工程。"))):
        if needle in raw.lower():
            return prefix + text
    return raw


def mesh_name(key):
    shapes = cmds.ls(key, long=True, type="mesh") or []
    if len(shapes) == 1 and cmds.ls(shapes[0], uuid=True) == [key]:
        return shapes[0]
    return None


def describe(doc):
    req = doc["request"]
    names = [mesh_name(doc[k]["shapeId"]) for k in ("source", "receiver")]
    who = [label(name) if name else tr("未找到 {}").format(doc[k]["shapeId"][:8])
           for name, k in zip(names, ("source", "receiver"))]
    bounds = tr("第 {} 至 {} 帧    ·    {:g} fps    ·    每帧 {} 子步").format(
        req["firstFrame"], req["lastFrame"], doc["fps"], doc["substeps"])
    mode = tr("精细") if req["refinement"] == "bind-area" else tr("常规")
    spec = tr("{}拟合    ·    锁定 {:,} 点    ·    间隙 {:g} mm").format(
        mode, req["lockedCount"], req["clearanceMm"])
    caps = tr("上限（mm）   位移 {:g}    P95 {:g}    子步修正 {:g}").format(
        req["budgetMm"], req["maximumP95Mm"], req["maxCorrectionMm"])
    headline = tr("{} → {} · {:,} 点").format(*who, doc["receiver"]["vertices"])
    tip = [names[i] or doc[k]["shapeId"] for i, k in enumerate(("source", "receiver"))]
    tip.extend([tr("物理版本  {}").format(doc["source"]["jobId"]), tr("片段  {}").format(doc["id"]),
                "SHA-256  " + doc["manifestSha256"], tr("锁点  {}").format(req["lockedSha256"])])
    return "\n".join([headline, bounds, spec, caps]), "\n".join(tip)


def evidence(proof):
    mid = proof["midpoints"]
    checked = tr("已核对 {} 帧、{} 个采样点和 {} 个中点样本。").format(
        proof["integerFrames"], proof["total"], mid["samples"])
    if not proof["targets"]:
        return checked+tr(" 未启用碰撞目标。")
    witness = mid["worst"]
    return "\n".join([
        checked, tr("实际目标间隙下界    采样点 {:.4f} mm    中点 {:.4f} mm").format(
            proof["targetLowerMm"], mid["targetLowerMm"]),
        tr("中点最大偏离 {:.4f} mm    第 {} 帧    目标点 {}").format(
            mid["maxDeviationMm"], format_time(witness["time"]), witness["vertex"])])


def format_time(value):
    return "{:.6f}".format(value).rstrip("0").rstrip(".")


def at_frame(stat, steps):
    return stat["frame"] + stat.get("substep", 0)/steps


def rows(doc):
    stats = doc["metrics"]
    yield tr("拟合前 P95"), stats["beforeP95"], None
    yield tr("拟合后 P95"), stats["p95"], None
    yield tr("最大偏差"), stats["maximum"], "source"
    yield tr("最大位移"), stats["movement"], "receiver"
    if "motion" in stats:
        motion = stats["motion"]
        yield tr("子步修正"), motion["correction"], "receiver" if motion["corrected"] else None
        if motion["targetLower"]:
            yield tr("目标间隙下界"), motion["targetLower"], None
        yield tr("自身间隙下界"), motion["selfLower"], None


class MetricGrid(QtWidgets.QWidget):
    locate = QtCore.Signal(dict, object)

    def __init__(self, count):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title = info()
        self.title.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.title)
        self.grid = QtWidgets.QGridLayout()
        self.grid.setVerticalSpacing(3)
        self.grid.setHorizontalSpacing(12)
        layout.addLayout(self.grid)
        self.entries = []
        for i in range(count):
            name = QtWidgets.QLabel()
            value = QtWidgets.QLabel()
            value.setAlignment(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight)
            link = button("", lambda checked=False, idx=i:self._go(idx))
            link.setAutoDefault(False)
            link.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            link.setMinimumWidth(self.fontMetrics().horizontalAdvance("45.375")+16)
            for col, widget in enumerate((name, value, link)):
                self.grid.addWidget(widget, i, col)
            self.entries.append((name, value, link))
        self.grid.setColumnStretch(0, 2)
        self.grid.setColumnStretch(2, 3)
        self.hint = info()
        layout.addWidget(self.hint)
        self.doc = None
        self.compact = False

    def arrange(self, width):
        if not self.doc or not self.data:
            return
        names, values, links = zip(*self.entries[:len(self.data)])
        # The wrapped label size hint underestimates the space needed for one line.
        need = (max(w.fontMetrics().horizontalAdvance(w.text()) for w in names)
                + max(w.sizeHint().width() for w in values)
                + max(w.sizeHint().width() for w in links) + 34)
        compact = width < need
        if compact == self.compact:
            return
        self.compact = compact
        self.grid.setColumnStretch(2, 0 if compact else 3)
        self.grid.setColumnStretch(0, 1 if compact else 2)
        for i, (name, value, link) in enumerate(self.entries):
            for w in (name, value, link):
                self.grid.removeWidget(w)
            r = 2*i if compact else i
            name.setWordWrap(compact)
            self.grid.addWidget(name, r, 0)
            self.grid.addWidget(value, r, 1)
            if compact:
                self.grid.addWidget(link, r+1, 0, 1, 2)
            else:
                self.grid.addWidget(link, r, 2)

    def _go(self, index):
        _, stat, side = self.data[index]
        self.locate.emit(stat, side)


class Metrics(MetricGrid):
    def __init__(self):
        super().__init__(7)

    def show_result(self, doc):
        if self.doc is doc:
            return
        self.doc = doc
        self.data = list(rows(doc))
        errors = doc["metrics"]
        if doc["accepted"]:
            self.title.setText(tr("已复核    ·    修正 {} 个子步采样点").format(errors["motion"]["corrected"]))
        else:
            self.title.setText(tr("仅诊断    ·    第 {} 帧首次超限").format(doc["firstRejectedFrame"]))
        for i, widgets in enumerate(self.entries):
            for field in widgets:
                field.setVisible(i < len(self.data))
            if i >= len(self.data):
                continue
            name, value, link = widgets
            caption, stat, side = self.data[i]
            name.setText(caption)
            value.setText("{:.4f} mm".format(stat["mm"]))
            value.setToolTip("{:.9g} mm".format(stat["mm"]))
            t = format_time(at_frame(stat, doc["substeps"]))
            link.setText(tr("第 {} 帧").format(t))
            if side:
                tip = tr("选择{}点 {}").format(tr("高模") if side == "source" else tr("原低模"), stat["vertex"])
            elif "substep" in stat:
                tip = tr("跳至该子步区间的末端。最低间隙可能出现在区间内。")
            else:
                tip = tr("跳到该指标最大的整数帧。")
            link.setToolTip(tr("第 {} 帧 · ").format(t) + tip)
        notice = tr("各行独立取峰值。点击帧号可定位高模点 {} 或原低模点 {}。").format(
            errors["maximum"]["vertex"], errors["movement"]["vertex"])
        if doc["accepted"]:
            notice += tr(" 间隙取最小下界，按钮跳到该区间末端。")
        else:
            notice += tr(" 请检查锁点、姿势和位移预算。")
        self.hint.setText(notice)
