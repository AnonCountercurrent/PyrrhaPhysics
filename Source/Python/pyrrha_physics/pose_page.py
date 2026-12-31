"""Pose page inside the shared Output tab."""
import os
import re

from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import baking, poses, scene, wrap_scene
from .environment import identity
from .fit_dialog import FitDialog
from .locate import handle, node_name
from .pose_report import Details, hint, label, summary
from .widgets import ButtonRow, button, combo, description, fit_caption, row
from .i18n import tr


def parse(text):
    chunks = [s for s in re.split(r"[,，、\s]+", text.strip()) if s]
    frames = set()
    for s in chunks:
        match = re.fullmatch(r"([+-]?[0-9]+)(?:[-–]([+-]?[0-9]+))?", s)
        if not match:
            raise ValueError(tr("请填写整数帧或连续区间，例如 20, 24-143。"))
        a, b = match.groups()
        first, last = int(a), int(b or a)
        if not -2**31 <= first <= last < 2**31:
            raise ValueError(tr("请检查帧号，起始帧须早于或等于结束帧。"))
        if last-first >= 4096 or len(frames)+last-first+1 > 32768:
            raise ValueError(tr("请缩短采集范围，每个连续区间最多 4096 帧。"))
        interval = range(first, last+1)
        if not frames.isdisjoint(interval):
            raise ValueError(tr("请移除重复的姿势帧或重叠的区间。"))
        frames.update(interval)
    if not frames:
        raise ValueError(tr("请填写整数帧或连续区间，例如 20, 24-143。"))
    return sorted(frames)


def frame_text(frames):
    parts = []
    start = 0
    while start < len(frames):
        end = start
        while (end+1 < len(frames) and frames[end+1] == frames[end]+1 and end-start < 4095):
            end += 1
        if end-start >= 2:
            parts.append("{}-{}".format(frames[start], frames[end]))
        else:
            parts.extend(map(str, frames[start:end+1]))
        start = end+1
    return ", ".join(parts)


def number(start, end, value, digits=None):
    field = QtWidgets.QSpinBox() if digits is None else QtWidgets.QDoubleSpinBox()
    if digits is not None:
        field.setDecimals(digits)
    field.setRange(start, end)
    field.setValue(value)
    field.setKeyboardTracking(False)
    field.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
    field.setMinimumWidth(52)
    return field


def targets(cloth):
    items = []
    for w in wrap_scene.bindings(cloth):
        mesh = wrap_scene.display(w)
        raw = wrap_scene.source(w, "inMesh")
        if not raw or not mesh:
            continue
        for kind, shape in (("wrapOutput", mesh), ("wrapInput", raw)):
            items.append((identity(w)+kind, label(mesh), w, shape, kind))
    items.append(("mesh", "", cloth, None, "mesh"))
    return tuple(items)


def target_label(kind, name):
    if kind == "mesh":
        return tr("独立低模")
    return tr("回绑输出" if kind == "wrapOutput" else "原始蒙皮") + " · " + name


