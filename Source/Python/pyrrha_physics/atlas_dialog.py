"""Modeless project normal atlas window, independent of the current scene selection."""
import json
import os
from queue import Empty, Queue
from threading import Thread

from maya import OpenMayaUI
from PySide2 import QtCore, QtGui, QtWidgets
import shiboken2

from . import atlas, tasks
from .atlas_compose import Compose
from .atlas_mixer import Mixer
from .atlas_run import LABELS
from .i18n import current_text, load_language, tr
from .widgets import LocalizedDialog, button, row


_window = None
ERRORS = (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError, IndexError)


def show(*_):
    global _window
    if _window is None or not shiboken2.isValid(_window):
        parent = shiboken2.wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), QtWidgets.QWidget)
        load_language()
        _window = AtlasDialog(parent)
    _window.show()
    _window.raise_()
    _window.activateWindow()
    return _window


def close():
    global _window
    if _window is not None and shiboken2.isValid(_window):
        _window.close()
        _window.deleteLater()
    _window = None


def _scan(project, mailbox):
    # Filesystem only. This thread owns no Qt or Maya object.
    try:
        mailbox.put((atlas.catalog(project), ""))
    except ERRORS as exc:
        mailbox.put((None, str(exc)))


def line():
    label = QtWidgets.QLabel()
    label.setTextFormat(QtCore.Qt.PlainText)
    label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    return label


