"""Check a grip against rest edge lengths and author reversible drive envelopes."""
import json
import math
from uuid import uuid4

from maya import cmds
from ._qt import QtCore, QtWidgets, shiboken

from . import rebind, scene
from .appearance import role, section
from .i18n import tr
from .locate import handle, node_name
from .probe_dialog import spin
from .widgets import button, combo, description, fields, row


def inspect(node, vertex, first, last, radius=12., normalize=False, cached=False):
    options = dict(vertex=int(vertex), firstFrame=int(first), lastFrame=int(last),
                   radiusMm=radius, normalize=normalize, cached=cached)
    report = json.loads(cmds.pyrGripStudy(node, json.dumps(options, allow_nan=False)))
    if (report["nodeId"] != cmds.ls(node, uuid=True)[0] or report["vertex"] != vertex
            or bool(report.get("jobId")) != cached or not report["rows"]):
        raise ValueError(tr("检查结果已变化，请重新检查。"))
    return options, report


def summary(report):
    v = report["vertex"]
    header = tr("顶点 {} · 权重 {:.3f} · 绑定帧 {:g} · {} 个驱动点").format(
        v, report["weight"], report["bindFrame"], report["pointCount"])
    lines = [header, tr("当前折算静止面积 {:.3f} mm²").format(report["areaMm2"])]
    if "grabStiffness" in report:
        lines[-1] += tr(" · 抓取刚度 ×{:g}").format(report["grabStiffness"])
    rows = report["rows"]
    active = [r for r in rows if r["strength"] > 0]
    if not active:
        lines.append(tr("此段不施力。"))
    length = report["restMm"]
    if length and active:
        left, right = report["paths"]
        peak = max(r["strength"] for r in active)
        far = max((r for r in active if r["strength"] == peak), key=lambda r:r["requiredMm"])
        demand = max(active, key=lambda r:r["requiredMm"])
        extra = max(0, far["requiredMm"]-length)
        lines.extend([
            tr("固定点 {} → {} → {} · 静止路径 {:.3f} mm").format(
                left[-1], v, right[-1], length),
            tr("强度 {:.3f}").format(peak) + " · " +
            tr("F{:g} 至少需 {:.3f} mm · 缺 {:.3f} mm · 最低平均伸长 {:.2f}%").format(
                far["frame"], far["requiredMm"], extra, 100*extra/length)])
        if demand["requiredMm"] > far["requiredMm"] + .001:
            lines.append(tr("渐变段 F{:g} · 强度 {:.3f} · 至少需 {:.3f} mm").format(
                demand["frame"], demand["strength"], demand["requiredMm"]))
    elif not length:
        lines.append(tr("未找到通向相反两侧固定点的独立路径，不能估算带长。"))
    if "jobId" in report:
        lines.append(tr("挂载版本 {} · 使用该版本的目标与权重").format(report["jobId"][:12]))
        on = [r for r in rows if "deltaMm" in r and r["strength"] >= 1-1.e-6]
        if on:
            def norm(r):
                return math.sqrt(sum(x*x for x in r["deltaMm"]))
            peak = max(on, key=norm)
            lines.append(tr("满强度整帧最大误差 {:.3f} mm · F{:g}").format(
                norm(peak), peak["frame"]))
            lines.append(tr("目标减实算 XYZ · {:+.3f}, {:+.3f}, {:+.3f} mm").format(*peak["deltaMm"]))
        else:
            lines.append(tr("此段没有满强度整数帧。"))
        overlap = [r for r in rows if r.get("combined",{}).get("channels",0)>1 and r["strength"]>0]
        if overlap:
            def separation(r):
                return math.sqrt(sum((x-y)**2 for x,y in zip(r["targetMm"],r["combined"]["targetMm"])))
            worst = max(overlap,key=separation)
            mix = worst["combined"]
            lines.append(tr("F{:g} · {} 个点驱动 · 合成目标距本通道 {:.3f} mm").format(
                worst["frame"],mix["channels"],separation(worst)))
            lines.append(tr("合成目标减实算 XYZ · {:+.3f}, {:+.3f}, {:+.3f} mm").format(*mix["deltaMm"]))
            if mix["slides"]:
                lines.append(tr("合成目标不计入限滑圆盘和单向托举。"))
    else:
        patch = report["patch"]
        lines.append(tr("预览 · {} 点 · 中心 {:.3f} · 总权重 {:.3f}").format(
            patch["vertices"], patch["center"], patch["weightSum"]))
        lines.append(tr("预览折算静止面积 {:.3f} mm²").format(patch["areaMm2"]))
    return "\n".join(lines)


