"""Motion maps from an independent Maya preview or a saved package."""
from datetime import datetime
import os

from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import clip_peek, map_meta as meta, map_report as report
from .atlas_meta import require
from .clip_maps import LABELS
from .i18n import current_text, tr
from .material_panel import Panel
from .material_task import LABELS as MATERIAL_LABELS
from .fit_dialog import ERRORS, info
from .widgets import LocalizedDialog, ModeTabs, button, combo, fit_caption, row


class MapDialog(LocalizedDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.controller = page, page.controller
        self.job, self.clip = self.controller.maps, self.controller.clip
        self.peek = clip_peek.reader(self.job, meta, meta.program)
        self.root = self.approved = self.doc = self.output = None
        self.refs, self.shapes = [], []
        self._indexed = self._context = None
        self.skipped = 0
        self.error = self.catalog_error = ""
        self.setWindowTitle("Pyrrha · 连续贴图")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self._build()
        self.bind_language()
        self._load()
        self._previews()
        existing = ((self.controller.mapping or self.controller.shading) and not self.job.clip_ref and self.job.ref)
        self.mode.setCurrentIndex(int(bool(existing or (self.refs and not self.shapes))))
        self.mode.currentChanged.connect(self.switch)
        self.list.currentIndexChanged.connect(self.switch)
        self.previews.currentIndexChanged.connect(self.switch)
        self.seams.toggled.connect(self.switch)
        self.risks.locate.connect(self.locate)
        self.controller.changed.connect(self.refresh)
        self.peek.changed.connect(self.refresh)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(480)
        self._select()
        self.refresh()

    def translate_controls(self):
        self.mode.set_titles(tr("从拟合预览烘焙"), tr("工程贴图"))
        self.doc = self.risks.doc = None
        self.refresh()

    def _build(self):
        outer = QtWidgets.QVBoxLayout(self)
        self.mode = ModeTabs(tr("从拟合预览烘焙"), tr("工程贴图"))
        outer.addWidget(self.mode)
        outer.addWidget(self.mode.picker)
        self.list, self.previews = combo(), combo()
        for box in (self.list, self.previews):
            box.setMinimumContentsLength(3)
            box.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.reload = button("刷新", self.rescan)
        self.reload.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        outer.addLayout(row(self.list, self.previews, self.reload))
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        body = QtWidgets.QWidget()
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll)
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(0, 6, 5, 0)
        layout.setSpacing(10)
        self.heading, self.guide, self.summary = info(), info(), info()
        self.heading.setStyleSheet("font-weight: bold;")
        self.seams = QtWidgets.QCheckBox("UV 切缝补样")
        self.seams.setChecked(bool(self.job.clip_ref and self.job.seam_padding and not self.job.stale))
        self.seams.setToolTip("用切缝边界处的方向填充岛外像素。需有扩边，只影响法线贴图。")
        self.seam_help = info()
        self.seam_help.setText("只调整岛外法线颜色，减轻接缝。需有扩边，几何形状保持不变。")
        self.fit = button("连续拟合与预览…", self.show_clip)
        self.risks = report.Risks()
        self.sample = info()
        self.material = Panel(self)
        for widget in (self.heading, self.seams, self.seam_help, self.guide, self.fit,
                       self.summary, self.risks, self.sample, self.material.hint):
            layout.addWidget(widget)
        layout.addStretch(1)
        self.progress = QtWidgets.QProgressBar()
        self.cancel = button("取消任务", self.controller.cancel)
        outer.addLayout(row(self.progress, self.cancel))
        self.note = info()
        outer.addWidget(self.note)
        self.run = button("采集并检查", self.submit)
        self.apply = button("确认烘焙并复核", self.render)
        self.open = button("贴图目录", self.folder)
        self.actions = row(self.run, self.apply, self.open)
        outer.addLayout(self.actions)
        outer.addWidget(self.material.action)
        for item in self.findChildren(QtWidgets.QPushButton):
            item.setDefault(False)
            item.setAutoDefault(False)
        bounds = QtWidgets.QApplication.desktop().availableGeometry(self.page)
        font = self.fontMetrics()
        self.resize(min(max(464, font.horizontalAdvance("0"*60)), int(bounds.width()*.9)),
                    min(max(592, font.height()*37), int(bounds.height()*.85)))

    def selected(self):
        i = self.list.currentIndex()
        return self.refs[i] if 0 <= i < len(self.refs) else None

    def shape(self):
        i = self.previews.currentIndex()
        return self.shapes[i][1] if 0 <= i < len(self.shapes) else None

    def _load(self):
        current = (self.job.ref if self.job.ref and self._indexed != self.job.ref
                   else self.selected() or self.job.ref)
        self.list.blockSignals(True)
        self.list.clear()
        self.refs = []
        self.skipped = 0
        self.catalog_error = ""
        try:
            self.root = meta.current()
            self.refs, self.skipped = meta.catalog()
            self._indexed = self.job.ref
            for i, ref in enumerate(self.refs):
                date = datetime.fromtimestamp((ref.folder/"motion.sha256").stat().st_mtime)
                self.list.addItem("{:%Y-%m-%d %H:%M}    ·    {}…".format(date, ref.id[:12]), ref.id)
                self.list.setItemData(i, ref.id+"\nSHA-256  "+ref.stamp, QtCore.Qt.ToolTipRole)
            if current in self.refs:
                self.list.setCurrentIndex(self.refs.index(current))
        except ERRORS as exc:
            self.catalog_error = str(exc)
        finally:
            self.list.blockSignals(False)

    def _previews(self):
        key = self.previews.currentData()
        if not key and self.job.proof and not self.job.stale:
            key = self.job.proof["capture"]["previewId"]
        ref = self.clip.ref if self.clip.verified() else None
        choices = report.preview_list(ref)
        self._context = ref
        if choices == self.shapes:
            return False
        self.previews.blockSignals(True)
        self.previews.clear()
        self.shapes = choices
        try:
            for i, (uid, shape) in enumerate(choices):
                self.previews.addItem(shape, uid)
                self.previews.setItemData(i, shape+"\n"+uid, QtCore.Qt.ToolTipRole)
                if uid == key or (not key and self.clip.preview and self.clip.preview["shape"] == shape):
                    self.previews.setCurrentIndex(i)
        finally:
            self.previews.blockSignals(False)
        return True

    def _select(self):
        history = bool(self.mode.currentIndex())
        self.list.setVisible(history)
        self.previews.setVisible(not history)
        for box in (self.list, self.previews):
            box.setToolTip(box.currentData(QtCore.Qt.ToolTipRole) or "")
        self.peek.select(self.selected() if history else None)
        self.doc = self.output = None

    def switch(self, *_):
        self.material.discard()
        self.error = ""
        if not self.controller.active and self.job.approval:
            self.controller.release_maps()
        self._select()
        self.refresh()

    def rescan(self):
        self._load()
        self._previews()
        self.switch()

    def show_clip(self):
        self.page.show_clip()
        shape = self.shape()
        if not shape:
            return
        dialog = self.page.clip_dialog
        reader = cmds.listConnections(shape+".visibility", source=True, destination=False, type="pyrFitClip")
        if reader:
            i = dialog.list.findData(cmds.getAttr(reader[0]+".clipId"))
            if i >= 0:
                dialog.mode.setCurrentIndex(1)
                dialog.list.setCurrentIndex(i)

    def _same(self):
        if self.mode.currentIndex():
            return bool(self.selected() and self.selected() == self.job.ref)
        return bool(self.job.proof and self.clip.ref == self.job.clip_ref
                    and self.seams.isChecked() == self.job.seam_padding
                    and self.job.proof["capture"]["previewId"] == self.previews.currentData())

    def submit(self):
        try:
            self.error = ""
            if self.mode.currentIndex():
                ref = self.selected()
                require(ref and ref == self.peek.desired and self.peek.summary, tr("请重新选择连续贴图。"))
                self.controller.verify_maps(ref)
            else:
                self.controller.inspect_maps(self.shape(), seam_padding=self.seams.isChecked())
        except ERRORS as exc:
            self.fail(exc)

    def render(self):
        try:
            self.error = ""
            require(not self.mode.currentIndex() and self._same() and self.job.reviewed(),
                    tr("预览或场景已改变，请重新检查。"))
            self.controller.render_maps(self.approved)
        except ERRORS as exc:
            self.fail(exc)

    def folder(self):
        try:
            ref = self.job.ref
            require(self.job.ready() and self._same(), tr("请先复核所选贴图。"))
            ref.check()
            os.startfile(str(ref.folder))
        except ERRORS as exc:
            self.fail(exc)

    def locate(self, stat, _):
        try:
            doc = self.doc
            require(doc and not self.controller.active and self.root == meta.current()
                    and not cmds.play(q=True, state=True), tr("请先停止播放并确认工程。"))
            if self.mode.currentIndex():
                ref = self.selected()
                require(ref and ref.id == self.list.currentData(), tr("请选择当前结果。"))
                ref.check()
            else:
                require(self._same() and (self.job.reviewed() or self.job.ready()), tr("请重新采集并检查预览。"))
            _, reader = report.scene_match(doc)
            cmds.currentTime(stat["frame"])
            require(cmds.getAttr(reader+".outValid"), tr("该帧的拟合预览不可用，请核对原始片段。"))
            self.error = ""
            self.refresh()
        except ERRORS as exc:
            self.fail(exc)

    def fail(self, exc):
        self.error = str(exc)
        self.refresh()

    def _advice(self, history, current):
        if history:
            if self.catalog_error:
                return self.catalog_error
            if not self.selected():
                return tr("此工程暂无连续贴图，可从拟合预览新建。")
            if self.peek.error:
                return report.problem(self.peek.error)
            return "" if self.peek.summary else tr("正在读取贴图摘要…")
        if not current:
            return tr("先到“连续拟合与预览”复核片段。若场景中已有独立预览，可直接使用。")
        if not self.shape():
            return tr("已复核片段。请核对当前场景并创建独立预览，再返回这里。")
        return ""

    def _content(self, history, ready, review, guide):
        if ready:
            return tr("已独立复核"), self.job.result["report"], self.job.result["bytes"]
        if history:
            fetched = self.peek.summary
            return tr("历史摘要 · 尚未复核"), fetched and fetched["report"], None
        if review:
            return tr("已检查 · 待确认"), self.job.inspection["report"], None
        return (tr("准备采集") if not guide else tr("选择拟合预览")), None, None

    def _note(self, history, running, same, guide, ready, review):
        if running:
            job = self.material.task if self.material.task.active else self.job
            step = tr(MATERIAL_LABELS.get(job.phase) or LABELS.get(job.phase, job.phase))
            return tr("正在取消…") if job.cancel_pending else "    ".join(s for s in (step, current_text(job.message)) if s)
        if self.error:
            return report.problem(self.error)
        if self.controller.active:
            return tr("请等待当前任务结束。")
        if self.controller.mapping and not self.job.stale and self.job.phase in ("failed", "cancelled") and (
                same or not history and not self.job.ref):
            return report.problem(current_text(self.job.message))
        if same and self.job.stale:
            return tr("已切换场景或工程，请重新检查。")
        if ready:
            if (self.controller.shading and self.material.task.ref == self.job.ref
                    and self.material.task.phase in ("failed", "cancelled")):
                return report.problem(current_text(self.material.task.message))
            return self.material.note
        if history:
            suffix = tr(" 已跳过 {} 个异常目录。").format(self.skipped) if self.skipped else ""
            return (tr("复核将重算像素与拟合轨迹。") if not guide else tr("请选择完整的贴图包。"))+suffix
        if review:
            return tr("确认后写入全新目录并自动复算。请为临时文件预留空间。")
        if same and self.job.approval and not self.job.reviewed():
            return tr("输入已变更，请重新检查。")
        return tr("第一步仅采集并检查。完成后可查看风险和预计大小。")

    def refresh(self):
        history = bool(self.mode.currentIndex())
        task = self.material.task if self.material.task.active else self.job
        idle, running = not self.controller.active, task.active
        current = False
        if idle:
            try:
                if self.root != meta.current() or self._indexed != self.job.ref:
                    self._load()
                    self._select()
                if self._previews():
                    self.previews.setToolTip(self.previews.currentData(QtCore.Qt.ToolTipRole) or "")
                current = bool(self._context)
            except ERRORS as exc:
                self.error = str(exc)
        same = idle and self._same()
        review = bool(same and not history and self.job.reviewed())
        ready = bool(same and self.job.ready())
        self.approved = self.job.approval if review else None
        guide = self._advice(history, current) if idle else ""
        self.seams.setVisible(not history)
        self.seams.setEnabled(idle and not guide)
        self.seam_help.setVisible(not history and self.seams.isChecked() and not (ready or review))
        for item in (self.mode, self.previews, self.list, self.reload):
            item.setEnabled(idle)
        intro = (report.preparation(self.clip.result, self.shape())
                 if idle and not history and not guide and not review and not ready else "")
        self.guide.setVisible(bool(guide or intro))
        self.guide.setText(guide or intro)
        self.guide.setToolTip(self.peek.error if history else guide)
        self.fit.setVisible(not history and bool(guide))
        heading, doc, actual = self._content(history, ready, review, guide)
        self.heading.setText(heading if idle else tr("任务进行中"))
        if doc is not self.doc or actual != self.output:
            self.doc, self.output = doc, actual
            if doc:
                summary, tip = report.describe(doc, actual)
                self.summary.setText(summary)
                self.summary.setToolTip(tip)
                self.risks.show_result(doc)
                number = report.image_number(doc, doc["lastFrame"])
                details = [tr("序列  0001 至 {}    ·    每帧包含法线、风险和偏差（mm）").format(number)]
                if self.job.proof and not history:
                    facts = self.job.proof
                    details.append(tr("现场已核对 {:,} 个采样点和 {:,} 个中点样本。").format(
                        facts["total"], facts["midpoints"]["samples"]))
                self.sample.setText("\n".join(details))
        for item in (self.summary, self.risks, self.sample):
            item.setVisible(bool(doc))
        self.material.refresh(ready, doc)
        self.risks.setEnabled(idle)
        self.run.setEnabled(idle and not guide)
        self.run.setVisible(not running)
        self.run.setText((tr("重新复核") if ready else tr("独立重算并复核")) if history else
                         (tr("重新采集并检查") if ready or review else tr("采集并检查")))
        self.apply.setVisible(review)
        self.apply.setEnabled(review)
        self.open.setVisible(ready)
        for item in (self.progress, self.cancel):
            item.setVisible(running)
        self.cancel.setEnabled(running and not task.cancel_pending)
        if running:
            self.progress.setRange(0, max(task.total, 1))
            self.progress.setValue(task.completed)
            self.progress.setFormat("%v / %m    %p%")
        message = self._note(history, running, same, guide, ready, review)
        self.note.setText(message[:357]+"…" if len(message) > 360 else message)
        self.note.setToolTip(self.error or (self.job.message if same and self.job.phase == "failed" else message))
        self._resize(self.width())

    def _resize(self, width):
        self.mode.arrange(width - 24)
        available = width - self.scroll.verticalScrollBar().sizeHint().width() - 32
        fit_caption(self.fit, available)
        fit_caption(self.seams, available - self.fontMetrics().height())
        self.risks.arrange(available)
        need = 38+sum(w.minimumSizeHint().width() for w in (self.apply, self.run, self.open)
                      if not w.isHidden())
        self.actions.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < need else
                                  QtWidgets.QBoxLayout.LeftToRight)
        if self.note.width() > 0:
            self.note.setMinimumHeight(max(self.note.fontMetrics().height(),
                                           self.note.heightForWidth(self.note.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "actions"):
            self._resize(event.size().width())

    def closeEvent(self, event):
        self.timer.stop()
        self.material.discard()
        self.peek.select(None)
        if not self.controller.active and self.job.approval:
            self.controller.release_maps()
        super().closeEvent(event)