class AtlasDialog(LocalizedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.controller = tasks.instance()
        self.job = self.controller.atlas
        self.key = self.mailbox = self.prefer = self.detail = None
        self.skipped = ()
        self.counts = None
        self.status_key = None
        self.showing_task = False
        self.setWindowTitle("Pyrrha  ·  褶皱图层")
        self.setWindowFlag(QtCore.Qt.WindowContextHelpButtonHint, False)
        self.project = line()
        self.refresh = button("刷新工程", self.scan)
        self.errors = button("跳过记录", self.show_errors)
        self.errors.setEnabled(False)
        self.tabs = QtWidgets.QTabWidget()
        self.status = line()
        self.waiting = False
        self.progress = QtWidgets.QProgressBar()
        self.cancel = button("取消任务", self.controller.cancel)
        self.open_folder = button("任务目录", self.open_path)
        self.compose = Compose(self)
        self.mixer = Mixer(self)
        self.tabs.addTab(self.compose, tr("组装图层"))
        self.tabs.addTab(self.mixer, tr("混合输出"))
        box = QtWidgets.QVBoxLayout(self)
        header = row(self.project, self.errors, self.refresh)
        header.setStretch(0, 1)
        box.addLayout(header)
        box.addWidget(self.tabs, 1)
        box.addWidget(self.progress)
        actions = row(self.status, self.cancel, self.open_folder)
        actions.setStretch(0, 1)
        box.addLayout(actions)
        self.project.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        for widget in self.findChildren(QtWidgets.QPushButton):
            widget.setAutoDefault(False)
        self.bind_language()
        self.controller.changed.connect(self.task_changed)
        self.controller.ended.connect(self.finished)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.task_changed()
        metrics = self.fontMetrics()
        self.resize(max(820, metrics.horizontalAdvance("0"*102)+60),
                    max(620, 32*metrics.height()+100))
        if parent:
            available = QtWidgets.QApplication.desktop().availableGeometry(parent)
            self.resize(min(self.width(), available.width()-32), min(self.height(), available.height()-64))

    def translate_controls(self):
        self.tabs.setTabText(0, tr("组装图层"))
        self.tabs.setTabText(1, tr("混合输出"))
        self.compose.translate_controls()
        self.mixer.translate_controls()
        self._project_text()
        if self.status_key:
            self.notice_key(self.status_key, self.waiting)
        elif self.showing_task:
            self.task_changed()

    def _project_text(self):
        if not self.key:
            return
        self.errors.setText(tr("跳过 {} 项").format(len(self.skipped)))
        if self.mailbox:
            self.project.setText(tr("正在读取工程中的清单…"))
        elif self.counts is None:
            self.project.setText(tr("读取工程失败"))
        else:
            self.project.setText(tr("{}  ·  {} 个候选帧  ·  {} 份图层").format(self.key[0].name, *self.counts))

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start(220)
        self.tick()
        self.compose.controls()
        self.task_changed()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def notice_key(self, source, waiting=False):
        self.notice(tr(source), waiting)
        self.status_key = source

    def notice(self, message, waiting=False):
        self.status_key = None
        self.showing_task = False
        self.waiting = waiting
        self.status.setText(message)
        self.status.setToolTip(message)

    def submit(self, fn):
        try:
            if not self.sync():
                return
            fn()
        except ERRORS as exc:
            self.notice(str(exc))
            self.controls()

    def sync(self):
        key = atlas.current(), self.job.epoch
        if self.key == key:
            return True
        self.key = key
        self.mailbox = self.prefer = None
        self.skipped = ()
        if self.detail:
            self.detail.close()
        self.errors.setEnabled(False)
        self.compose.reset()
        self.mixer.load(())
        self.tabs.setCurrentIndex(0)
        self.notice_key("请从当前工程选择已烘焙帧或已发布图层。")
        self.scan()
        return False

    def scan(self, *_):
        if not self.key or self.mailbox:
            return
        self.project.setToolTip(str(self.key[0]))
        self.refresh.setEnabled(False)
        self.mailbox = Queue()
        self._project_text()
        Thread(target=_scan, args=(self.key[0], self.mailbox), daemon=True).start()

    def tick(self):
        try:
            if not self.sync() or self.mailbox is None:
                return
            data, error = self.mailbox.get_nowait()
            self.mailbox = None
            self.refresh.setEnabled(True)
            self.skipped = data.skipped if data else ()
            self.counts = (len(data.poses), len(data.atlases)) if data else None
            self._project_text()
            self.errors.setEnabled(bool(self.skipped))
            self.compose.load(data.poses if data else ())
            self.mixer.load(data.atlases if data else (), self.prefer)
            self.prefer = None
            if error:
                self.notice(error)
                return
            if self.controller.active:
                self.task_changed()
        except Empty:
            return
        except ERRORS as exc:
            self.notice(str(exc))

    def controls(self):
        active = self.controller.active
        self.tabs.setEnabled(not active)
        self.cancel.setVisible(active and self.job.active)
        self.cancel.setEnabled(not self.job.cancel_pending)
        self.progress.setVisible(active and self.job.active)
        self.open_folder.setEnabled(bool(self.job.directory and self.key and not self.job.stale and
                                         self.job.request.project == self.key[0]))
        self.compose.controls()
        self.mixer.controls()

    def task_changed(self):
        self.controls()
        job = self.job
        if self.controller.active and not job.active:
            self.notice_key("管理器正在处理其他任务。", waiting=True)
        elif job.phase == "detached" and self.controller.is_atlas:
            self.notice_key("场景或工程已变，文件可能已发布，请刷新并重新核验。")
        elif job.request is not None and self.key == (job.request.project, job.epoch) and not job.stale:
            heading = tr("等待取消") if job.cancel_pending else tr(LABELS.get(job.phase, job.phase))
            if not job.cancel_pending and job.phase in ("starting", "failed", "cancelled"):
                heading = {"starting": tr("启动程序"), "failed": tr("失败"), "cancelled": tr("已取消")}[job.phase]
            self.notice("  ·  ".join(x for x in (heading, current_text(job.message)) if x))
            self.showing_task = True
            self.progress.setRange(0, job.total)
            self.progress.setValue(job.completed)

    def finished(self):
        try:
            if not self.sync() or not self.controller.is_atlas:
                if self.controller.baking and self.controller.phase == "baked":
                    self.scan()
                self.controls()
                if not self.controller.active and self.waiting:
                    self.notice("")
                return
            job = self.job
            if job.phase == "atlasReview":
                self.compose.reviewed()
            elif job.phase == "atlasPublished":
                self.prefer = job.verified
                self.mailbox = None
                self.scan()
                self.tabs.setCurrentIndex(1)
            elif job.phase in ("mixed", "mixVerified"):
                self.mixer.result()
            elif job.phase == "failed":
                self.mixer.forget_result()
            self.task_changed()
        except ERRORS as exc:
            self.notice(str(exc))

    def open_path(self):
        try:
            if self.sync() and self.job.directory and self.job.request.project == self.key[0]:
                from .atlas_meta import plain
                os.startfile(str(plain(self.key[0], self.job.directory)))
        except ERRORS as exc:
            self.notice(str(exc))

    def show_errors(self):
        self.show_details(tr("未列入的目录"), "\n\n".join(
            "{}/{}\n{}".format(*item) for item in self.skipped))

    def show_details(self, title, data):
        if self.detail:
            self.detail.close()
            self.detail.deleteLater()
        dialog = self.detail = QtWidgets.QDialog(self)
        dialog.setWindowTitle(title)
        text = QtWidgets.QPlainTextEdit()
        text.setReadOnly(True)
        text.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        text.setPlainText(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2))
        QtWidgets.QVBoxLayout(dialog).addWidget(text)
        dialog.resize(min(680, self.width()), min(480, self.height()))
        dialog.show()
