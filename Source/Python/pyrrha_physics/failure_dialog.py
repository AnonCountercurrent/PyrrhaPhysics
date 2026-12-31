"""Read-only contact failure diagnostics for one garment and one open Maya scene."""
import os

from maya import cmds
from PySide2 import QtCore, QtGui, QtWidgets

from .i18n import tr
from . import diagnostics, failure, scene
from .failure_faces import Faces
from .locate import Targets
from .widgets import button, combo, description, fit_report_table, row

TITLES = ["碰撞体 / 表面", "距离 mm", "余量 mm", "布三角", "碰撞三角"]
CAUTION = "仅记录首个失败子步。三角面与顶点从 0 编号，三角面号按采集顺序，可能与 Maya 多边形号不同。"


def digits(value):
    return "{:.6f}".format(value)


def advice(data):
    first = data["colliders"][data["failedIndex"]]
    low = [name for field, name in (("target", tr("动画目标")), ("proxy", tr("求解代理")))
           if first[field]["marginMm"] < -data["toleranceMm"]]
    hints = []
    if data["reason"] == "tracking":
        hints.append(tr("跟随偏差超过 0.5 mm。检查运动突变，再分别调整跟随强度和每帧子步。"))
    if low:
        target = tr("动画目标与求解代理") if len(low) == 2 else low[0]
        hints.append(tr("{}余量低于 −0.001 mm。核对布厚与两侧空间，必要时调整轨迹。").format(target))
    return " ".join(hints)