def editable_strength(node):
    attr = node+".strength"
    if (not cmds.undoInfo(q=True, state=True) or cmds.getAttr(attr, lock=True)
            or cmds.referenceQuery(node, isNodeReferenced=True) or cmds.lockNode(node, q=True, lock=True)[0]):
        raise ValueError(tr("请启用撤销，并选择可编辑的本地强度通道。"))
    plugs = cmds.listConnections(attr, source=True, destination=False, plugs=True) or []
    if plugs:
        curve = plugs[0].split(".")[0]
        if (len(plugs) != 1 or cmds.nodeType(curve) != "animCurveTU"
                or cmds.referenceQuery(curve, isNodeReferenced=True) or cmds.lockNode(curve, q=True, lock=True)[0]
                or cmds.listConnections(curve+".output", source=False, destination=True, plugs=True) != [attr]):
            raise ValueError(tr("请使用独立的强度曲线。"))
    return attr


def following_key(node, end):
    if not node:
        return None
    times = cmds.keyframe(node+".strength", q=True, timeChange=True) or []
    return min((t for t in times if t > end), default=None)


SYMMETRIC = 4


def _fade_keys(hold, end, peak, fade):
    """Sample the interior of a nonlinear release with editable linear segments."""
    length = end - hold
    # For long S-curves match the parity of the frame span so rounding
    # leaves each whole-frame key paired with its mirror about the midpoint.
    limit = 16 - length % 2 if fade == SYMMETRIC else 8
    segments = min(limit, max(4, length))
    for i in range(1, segments):
        offset = i * length / segments
        if length >= segments:
            offset = round(offset)
        t = offset / length
        weight = (1 - t)**2 * (1 + 2*t) if fade == SYMMETRIC else (1 - t)**fade
        yield hold + offset, peak * weight


def change_curve(node, times, peak, replace=False, snap=False, through_end=False, fade=1, zero_until=None):
    """Write one undoable interval. Extending a release requires an explicit end frame."""
    start, full, hold, end = times
    if through_end and not start < full <= end:
        raise ValueError(tr("保持到末帧时，请在渐入帧之后、末帧以内达到全力。"))
    if not (all(type(t) is int for t in times) and (through_end or start <= full <= hold < end)
            and 0 < peak <= 1):
        raise ValueError(tr("请按渐入、全力、保持结束、松开的顺序填写帧号，松开帧必须晚于保持结束。"))
    if type(fade) is not int or fade not in (1, 2, 3, SYMMETRIC) or (fade != 1 and (snap or through_end)):
        raise ValueError(tr("请选择一种松手方式。"))
    if zero_until is not None and (through_end or type(zero_until) is not int or zero_until < end):
        raise ValueError(tr("零强度结束帧不能早于松开帧，也不能与保持峰值同时使用。"))
    last = end if zero_until is None else zero_until
    attr = editable_strength(node)
    existing = cmds.keyframe(attr, q=True, time=(start, last), keyframeCount=True)
    if existing and not replace:
        raise ValueError(tr("此区间已有 {} 个关键帧。要改写它们，请勾选替换。").format(existing))
    keys = {start: 0., full: peak, end: peak} if through_end else {start: 0., full: peak, hold: peak, end: 0.}
    if last > end:
        keys[last] = 0.
    if fade != 1:
        keys.update(_fade_keys(hold, end, peak, fade))
    title = "Pyrrha strength " + uuid4().hex[:8]
    cmds.undoInfo(openChunk=True, chunkName=title)
    try:
        try:
            if existing:
                cmds.cutKey(attr, time=(start, last), clear=True)
            for t, value in sorted(keys.items()):
                cmds.setKeyframe(attr, time=t, value=value)
            # In Maya 2022 inserting a later key can reset a previous out tangent.
            # Apply tangents to the finished interval, including its final segment.
            cmds.keyTangent(attr, edit=True, time=(start, last), lock=False)
            cmds.keyTangent(attr, edit=True, time=(start, last), inTangentType="linear", outTangentType="linear")
            if snap and not through_end:
                cmds.keyTangent(attr, edit=True, time=(hold, hold), outTangentType="step")
            for t, value in keys.items():
                actual = cmds.keyframe(attr, q=True, time=(t,t), valueChange=True) or []
                if len(actual) != 1 or abs(actual[0]-value) > 1.e-6:
                    raise RuntimeError(tr("强度关键帧写入失败。"))
        finally:
            cmds.undoInfo(closeChunk=True)
    except Exception:
        if cmds.undoInfo(q=True, undoName=True) == title:
            cmds.undo()
        raise
    return len(keys)


class GripDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.panel = parent
        node = rebind.channel(parent)
        self.ref = handle(node)
        self.preview = None
        self.setWindowTitle(tr("牵引与松手") + " · " + node)
        cloth = parent.cloth
        meta = scene.validation_info(cmds.pyrValidate(cloth=cloth))
        a, b = meta["start"], meta["end"]
        kind = cmds.getAttr(node+".constraintType", asString=True)
        point = kind in ("Grab", "Attach")
        frame = round(cmds.getAttr(node+".bindFrame")) if point or kind == "Hold" else a
        frame = min(max(frame, a), b)
        layout = QtWidgets.QVBoxLayout(self)
        if point:
            layout.addWidget(section(tr("沿静止网格检查可达性")))
            weights = cmds.getAttr(node+".weights") or []
            strongest = max(range(len(weights)), key=weights.__getitem__) if weights else 0
            self.vertex = spin(0, meta["vertices"]-1, strongest)
            self.radius = spin(.001, 1.e6, 12., 3)
            self.mode = combo()
            self.mode.addItem(tr("中心权重为 1"), False)
            self.mode.addItem(tr("总权重为 1"), True)
            self.first = spin(a, b, max(a, frame-1))
            sub = cmds.getAttr(scene.first("pyrSolver")+".substeps")
            self.last = spin(a, b, min(b, self.first.value()+4095//sub))
            layout.addLayout(fields(self, (tr("抓点号"), self.vertex),
                                    (tr("检查帧段"), row(self.first, self.last)),
                                    (tr("沿面半径 · mm"), row(self.radius, self.mode))))
            self.live = button(tr("检查目标并预览权重"), lambda: self.check(False))
            self.stored = button(tr("核对挂载缓存"), lambda: self.check(True))
            layout.addLayout(row(self.live, self.stored))
            if kind == "Grab":
                from .i18n import watch_language
                self.diagnostics = button(tr("抓取诊断…"), self.open_diagnostics)
                self.diagnostic_dialog = None
                layout.addWidget(self.diagnostics)
                watch_language(self)
            self.details = description()
            layout.addWidget(self.details)
            self.apply_patch = button(tr("用预览替换本通道全部权重"), self.patch)
            self.apply_patch.setEnabled(False)
            self.contact_dialog = None
            self.contact = button(tr("抓取净距…"),self.open_contact)
            layout.addLayout(row(self.apply_patch,self.contact))
            for control in (self.vertex, self.first, self.last, self.radius):
                control.valueChanged.connect(self.expire)
            self.mode.currentIndexChanged.connect(self.expire)
            layout.addWidget(description(tr("沿三角边取最短路径，固定点不受力。带长下界忽略障碍与邻域，不能预测张力。总权重相同也不保证受力相同。")))
        layout.addWidget(section(tr("强度曲线")))
        rise = 4 if kind == "Hold" else (3 if point else 0)
        self.steps = [spin(a, b, t) for t in (frame, frame+rise, frame+13, frame+19)]
        self.first_frame, self.last_frame = a, b
        self.peak = spin(.001, 1., 1., 3)
        self.release = combo()
        self.release.addItem(tr("线性渐退"), 1)
        self.release.addItem(tr("二次渐退"), 2)
        self.release.addItem(tr("三次渐退"), 3)
        self.release.addItem(tr("在松开帧瞬间释放"), 0)
        self.release.addItem(tr("对称渐退（S 形）"), SYMMETRIC)
        self.release.setToolTip(tr("二次和三次渐退先快后慢，最多加 7 个中间键。S 形两端缓、中间快，最多加 15 个。少于 4 帧会用子帧键。"))
        self.replace = QtWidgets.QCheckBox(tr("替换区间内已有关键帧"))
        layout.addLayout(fields(self,
            (tr("渐入 / 全力帧"), row(*self.steps[:2])),
            (tr("保持结束 / 松开帧"), row(*self.steps[2:])),
            (tr("峰值强度"), self.peak),
            (tr("松手方式"), self.release)))
        self.keep = QtWidgets.QCheckBox(tr("保持到解算末帧 F{}").format(b))
        self.stay_zero = QtWidgets.QCheckBox(tr("松开后保持零强度至 F{}").format(b))
        self.stay_zero.setToolTip(tr("将写入范围延长至解算末帧。替换时会移除范围内原有的后续强度键。"))
        self.curve_hint = description()
        self.keep.toggled.connect(self.update_curve)
        self.stay_zero.toggled.connect(self.update_curve)
        self.steps[0].valueChanged.connect(self.update_curve)
        self.steps[3].valueChanged.connect(self.update_curve)
        self.keep.setChecked(kind == "Hold")
        self.update_curve()
        layout.addLayout(row(self.keep, self.stay_zero))
        layout.addWidget(self.replace)
        layout.addWidget(self.curve_hint)
        self.status = role(description(), "note")
        layout.addWidget(self.status)
        self.write = button(tr("写入强度曲线"), self.envelope)
        layout.addLayout(row(button(tr("关闭"), self.close), self.write))
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.resize(max(550, self.fontMetrics().height()*35), self.sizeHint().height())

    def apply_language(self):
        self.diagnostics.setText(tr("抓取诊断…"))

    def open_diagnostics(self):
        from .grip_diagnostics import GripDiagnostics, ERRORS
        self.status.clear()
        self.status.setToolTip("")
        try:
            if self.diagnostic_dialog and shiboken.isValid(self.diagnostic_dialog):
                self.diagnostic_dialog.close()
            self.diagnostic_dialog = GripDiagnostics(self)
            self.diagnostic_dialog.show()
        except ERRORS as exc:
            self.status.setText(tr("请先挂载并显示要检查的缓存。"))
            self.status.setToolTip(str(exc))

    def open_contact(self):
        from .grip_contact import ContactDialog, ERRORS
        self.status.clear()
        self.status.setToolTip("")
        try:
            if self.contact_dialog and shiboken.isValid(self.contact_dialog):
                self.contact_dialog.close()
            self.contact_dialog = ContactDialog(self)
            self.contact_dialog.show()
        except ERRORS as exc:
            self.status.setText(tr("请先挂载含碰撞记录的物理版本。"))
            self.status.setToolTip(str(exc))

    def current(self):
        node = rebind.channel(self.panel)
        if node != node_name(self.ref):
            raise RuntimeError(tr("约束已经变化，请重新选择。"))
        return node

    def expire(self, *_):
        self.preview = None
        if hasattr(self, "details"):
            self.details.clear()
            self.apply_patch.setEnabled(False)

    def check(self, cached):
        self.expire()
        self.status.clear()
        try:
            args, data = inspect(self.current(), self.vertex.value(), self.first.value(), self.last.value(),
                                 self.radius.value(), self.mode.currentData(), cached)
            self.details.setText(summary(data))
            if not cached:
                self.preview = dict(args, apply=data["patch"]["token"])
                self.apply_patch.setEnabled(True)
            self.layout().activate()
            self.resize(self.width(), max(self.height(), self.layout().totalHeightForWidth(self.width())))
        except (ValueError, RuntimeError) as exc:
            self.status.setText(tr("请核对绑定、所选顶点、固定点及当前版本的帧段。"))
            self.status.setToolTip(str(exc))

    def patch(self):
        if self.preview is None:
            return
        try:
            if not cmds.undoInfo(q=True, state=True):
                raise RuntimeError(tr("Maya 撤销已关闭。请开启撤销再更新。"))
            cmds.pyrGripStudy(self.current(), json.dumps(self.preview, allow_nan=False))
            self.status.setText(tr("权重已更新，可撤销。请重新检查并解算。"))
        except (ValueError, RuntimeError) as exc:
            self.status.setText(tr("检查结果已变化，请重新检查。"))
            self.status.setToolTip(str(exc))
        self.expire()

    def update_curve(self, *_):
        keep = self.keep.isChecked()
        end = self.steps[3].value()
        for control in (*self.steps[2:], self.release):
            control.setEnabled(not keep)
        self.stay_zero.setEnabled(not keep and end < self.last_frame)
        if not self.stay_zero.isEnabled():
            self.stay_zero.setChecked(False)
        # A previous overwrite choice must not extend to a newly enlarged interval.
        self.replace.setChecked(False)
        hint = tr("起始与全力同帧时立即施力。仅改强度键，不改控制器轨迹。")
        if keep:
            hint = tr("从零渐入，峰值保持到末帧。起始帧必须早于全力帧。")
        elif self.stay_zero.isChecked():
            hint = tr("松开到 F{} 保持为零。替换将覆盖这段内的强度键。").format(self.last_frame)
        elif end < self.last_frame:
            try:
                later = following_key(node_name(self.ref), end)
            except RuntimeError:
                later = None
            if later is not None:
                hint = tr("保留松开后的 F{:g} 及后续键，强度可能再次上升。").format(later)
        self.curve_hint.setText(hint)

    def envelope(self):
        try:
            node = self.current()
            times = [w.value() for w in self.steps]
            keep = self.keep.isChecked()
            meta = scene.validation_info(cmds.pyrValidate(cloth=self.panel.cloth))
            if (meta["start"], meta["end"]) != (self.first_frame, self.last_frame):
                raise ValueError(tr("解算帧段已改变，请重新打开强度曲线。"))
            if keep:
                times[2:] = [self.last_frame, self.last_frame]
            zero_until = self.last_frame if self.stay_zero.isChecked() else None
            mode = 1 if keep else self.release.currentData()
            count = change_curve(node, times, self.peak.value(), self.replace.isChecked(),
                                 snap=mode == 0, through_end=keep, fade=mode or 1, zero_until=zero_until)
            self.panel.read_strength()
            self.update_curve()
            self.expire()
            self.status.setText(tr("已写入 {} 个强度键，可撤销。").format(count))
        except (ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))
