"""A separate decision for fitting, inspecting Maya and installing motion."""
from datetime import datetime

from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import clip_meta as meta, clip_peek, clip_report as report
from .clip_run import LABELS
from .clip_settings import Settings
from .fit_dialog import ERRORS, info
from .i18n import current_text, tr
from .widgets import LocalizedDialog, ModeTabs, button, combo, fit_caption, row


class ClipDialog(LocalizedDialog):
    def __init__(self, page):
        super().__init__(page)
        self.setWindowTitle("Pyrrha · 连续拟合与预览")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.page = page
        self.controller = page.controller
        self.job = self.controller.clip
        self.peek = clip_peek.reader(self.job)
        self.shown = self.approved = self.root = None
        self.error = self.invalid = self.catalog_error = ""
        self._indexed = self.job.result
        self._shown_key = None
        self.refs = []
        self.skipped = 0
        self._build()
        self.bind_language()
        self._bind()
        self._load()
        resume = (self.controller.clipping and self.job.request is None
                  and self.job.ref is not None and self.selected() == self.job.ref)
        self.mode.setCurrentIndex(int(not self.settings.request or resume))
        self.mode.currentChanged.connect(self.switch)
        self.list.currentIndexChanged.connect(self.switch)
        self.settings.edited.connect(self.edit)
        self.settings.invalid.connect(self.fail)
        self.metrics.locate.connect(self.locate)
        self.controller.changed.connect(self.refresh)
        self.peek.changed.connect(self.refresh)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(400)
        self._select()
        self.refresh()

    def translate_controls(self):
        self.mode.set_titles(tr("新建片段"), tr("工程片段"))
        self.settings.translate_controls()
        self._shown_key = None
        self.metrics.doc = None
        self._validate()
        self.refresh()

    def _build(self):
        outer = QtWidgets.QVBoxLayout(self)
        self.mode = ModeTabs(tr("新建片段"), tr("工程片段"))
        outer.addWidget(self.mode)
        outer.addWidget(self.mode.picker)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        body = QtWidgets.QWidget()
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll)
        content = QtWidgets.QVBoxLayout(body)
        content.setContentsMargins(0, 4, 5, 0)
        content.setSpacing(9)
        self.history = QtWidgets.QWidget()
        history = QtWidgets.QVBoxLayout(self.history)
        history.setContentsMargins(0, 0, 0, 0)
        self.list = combo()
        self.list.setMinimumContentsLength(3)
        self.list.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.reload = button("刷新", self.rescan)
        self.reload.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        pick = row(self.list, self.reload)
        pick.setStretch(0, 1)
        history.addLayout(pick)
        content.addWidget(self.history)
        self.settings = Settings()
        self.guide = info()
        self.summary = info()
        self.run = button("拟合并复核", self.submit)
        self.metrics = report.Metrics()
        self.evidence = info()
        self.limits = info("检查采集目标的线性运动和不相邻的低模面。实际动画另查子步中点，"
                           "两次采样之间仍可能发生接触。")
        for item in (self.settings, self.guide, self.summary, self.run, self.metrics,
                     self.evidence, self.limits):
            content.addWidget(item)
        content.addStretch(1)
        self.progress = QtWidgets.QProgressBar()
        self.cancel = button("取消任务", self.controller.cancel)
        outer.addLayout(row(self.progress, self.cancel))
        self.note = info()
        outer.addWidget(self.note)
        self.check = button("核对当前场景", self.audit)
        self.apply = button("确认创建预览", self.install)
        self.apply.setToolTip("保留原网格和材质，新建独立网格。预览区间以外自动隐藏。")
        self.actions = row(self.check, self.apply)
        outer.addLayout(self.actions)
        self.maps = button("从拟合预览烘焙连续贴图…", self.page.show_maps)
        outer.addWidget(self.maps)
        for item in self.findChildren(QtWidgets.QPushButton):
            item.setAutoDefault(False)
            item.setDefault(False)
        bounds = QtWidgets.QApplication.desktop().availableGeometry(self.page)
        font = self.fontMetrics()
        self.resize(min(max(445, font.horizontalAdvance("0"*60)), int(bounds.width()*.9)),
                    min(max(665, font.height()*40), int(bounds.height()*.86)))

    def _bind(self):
        req = self.page.job.request
        if req and req.capture.info["receiver"]["kind"] != "mesh":
            req = None
        if req is not self.settings.request:
            self.settings.bind(req, self.job.submission if req and self.job.request is req else None)
            self._validate()
            self._shown_key = None

    def _validate(self):
        self.invalid = ""
        if self.settings.request:
            try:
                self.settings.validated()
            except ERRORS as exc:
                self.invalid = str(exc)

    def selected(self):
        index = self.list.currentIndex()
        return self.refs[index] if 0 <= index < len(self.refs) else None

    def _load(self):
        previous = self.selected() or self.job.ref
        self.list.blockSignals(True)
        self.list.clear()
        self.catalog_error = ""
        self.refs = []
        self.skipped = 0
        try:
            self.root = meta.current()
            self.refs, self.skipped = meta.catalog()
            for i, ref in enumerate(self.refs):
                modified = (ref.folder/"clip.sha256").stat().st_mtime
                date = datetime.fromtimestamp(modified).strftime("%Y-%m-%d %H:%M")
                self.list.addItem("{}    ·    {}…".format(date, ref.id[:12]), ref.id)
                self.list.setItemData(i, ref.id+"\nSHA-256  "+ref.stamp, QtCore.Qt.ToolTipRole)
            if previous in self.refs:
                self.list.setCurrentIndex(self.refs.index(previous))
        except ERRORS as exc:
            self.catalog_error = str(exc)
        finally:
            self.list.blockSignals(False)

    def rescan(self):
        self._load()
        self.switch()

    def _select(self):
        history = self.mode.currentIndex() == 1
        self.history.setVisible(history)
        self.settings.setVisible(not history and bool(self.settings.request))
        self.list.setToolTip(self.list.currentData(QtCore.Qt.ToolTipRole) or "")
        self.peek.select(self.selected() if history else None)
        self._shown_key = None

    def _discard(self):
        self.approved = None
        if not self.controller.active and self.job.approval:
            self.controller.release_clip()

    def switch(self, *_):
        self.error = ""
        self._select()
        self._discard()
        self.refresh()

    def edit(self):
        self.error = ""
        self._validate()
        self._discard()
        self.refresh()

    def fail(self, message):
        self.error = str(message)
        self._discard()
        self.refresh()

    def _current(self):
        try:
            return (self.settings.request and self.page.job.request is self.settings.request
                    and self.controller.phase != "capture" and self.page.matches() and self.page.job.ready())
        except ERRORS:
            return False

    def _same(self):
        if self.mode.currentIndex():
            return self.selected() is not None and self.selected() == self.job.ref
        return bool(self._current() and self.settings.matches(self.job))

    def submit(self):
        try:
            self.error = ""
            if self.mode.currentIndex():
                selected = self.selected()
                meta.require(selected and self.peek.desired == selected and self.peek.summary, tr("请重新选择片段。"))
                self.controller.verify_clip(selected)
            else:
                meta.require(self._current(), tr("请重新采集并检查独立低模。"))
                self.controller.fit_clip(**self.settings.values())
                self.settings.more.setChecked(False)
        except ERRORS as exc:
            self.fail(exc)

    def audit(self):
        try:
            meta.require(self._same(), tr("选择或输入已改变，请重新核对。"))
            self.error = ""
            self.controller.audit_clip(self.shown)
        except ERRORS as exc:
            self.fail(exc)

    def install(self):
        try:
            meta.require(self._same(), tr("选择或输入已改变，请重新核对。"))
            self.error = ""
            self.controller.preview_clip(self.approved)
        except ERRORS as exc:
            self.fail(exc)

    def locate(self, stat, side):
        try:
            meta.require(not self.controller.active and self._same() and not self.job.stale,
                         tr("请先核对当前场景和已复核片段。"))
            doc = self.job.result
            mesh = report.mesh_name(doc[side]["shapeId"]) if side else None
            meta.require(not side or mesh, tr("当前场景中未找到对应网格。"))
            cmds.currentTime(report.at_frame(stat, doc["substeps"]))
            if mesh:
                meta.require(cmds.polyEvaluate(mesh, vertex=True) == doc[side]["vertices"],
                             tr("当前网格的点数不同。"))
                cmds.select("{}.vtx[{}]".format(mesh, stat["vertex"]), replace=True)
            self.error = ""
            self.refresh()
        except ERRORS as exc:
            self.fail(exc)

    def _guide(self, history, active):
        if history:
            if self.catalog_error:
                return self.catalog_error
            if not self.selected():
                return tr("当前工程没有可选片段，请先从已采集的独立低模新建片段。")
            if self.peek.error:
                return report.problem(self.peek.error)
            if not self.peek.summary:
                return tr("正在读取片段信息…")
            return ""
        if not active and not self._current():
            return (tr("请在输出页选择独立低模，填入连续帧段（如 24-143），再点击“采集并检查”。"
                    " 也可以到“工程片段”选择已有结果。"))
        return self.invalid

    def _show_report(self, doc, verified, interactive):
        if doc and self._shown_key != (doc["id"], doc["manifestSha256"], verified):
            text, tip = report.describe(doc)
            self.summary.setText(text)
            self.summary.setToolTip(tip)
            self._shown_key = (doc["id"], doc["manifestSha256"], verified)
        self.settings.title.setVisible(not verified)
        self.summary.setVisible(bool(doc))
        self.metrics.setVisible(verified)
        self.metrics.setEnabled(interactive)
        if verified:
            self.metrics.show_result(doc)

    def _status(self, running, history, guide, same, verified):
        job = self.job
        if running:
            return tr("正在取消…") if job.cancel_pending else "    ".join(
                s for s in (tr(LABELS.get(job.phase, job.phase)), current_text(job.message)) if s)
        if self.error:
            return report.problem(self.error)
        if self.controller.active:
            return tr("请等待当前任务结束。")
        if same and job.stale:
            return tr("场景或工程已切换，请重新复核。")
        if same and job.phase in ("failed", "cancelled", "clipRejected"):
            return report.problem(current_text(job.message))
        if verified:
            if job.preview:
                return tr("已创建 {}。区间外隐藏，原网格仍保留。").format(job.preview["transform"])
            if self.approved:
                return tr("确认后新建独立网格，保留原网格。预览在区间外隐藏。")
            return tr("请检查误差，再核对当前场景。")
        if history:
            skipped = tr(" 已跳过 {} 个异常目录。").format(self.skipped) if self.skipped else ""
            return (tr("从当前工程选择片段。") if guide else tr("仅显示文件摘要。使用前须独立重算。"))+skipped
        return tr("新建片段会逐帧拟合并独立重算。") if not guide else tr("需要连续的整数帧。")

    def refresh(self):
        job, owner = self.job, self.controller
        idle, running = not owner.active, job.active
        history = bool(self.mode.currentIndex())
        if idle:
            self._bind()
            self.settings.setVisible(not history and bool(self.settings.request))
            try:
                if self.root != meta.current() or (
                        not history and job.result and not job.stale and self._indexed is not job.result):
                    self._indexed = job.result
                    self._load()
                    self._select()
            except ERRORS as exc:
                self.catalog_error = str(exc)
        same = bool(idle and self._same())
        current = bool(same and not job.stale)
        verified = bool(current and job.result)
        if idle and self.approved and not current:
            self._discard()
        self.shown = job.token if verified else None
        self.approved = job.approval if verified and job.reviewed() else None
        guide = self._guide(history, running)
        self.mode.setEnabled(idle)
        self.history.setEnabled(idle)
        self.settings.setEnabled(bool(idle and self._current()))
        self.guide.setVisible(bool(guide))
        self.guide.setText(guide)
        self.guide.setToolTip(self.peek.error if history else guide)
        doc = job.result if verified else self.peek.summary if history else None
        self._show_report(doc, verified, idle and current)
        self.run.setVisible(not running)
        self.run_caption = ((tr("重新复核") if history else tr("重新拟合并复核")) if verified else
                            (tr("独立重算并复核") if history else tr("拟合并复核")))
        self.run.setEnabled(bool(idle and not guide))
        self.progress.setVisible(running)
        self.cancel.setVisible(running)
        self.cancel.setEnabled(running and not job.cancel_pending)
        if running:
            self.progress.setRange(0, max(job.total, 1))
            self.progress.setValue(job.completed)
            self.progress.setFormat("%v / %m   %p%")
        self.evidence.setVisible(bool(verified and job.proof))
        if verified and job.proof:
            self.evidence.setText(report.evidence(job.proof))
        self.check.setEnabled(verified and job.ready())
        self.apply.setEnabled(bool(self.approved))
        self.maps.setVisible(bool(verified and job.verified()))
        note = self._status(running, history, guide, same, verified)
        self.note.setToolTip(self.error or (job.message if same and job.phase == "failed" else note))
        if len(note) > 360:
            note = note[:357]+"…"
        if note != self.note.text():
            self.note.setText(note)
        self._resize(self.width())

    def closeEvent(self, event):
        self.timer.stop()
        self.peek.select(None)
        self._discard()
        super().closeEvent(event)

    def _resize(self, width):
        self.mode.arrange(width - 24)
        available = width - self.scroll.verticalScrollBar().sizeHint().width() - 30
        fit_caption(self.run, available, getattr(self, "run_caption", None))
        fit_caption(self.maps, width - 24)
        self.metrics.arrange(available)
        self.settings.arrange(available)
        need = self.check.minimumSizeHint().width()+self.apply.minimumSizeHint().width()+36
        self.actions.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < need else
                                  QtWidgets.QBoxLayout.LeftToRight)
        w = self.note.width()
        if w > 0:
            self.note.setMinimumHeight(max(self.note.fontMetrics().height(), self.note.heightForWidth(w)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "actions"):
            self._resize(event.size().width())