class FailureDialog(QtWidgets.QDialog):
    def __init__(self, panel, history, job_id=None):
        super().__init__(panel)
        self.history = history
        self.controller = panel.controller
        self.notify_face = panel.inspected_face.emit
        self.feedback = QtCore.QElapsedTimer()
        self.job = self.source = self.report = self.targets = None
        self.faces = None
        self.stale = False
        self.evidence = self.section_window = self.gap_window = None
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("Pyrrha · 失败任务 · 首错子步"))
        fm = self.fontMetrics()
        available = QtWidgets.QApplication.desktop().availableGeometry(self)
        width = min(max(670, fm.horizontalAdvance("模") * 51), int(.94 * available.width()))
        self.resize(width, min(max(575, fm.height() * 35), int(.9 * available.height())))
        layout = QtWidgets.QVBoxLayout(self)
        self.choose = combo()
        self.choose.setMinimumContentsLength(15)
        for entry in history.entries:
            self.choose.addItem(entry.label(), entry.job)
            self.choose.setItemData(self.choose.count() - 1, entry.job, QtCore.Qt.ToolTipRole)
        index = self.choose.findData(job_id) if job_id else 0
        self.choose.setCurrentIndex(max(0, index))
        self.retry = button(tr("重新复核"), self.start)
        self.stop = button(tr("取消复核"), self.cancel)
        self.browse = button(tr("任务目录"), self.browse_job)
        toolbar = row(self.choose, self.retry, self.stop, self.browse)
        toolbar.setStretch(0, 1)
        layout.addLayout(toolbar)
        self.note = description()
        font = self.note.font()
        font.setBold(True)
        self.note.setFont(font)
        layout.addWidget(self.note)
        self.guide = description()
        layout.addWidget(self.guide)
        self.pair = description()
        self.pair.hide()
        self.face = button(tr("选择布面"), self.select_face)
        self.face.setToolTip(tr("在当前显示网格选择同一面，保持时间和挂载版本。"))
        self.face.hide()
        pair_row = row(self.pair, self.face)
        pair_row.setStretch(0, 1)
        layout.addLayout(pair_row)
        self.table = QtWidgets.QTreeWidget()
        self.table.setColumnCount(len(TITLES))
        self.table.setHeaderLabels([tr(title) for title in TITLES])
        self.table.setAlternatingRowColors(True)
        self.table.setUniformRowHeights(True)
        self.table.setIndentation(fm.height())
        head = self.table.header()
        head.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        head.setStretchLastSection(True)
        self.table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        for col in range(len(TITLES)):
            self.table.headerItem().setToolTip(col, self.table.headerItem().text(col))
        self.table.itemSelectionChanged.connect(self.actions)
        layout.addWidget(self.table, 1)
        self.detail = description()
        layout.addWidget(self.detail)
        self.pick = button(tr("定位输入对象"), lambda:self.locate(False))
        self.jump = button(tr("仅跳到动画时间"), lambda:self.locate(True))
        self.raw_toggle = button(tr("技术信息"), self.toggle_raw)
        self.raw_toggle.setCheckable(True)
        self.inspect = button(tr("查看剖面…"), self.open_section)
        self.check_gap = button(tr("检查夹层…"), self.open_gap)
        self.check_gap.setToolTip(tr("仅在同一记录有至少两个碰撞体时可用。沿两体最短线复测穿布位置。"))
        layout.addLayout(row(self.inspect, self.check_gap, self.pick, self.jump, self.raw_toggle))
        self.raw = QtWidgets.QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setMaximumHeight(fm.height() * 7)
        self.raw.hide()
        layout.addWidget(self.raw)
        self.hint = description()
        layout.addWidget(self.hint)
        self.guard = QtCore.QTimer(self)
        self.guard.timeout.connect(self.check)
        self.guard.start(500)
        self.choose.currentIndexChanged.connect(self.start)
        self.start()

    def open_section(self):
        from .section_dialog import SectionDialog
        import shiboken2
        if not self.check() or not self.evidence or not self.selected():
            return
        if self.section_window and shiboken2.isValid(self.section_window):
            self.section_window.raise_()
            self.section_window.activateWindow()
            self.section_window.follow()
            return
        self.section_window = SectionDialog(self)
        self.section_window.show()

    def open_gap(self):
        from .gap_dialog import GapDialog
        import shiboken2
        if not self.check() or not self.check_gap.isEnabled():
            return
        if self.gap_window and shiboken2.isValid(self.gap_window) and not self.gap_window.closing:
            self.gap_window.raise_()
            self.gap_window.activateWindow()
            self.gap_window.follow()
            return
        self.gap_window = GapDialog(self)
        self.gap_window.show()

    def toggle_raw(self):
        self.raw.setVisible(self.raw_toggle.isChecked())

    def entry(self):
        return self.history.entries[self.choose.currentIndex()]

    def clear(self):
        import shiboken2
        self.evidence = None
        if self.section_window and shiboken2.isValid(self.section_window):
            self.section_window.close()
        self.section_window = None
        if self.gap_window and shiboken2.isValid(self.gap_window):
            self.gap_window.close()
        self.gap_window = None
        if self.job:
            self.job.cancel()
            self.job = None
        self.source = self.report = self.targets = self.faces = None
        self.face.hide()
        self.pair.hide()
        self.pair.clear()
        self.table.clear()
        self.guide.clear()
        self.detail.clear()
        self.hint.clear()
        self.feedback.invalidate()
        self.raw.clear()
        self.stop.hide()
        self.retry.show()
        self.actions()

    def start(self, *_):
        self.clear()
        if not self.check():
            return
        entry = self.entry()
        self.raw.setPlainText("{}\ninput SHA-256\n{}\n{}".format(self.directory(), entry.fingerprint, entry.message))
        if entry.request_hash:
            self.raw.appendPlainText("pair.json SHA-256\n" + entry.request_hash)
        status = diagnostics.problem(entry.message, {}, joint=bool(entry.request_hash)).text
        self.guide.setText(tr("原任务状态 · {}").format(status))
        self.retry.setEnabled(entry.recorded)
        if not entry.recorded:
            self.note.setText(tr(failure.MISSING))
            return
        try:
            self.source = failure.Source(self.history, entry)
            self.job = failure.Review(self.source)
            self.job.finished.connect(self.completed)
            self.destroyed.connect(self.job.cancel)
            self.retry.hide()
            self.stop.setEnabled(True)
            self.stop.show()
            self.note.setText(self.job.verifying)
            self.job.start()
        except failure.ERRORS as exc:
            self.error(str(exc))

    def error(self, message, cancelled=False):
        self.job = self.source = None
        self.stop.hide()
        self.retry.show()
        if cancelled:
            self.note.setText(tr("已取消检查。"))
        elif message in (failure.CHANGED, failure.MISSING, failure.STALE):
            self.note.setText(tr(message))
        else:
            self.note.setText(tr(failure.INVALID))
        self.raw.appendPlainText(message)
        self.actions()

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.stop.setEnabled(False)
            self.note.setText(tr("正在取消复核…"))

    def done(self, result):
        self.guard.stop()
        self.clear()
        super().done(result)

    def check(self):
        if self.stale:
            return False
        try:
            self.history.verify()
        except failure.ERRORS:
            self.stale = True
            self.guard.stop()
            self.clear()
            for widget in (self.choose, self.retry, self.browse):
                widget.setEnabled(False)
            self.note.setText(tr(failure.STALE))
            return False
        if self.source:
            try:
                self.source.verify()
            except failure.ERRORS:
                self.clear()
                self.note.setText(tr(failure.CHANGED))
                return False
        self.actions()
        return True

    def directory(self):
        return self.history.project / "cache" / "pyrrha" / self.entry().job

    def browse_job(self):
        try:
            directory = self.directory()
            if self.check() and directory.is_dir() and directory.resolve() == directory.absolute():
                os.startfile(str(directory))
        except failure.ERRORS as exc:
            self.hint.setText(tr("无法打开任务目录。") + " " + str(exc))

    def completed(self, error, event):
        if self.job is None or self.sender() is not self.job or not self.check():
            return
        cancelled = self.job.cancelled
        self.job = None
        self.stop.hide()
        self.retry.show()
        if error or not event:
            self.error(error or failure.INVALID, cancelled)
            return
        try:
            self.evidence = event
            self.report = data = event["failure"]
            self.faces = Faces(event)
            self.targets = Targets(cmds.ls(self.history.uid, long=True)[0], data["fps"])
            self.raw.appendPlainText("record SHA-256\n" + event["recordSha256"])
            self.populate(data)
        except failure.ERRORS as exc:
            self.clear()
            self.error(str(exc))

    def name(self, item):
        identity = item["id"]
        node = self.targets.resolve(identity) or self.targets.name(identity)
        return node.rsplit("|", 1)[-1] if node else identity[:8]

    def populate(self, data):
        failed = data["failedIndex"]
        name = self.name(data["colliders"][failed])
        why = tr("跟随超限") if data["reason"] == "tracking" else tr("余量不足")
        self.note.setText(tr("解算失败 · 第 {} 帧 · 子步 {} · {} · {}").format(
            diagnostics.short_number(data["frame"]), data["step"], name, why))
        self.guide.setText(advice(data))
        if self.faces.info:
            self.pair.setText(self.faces.legend())
            self.pair.setToolTip(tr("A 和 B 按衣件标识排序，不表示内外顺序。距离取自失败子步，两面均为局部编号。"))
            self.pair.show()
            self.face.show()
            for name, member in zip(self.faces.names, self.faces.info["members"]):
                self.raw.appendPlainText("{}  {}\njob {}\ninput SHA-256\n{}".format(
                    name, member["clothId"], member["jobId"], member["inputHash"]))
        for index, item in enumerate(data["colliders"]):
            label = tr("首错") if index == failed else (tr("超限") if item["failed"] else tr("通过"))
            group = QtWidgets.QTreeWidgetItem([self.name(item) + " · " + label])
            group.setData(0, QtCore.Qt.UserRole, index)
            group.setToolTip(0, self.name(item) + "\n" + item["id"])
            self.table.addTopLevelItem(group)
            group.setExpanded(True)
            group.setFirstColumnSpanned(True)
            if item["failed"]:
                group.setForeground(0, QtGui.QColor("#ffbf81"))
            for which, title in (("target", tr("动画目标")), ("proxy", tr("求解代理"))):
                pair = item[which]
                low = pair["marginMm"] < -data["toleranceMm"]
                child = QtWidgets.QTreeWidgetItem([
                    title + (" · " + tr("不足") if low else ""), digits(pair["distanceMm"]), digits(pair["marginMm"]),
                    self.faces.compact(pair["clothFace"]), str(pair["colliderFace"])])
                child.setToolTip(0, child.text(0))
                child.setToolTip(3, self.faces.describe(pair["clothFace"]))
                group.addChild(child)
                child.setData(0, QtCore.Qt.UserRole, index)
                if low:
                    child.setForeground(2, QtGui.QColor("#ffbf81"))
                for col in range(1, len(TITLES)):
                    child.setText(col, "  " + child.text(col) + "  ")
                    child.setTextAlignment(col, int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter))
        fit_report_table(self.table, self.table.header(), self.table.viewport())
        self.table.setCurrentItem(self.table.topLevelItem(failed))
        self.actions()

    def selected(self):
        current = self.table.currentItem()
        if self.report and current:
            return self.report["colliders"][current.data(0, QtCore.Qt.UserRole)]

    def current_surface(self):
        row = self.table.currentItem()
        parent = row.parent()
        return "proxy" if parent and parent.indexOfChild(row) == 1 else "target"

    def current_face(self):
        return self.selected()[self.current_surface()]["clothFace"]

    def select_face(self):
        if self.check() and self.face.isEnabled():
            self.show_face(self.current_face())

    def show_face(self, face):
        try:
            self.faces.select(self.source, face)
            self.notify_face()
            self.hint.setText(tr("已在当前显示网格上选择 {}。失败子步的位置请看剖面。").format(self.faces.describe(face)))
        except failure.ERRORS as exc:
            self.hint.setText(failure.explain(str(exc)))
        self.feedback.start()

    def actions(self):
        item = self.selected()
        enabled = False
        self.face.setEnabled(False)
        if item:
            ready = not self.controller.active and not cmds.play(query=True, state=True)
            if self.faces.info:
                ready = ready and self.faces.connected()
                self.face.setEnabled(ready)
                self.face.setText(tr("选择 {} 面").format(self.faces.compact(self.current_face())))
            enabled = bool(ready and self.targets.resolve(item["id"]))
            self.detail.setText(tr("{} · 最大跟随偏差 {} mm（顶点 {}）\n布厚 {} mm · 接触半径 {} mm · 最低距离 {} mm").format(
                self.name(item), digits(item["trackingMm"]), item["trackingVertex"],
                diagnostics.short_number(failure.thickness(self.report, self.current_face())),
                diagnostics.short_number(item["radiusMm"]), digits(failure.required(item, self.current_surface()))))
            hint = (tr("跳帧保留当前缓存，只查看动画时间。") if enabled else
                    tr("对象或帧率不匹配，或当前正在播放或执行任务，暂不可定位。"))
            if self.feedback.isValid() and self.feedback.elapsed() < 4000:
                hint = self.hint.text()
            elif self.faces.info:
                cache = scene.cache_for(scene.current())
                group = cmds.getAttr(cache + ".layerGroup") if cache and cmds.getAttr(cache + ".enabled") else ""
                active = tr("当前联合回放 {}").format(group[:8]) if group else tr("保留当前显示")
                hint = tr("失败组 {} · {}。当前动画可能与记录不同。 {}").format(self.entry().job[:8], active, hint)
            else:
                hint = " ".join((tr("现场已复核。"), tr(CAUTION), hint))
            self.hint.setText(hint)
        self.inspect.setEnabled(bool(item and self.evidence))
        self.check_gap.setEnabled(bool(item and self.evidence and len(self.report["colliders"]) >= 2))
        self.pick.setEnabled(enabled)
        self.jump.setEnabled(enabled)

    def locate(self, jump):
        if self.check() and self.pick.isEnabled():
            try:
                if self.faces.info:
                    self.faces.current_meshes()
                self.targets.act(self.selected()["id"], self.report["frame"] if jump else None)
            except failure.ERRORS as exc:
                self.hint.setText(failure.explain(str(exc)))
                self.feedback.start()