class PosePage(QtWidgets.QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.job = controller.bake
        self.key = self.picked = self.review = self.doc = None
        self.options = ()
        self._previous = None
        self.compact = True
        self.available = None
        self._loading = True
        self.source = description()
        self.target = combo()
        self.pick = button("使用所选低模", self.use_selection)
        self.low = description()
        self.uv = combo()
        self.frames = QtWidgets.QLineEdit()
        self.frames.setPlaceholderText("20, 24-143")
        self.frames.setToolTip("连续区间用短横线，如 24-143 或 -3--1。也可用逗号或空格分隔单帧。")
        self.add = button("加当前帧", self.append_frame)
        self.width_field = number(1, 8192, 1024)
        self.height_field = number(1, 8192, 1024)
        self.depth = combo()
        self.depth.addItem("RGB16", 16)
        self.depth.addItem("RGB8", 8)
        self.denominator = number(0, 65535, 0)
        self.denominator.setSpecialValueText("自动")
        self.denominator.setToolTip("按两端面数估算。局部加密时可填写原细分分母。")
        self.padding = number(0, 64, 8)
        self.padding.setSuffix(" px")
        self.distance = number(.001, 999999., 5., 3)
        self.distance.setSuffix(" mm")
        self.distance.setToolTip("标记高低模间的距离，不改变几何和法线。")
        self.flip = QtWidgets.QCheckBox("翻转绿通道")
        self.more = QtWidgets.QToolButton()
        # Maya draws this arrow on the left even in a right-to-left dock.
        self.more.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.more.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.more.setAutoRaise(True)
        self.more.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.more.setCheckable(True)
        self.more.toggled.connect(self.toggle)
        self.extra = QtWidgets.QWidget()
        self.form = QtWidgets.QWidget()
        self.note = description()
        self.status = description()
        self.inspect = button("采集并检查", self.start)
        self.confirm = button("确认烘焙", self.render)
        self.confirm.setEnabled(False)
        self.details = button("逐帧明细", self.show_details)
        self.fit_dialog = None
        self.fit = button("单帧拟合…", self.show_fit)
        self.clip_dialog = None
        self.clip = button("连续拟合与预览…", self.show_clip)
        self.clip.setToolTip("先采集连续区间的独立低模，或重新复核当前工程里的片段。")
        self.map_dialog = None
        self.maps = button("连续贴图…", self.show_maps)
        self.maps.setToolTip("检查独立预览，生成逐帧贴图，或重新复核工程里的贴图。")
        self.open_folder = button("贴图目录", self.open)
        self.footer = description()
        self._build()
        self.target.currentIndexChanged.connect(self.target_changed)
        self.frames.textChanged.connect(self.changed)
        self.flip.toggled.connect(self.changed)
        for field in (self.width_field, self.height_field, self.denominator, self.padding, self.distance):
            field.valueChanged.connect(self.changed)
        for field in (self.uv, self.depth):
            field.currentIndexChanged.connect(self.changed)
        self._loading = False
        self.toggle(False)
        self.notice("")
        self.result_changed()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.source)
        layout.addWidget(self.form)
        form = QtWidgets.QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)
        for field in (self.uv, self.depth, self.target):
            field.setMinimumContentsLength(2)
        for text in (self.source, self.note, self.status, self.footer, self.low):
            text.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        form.addWidget(self.target)
        form.addWidget(self.pick)
        form.addWidget(self.low)
        self.uv_label = QtWidgets.QLabel("UV")
        self.uv_label.setToolTip("接收低模的目标 UV 集")
        form.addLayout(row(self.uv_label, self.uv))
        self.frame_label = QtWidgets.QLabel("帧")
        self.add.setToolTip("添加时间滑块的当前整数帧。")
        form.addLayout(ButtonRow(self.frame_label, self.frames, self.add))
        form.addWidget(self.more)
        settings = self.settings = QtWidgets.QFormLayout(self.extra)
        settings.setRowWrapPolicy(QtWidgets.QFormLayout.WrapAllRows)
        settings.setContentsMargins(0, 0, 0, 0)
        settings.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        dims = row(self.width_field, QtWidgets.QLabel("×"), self.height_field)
        dims.setStretch(0, 1)
        dims.setStretch(2, 1)
        settings.addRow("尺寸", dims)
        settings.addRow("精度", self.depth)
        settings.addRow("细分分母", self.denominator)
        settings.addRow("扩边", self.padding)
        settings.addRow("偏差提示", self.distance)
        settings.addRow(self.flip)
        form.addWidget(self.extra)
        layout.addWidget(self.inspect)
        layout.addWidget(self.note)
        layout.addWidget(self.status)
        self.actions = ButtonRow(self.details, self.confirm)
        layout.addLayout(self.actions)
        layout.addWidget(self.fit)
        layout.addWidget(self.clip)
        layout.addWidget(self.maps)
        layout.addWidget(self.footer)
        layout.addWidget(self.open_folder)
        from .menu import atlas_window
        self.atlas = button("褶皱图层与混合…", atlas_window)
        layout.addWidget(self.atlas)

    def toggle(self, opened):
        self.extra.setVisible(opened)
        self.more.setArrowType(QtCore.Qt.DownArrow if opened else QtCore.Qt.RightArrow)
        self.format_text()

    def fit_layout(self, width):
        # Use the dock's available width. A long translation can make the
        # actual page wider than its viewport before the first resize.
        self.available = width
        for button in (self.pick, self.inspect, self.details, self.confirm, self.atlas,
                       self.fit, self.clip, self.maps):
            fit_caption(button, width)
        frame_width = (self.frame_label.fontMetrics().horizontalAdvance(tr("代表帧"))
                       + self.add.fontMetrics().horizontalAdvance(tr("加当前帧"))
                       + self.frames.fontMetrics().horizontalAdvance("0000-0000") + 36)
        summary = self.fontMetrics().horizontalAdvance("1024 × 1024 · RGB16 · 8 px") + 52
        self.compact = width < max(frame_width, summary)
        self.settings.setRowWrapPolicy(QtWidgets.QFormLayout.WrapAllRows if self.compact else
                                       QtWidgets.QFormLayout.DontWrapRows)
        self.uv_label.setText("UV" if self.compact else tr("目标 UV"))
        self.frame_label.setText(tr("帧") if self.compact else tr("代表帧"))
        self.add.setText(tr("添加") if self.compact else tr("加当前帧"))
        self.format_text()

    def format_text(self):
        text = "{} × {} · {} · {} px".format(
            self.width_field.value(), self.height_field.value(), self.depth.currentText(), self.padding.value())
        self.more.setToolTip(text)
        self.more.setText(tr("烘焙设置") if self.compact else text)

    def notice(self, text, detail=""):
        self.note.setText(text)
        self.note.setToolTip(detail)
        self.note.setVisible(bool(text))

    def chosen(self):
        i = self.target.currentIndex()
        if i < 0 or i >= len(self.options):
            return None, None, None
        _, _, node, shape, kind = self.options[i]
        return node, (node_name(self.picked) if kind == "mesh" else shape), kind

    def use_selection(self):
        shape = wrap_scene.selected_mesh()
        if not shape:
            self.notice(tr("请只选一个三角低模或它的变换节点。"))
            return
        self.picked = handle(shape)
        self.target_changed()

    def translate_controls(self):
        self._previous = None
        self.denominator.setSpecialValueText(tr("自动"))
        for index, (_, name, _, _, kind) in enumerate(self.options):
            self.target.setItemText(index, target_label(kind, name))
        if self.doc:
            self.describe_target()

    def target_changed(self, *_):
        node, shape, kind = self.chosen()
        self.pick.setVisible(kind == "mesh")
        self.uv.blockSignals(True)
        self.uv.clear()
        if shape and cmds.objExists(shape):
            for name in cmds.polyUVSet(shape, query=True, allUVSets=True) or []:
                self.uv.addItem(name, name)
            active = cmds.polyUVSet(shape, query=True, currentUVSet=True) or []
            if active:
                self.uv.setCurrentIndex(max(0, self.uv.findData(active[0])))
        self.uv.blockSignals(False)
        self.describe_target()
        self.changed()

    def describe_target(self):
        node, shape, kind = self.chosen()
        if shape and cmds.objExists(shape):
            if kind == "wrapOutput":
                note = (tr("将逐帧核对回绑间隔。") if cmds.getAttr(node+".contactMode")
                        else tr("请先在回绑页检查间隔。"))
            else:
                note = tr("接收面未检查接触间隔。")
            self.low.setText(tr("低模  ") + label(shape) + " · " + note if self.uv.count() else
                             tr("低模没有 UV，请先展开。"))
            self.low.setToolTip(shape)
        else:
            self.low.setText(tr("请选择同源的三角低模。"))
            self.low.setToolTip("")

    def choose(self, node):
        if node and cmds.objExists(node) and cmds.nodeType(node) == "pyrWrap":
            key = identity(node)+"wrapOutput"
            if self.job.request and self.job.request.node == node and self.job.request.same_scene():
                key = identity(node) + self.job.request.capture.info["receiver"]["kind"]
            i = self.target.findData(key)
            if i >= 0:
                self.target.setCurrentIndex(i)

    def restore(self, request):
        info = request.capture.info
        args = request.capture.args
        kind = info["receiver"]["kind"]
        if kind == "mesh":
            if cmds.objExists(request.shape):
                self.picked = handle(request.shape)
            key = "mesh"
        else:
            key = info["receiver"]["wrapId"] + kind
        i = self.target.findData(key)
        if i < 0:
            return
        self.target.setCurrentIndex(i)
        self.target_changed()
        self.uv.setCurrentIndex(self.uv.findData(info["receiver"]["uvSet"]))
        self.frames.setText(frame_text(info["frames"]))
        self.width_field.setValue(args["width"])
        self.height_field.setValue(args["height"])
        self.depth.setCurrentIndex(self.depth.findData(args["bits"]))
        self.denominator.setValue(args.get("denominator", 0))
        self.padding.setValue(args["padding"])
        self.distance.setValue(args["deviationMm"])
        self.flip.setChecked(args.get("invertGreen", False))

    def refresh(self, cloth, cache, doc):
        if self.controller.phase == "capture":
            return
        self.doc = doc if doc and doc["backend"] == "uipc.cuda" else None
        self.form.setVisible(bool(self.doc))
        self.inspect.setVisible(bool(self.doc))
        if not self.doc:
            self.source.setText(tr("请挂载真实布料解算结果。诊断缓存不能烘焙。") if doc else
                                tr("挂载物理缓存后可从指定帧烘焙法线。"))
            self.key = None
            self.notice("")
        else:
            high = wrap_scene.display(cache)
            self.source.setText(tr("高模  ") + (label(high) if high else tr("请恢复缓存连接")) +
                                " · " + doc["jobId"][:8])
            self.source.setToolTip((high or "") + "\n" + doc["jobId"])
            choices = targets(cloth)
            key = (identity(cache), doc["jobId"], doc["outputHash"], choices,
                   tuple(cmds.getAttr(w+".contactMode") for w in wrap_scene.bindings(cloth)))
            if key != self.key:
                self._loading = True
                old = self.key
                self.key, self.options = key, choices
                self.picked = None
                self.target.clear()
                for uid, name, _, _, kind in choices:
                    self.target.addItem(target_label(kind, name), uid)
                self.target_changed()
                if not old or old[:3] != key[:3]:
                    t = cmds.currentTime(query=True)
                    self.frames.setText(str(int(t)) if int(t) == t and doc["startFrame"] <= t <= doc["endFrame"] else "")
                self.denominator.setValue(0)
                request = self.job.request
                if (request and request.same_scene() and request.cloth == cloth and
                        request.capture.info["source"]["jobId"] == doc["jobId"]):
                    self.restore(request)
                self._loading = False
                self.changed()
            elif self.chosen()[2] == "mesh" and self.picked and not node_name(self.picked):
                self.picked = None
                self.target_changed()
        self.result_changed()

    def append_frame(self):
        t = cmds.currentTime(query=True)
        if t != int(t) or not self.doc or not self.doc["startFrame"] <= t <= self.doc["endFrame"]:
            self.notice(tr("请停在当前缓存范围内的整数帧。"))
            return
        try:
            existing = parse(self.frames.text()) if self.frames.text().strip() else []
            self.frames.setText(frame_text(sorted(set(existing + [int(t)]))))
            self.notice("")
        except ValueError as exc:
            self.notice(str(exc))

    def arguments(self):
        node, shape, kind = self.chosen()
        if not self.doc or not node or not shape or not self.uv.currentData():
            raise ValueError(tr("请确认当前衣件、低模和目标 UV。"))
        frames = parse(self.frames.text())
        if frames[0] < self.doc["startFrame"] or frames[-1] > self.doc["endFrame"]:
            raise ValueError(tr("请将代表帧放在已挂载的帧段内。"))
        return node, frames, dict(target=shape if kind == "mesh" else None,
                                 receive_input=kind == "wrapInput", uv_set=self.uv.currentData(),
                                 denominator=self.denominator.value() or None,
                                 width=self.width_field.value(), height=self.height_field.value(),
                                 bits=self.depth.currentData(), padding=self.padding.value(),
                                 deviation_mm=self.distance.value(), invert_green=self.flip.isChecked())

    def start(self):
        try:
            node, frames, settings = self.arguments()
            self.frames.setText(frame_text(frames))
            self.notice("")
            self.controller.inspect_poses(baking.Request(node, frames, **settings))
        except (ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
            self.notice(hint(exc), str(exc))

    def matches(self):
        try:
            node, frames, settings = self.arguments()
            job = self.job
            return (job.request.same_scene() and
                    self.doc["jobId"] == job.report["capture"]["source"]["jobId"] and
                    poses.options(node, frames, **settings) == job.request.capture.args)
        except (ValueError, TypeError, RuntimeError, OSError):
            return False

    def render(self):
        try:
            if not self.review or not self.matches():
                raise RuntimeError(tr("目标或参数已变化，请重新检查。"))
            self.notice("")
            self.controller.render_poses(self.review)
        except (ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
            self.notice(hint(exc), str(exc))
            self.result_changed()

    def changed(self, *_):
        if not self._loading:
            self.notice("")
            self.format_text()
            self.result_changed()

    def result_changed(self):
        job = self.job
        idle = not self.controller.active
        self.form.setEnabled(idle)
        self.inspect.setEnabled(bool(idle and self.doc and self.chosen()[1] and self.uv.currentData()))
        self.review = None
        show = False
        text = ""
        if job.report and job.review and self.controller.phase != "capture":
            matches = self.matches()
            if matches and (job.output or job.active or job.ready()):
                show = True
                if self._previous != job.review:
                    self._previous = job.review
                    self._summary = summary(job.report)
                text = self._summary
                if idle and not job.output:
                    self.review = job.review
            elif not job.output and self.doc:
                text = tr("场景、版本或参数已变，请重新检查。")
        if self.controller.baking and job.phase == "failed" and job.request and job.request.same_scene():
            text = hint(job.message)
        self.status.setText(text)
        self.status.setVisible(bool(text))
        self.details.setVisible(show)
        self.confirm.setVisible(bool(self.doc and not (show and job.output)))
        self.confirm.setEnabled(bool(self.review))
        self.confirm.setToolTip(tr("仅烘焙已检查的快照。") if self.review else tr("请先采集并检查。"))
        fitting = self.controller.fit
        direct = self.chosen()[2] == "mesh"
        pending = fitting.active and fitting.request is job.request
        self.fit.setVisible(bool(self.doc and not (show and job.output)))
        fit_caption(self.fit, self.available, tr("查看单帧拟合…") if pending else tr("单帧拟合…"))
        mapping = self.controller.maps.active or self.controller.material.active
        self.maps.setEnabled(idle or mapping)
        fit_caption(self.maps, self.available, tr("查看贴图任务…") if mapping else tr("连续贴图…"))
        self.clip.setEnabled(idle or self.controller.clip.active)
        fit_caption(self.clip, self.available, tr("查看连续任务…") if self.controller.clip.active else tr("连续拟合与预览…"))
        self.fit.setEnabled(bool(direct and (self.review or (pending and show))))
        self.fit.setToolTip(tr("先采集并检查同源三角低模，修正单帧轮廓。") if direct else
                            tr("回绑网格无法直接安装修正，请切换到独立低模。"))
        self.open_folder.setVisible(bool(job.output))
        self.footer.setVisible(bool(job.output))
        if job.output:
            caption = tr("本次烘焙") if show else tr("上次烘焙") if job.request.same_scene() else tr("其他场景的烘焙")
            self.footer.setText(tr("{} · {} · {} 帧").format(caption, label(job.request.shape), job.total))
            self.footer.setToolTip(str(job.output))
            self.open_folder.setToolTip(str(job.output))

    def show_maps(self):
        import shiboken2
        from .map_dialog import MapDialog
        dialog = self.map_dialog
        if dialog is None or not shiboken2.isValid(dialog) or not dialog.isVisible():
            dialog = self.map_dialog = MapDialog(self)
            dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_clip(self):
        import shiboken2
        from .clip_dialog import ClipDialog
        dialog = self.clip_dialog
        if dialog is None or not shiboken2.isValid(dialog) or not dialog.isVisible():
            dialog = self.clip_dialog = ClipDialog(self)
            dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_fit(self):
        try:
            if not self.job.ready() or not self.matches() or self.chosen()[2] != "mesh":
                raise RuntimeError(tr("请先采集并检查同源的独立三角低模。"))
            dialog = self.fit_dialog
            import shiboken2
            if dialog is not None and shiboken2.isValid(dialog):
                if dialog.request is self.job.request and dialog.isVisible():
                    dialog.raise_()
                    dialog.activateWindow()
                    return
                dialog.close()
            self.fit_dialog = FitDialog(self)
            self.fit_dialog.show()
        except (ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
            self.notice(hint(exc), str(exc))

    def show_details(self):
        job = self.job
        if job.report and self.matches():
            Details(self, job.report, job.request.shape, job.request.source, job.output).show()

    def open(self):
        try:
            folder = self.job.output
            if not folder or not folder.is_dir():
                raise OSError(tr("贴图目录不存在。"))
            os.startfile(str(folder))
        except OSError as exc:
            self.notice(tr("无法打开贴图目录，请检查文件位置。"), str(exc))
