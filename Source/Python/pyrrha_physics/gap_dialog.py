"""Read-only layer inspection linked to the current verified failure dialog."""
import json

from PySide2 import QtCore, QtGui, QtWidgets

from . import diagnostics, failure, gap
from .gap_plot import COLORS, TITLES, GapPlot, short
from .i18n import left_to_right, tr
from .widgets import button, combo, description, fit_report_table, row

Qt = QtCore.Qt
HEADERS = ["连线", "序号", "布三角", "距起点 mm", "上一段 mm", "下一段 mm", "计入下界"]
LIMIT = "最短线可能有多条。只检查当前连线，不能据此判断其他位置是否穿面。"


def guidance(data):
    low = [tr(TITLES[k]) for k in gap.MODES if short(data[k])]
    if low:
        target = tr("动画目标与求解代理") if len(low) == 2 else low[0]
        return tr("{}间距不足以保留当前布层。可增大碰撞体间距，或让折层先离开夹点。").format(target)
    if all(data[k]["state"] == "empty" for k in gap.MODES):
        return tr("两条最短线都未穿过布面。请检查其他碰撞体，或回到报告查看首错剖面。")
    if any(data[k]["state"] not in ("empty","measured") for k in gap.MODES):
        return tr("有连线无法确定穿布次数。请在首错报告查看剖面，复查接触位置。")
    return tr("当前连线未见空间不足。请回到报告检查单侧余量、跟随偏差和首错剖面。")


class GapDialog(QtWidgets.QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.owner = owner
        self.source, self.evidence = owner.source, owner.evidence
        self.job = self.data = self.active_pair = None
        self.closing = False
        self.setWindowTitle(tr("Pyrrha · 首错现场 · 检查夹层"))
        self.report = report = self.evidence["failure"]
        fm = self.fontMetrics()
        available = QtWidgets.QApplication.desktop().availableGeometry(self)
        width = min(max(740, fm.horizontalAdvance("模")*52), int(.94*available.width()))
        self.resize(width, min(int(.88*available.height()), fm.height()*35+128))
        layout = QtWidgets.QVBoxLayout(self)
        self.heading = description(tr("失败任务 {} · 第 {} 帧 · 子步 {}").format(
            self.source.entry.job[:8], diagnostics.short_number(report["frame"]), report["step"]))
        self.heading.setToolTip(self.source.entry.job)
        self.stop = button(tr("取消检查"), self.cancel)
        self.retry = button(tr("重新检查"), self.start)
        self.info = button(tr("技术信息"), self.toggle)
        self.info.setCheckable(True)
        top = row(self.heading, self.stop, self.retry, self.info)
        top.setStretch(0, 1)
        layout.addLayout(top)
        self.first, self.second = combo(), combo()
        self.swap = button(tr("互换"), self.reverse)
        self.swap.setToolTip(tr("交换起点和终点，并反转穿布顺序"))
        choices = row(QtWidgets.QLabel(tr("起点")), self.first, self.swap, QtWidgets.QLabel(tr("终点")), self.second)
        choices.setStretch(1, 1)
        choices.setStretch(4, 1)
        layout.addLayout(choices)
        for i in range(len(report["colliders"])):
            self.add(self.first, i)
        self.status = description()
        font = self.status.font()
        font.setBold(True)
        self.status.setFont(font)
        layout.addWidget(self.status)
        self.scroll = scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        content = QtWidgets.QWidget()
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        body = QtWidgets.QVBoxLayout(content)
        body.setContentsMargins(0, 0, 0, 0)
        self.plot = GapPlot()
        self.plot.picked.connect(self.select)
        body.addWidget(self.plot, 5)
        self.summary = description()
        body.addWidget(self.summary)
        self.table = QtWidgets.QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels([tr(header) for header in HEADERS])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(fm.height()+8)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        # A stretched distance column can hide the heading or its unit.
        header.setStretchLastSection(True)
        for index in range(len(HEADERS)):
            item = self.table.horizontalHeaderItem(index)
            item.setToolTip(item.text())
        self.table.itemSelectionChanged.connect(self.highlight)
        self.table.setMinimumHeight(fm.height()*5)
        body.addWidget(self.table, 4)
        self.note = description()
        self.locate = button(tr("选择此面"), self.locate_face)
        self.locate.setToolTip(tr("在当前显示网格选择同一面，不改变帧和缓存。"))
        self.locate.setVisible(bool(owner.faces.info))
        panel = row(self.note, self.locate)
        panel.setStretch(0, 1)
        body.addLayout(panel)
        self.raw = QtWidgets.QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setMaximumHeight(fm.height()*8)
        self.raw.hide()
        body.addWidget(self.raw)
        self.hint = description(tr(LIMIT))
        body.addWidget(self.hint)
        for control in self.findChildren(QtWidgets.QPushButton):
            control.setAutoDefault(False)
        self.first.activated[int].connect(self.choose_first)
        self.second.currentIndexChanged.connect(self.start)
        self.owner.table.itemSelectionChanged.connect(self.follow)
        self.follow()

    def add(self, control, index):
        b = self.report["colliders"][index]
        name = self.owner.name(b) + (" · " + tr("首错") if index==self.report["failedIndex"] else "")
        control.addItem(name, index)
        control.setItemData(control.count()-1, name+"\n"+b["id"], Qt.ToolTipRole)

    def current(self):
        return (not self.closing and self.owner.evidence is self.evidence
                and self.owner.source is self.source and self.owner.selected() and self.owner.check())

    def choose_first(self, index):
        if self.current():
            self.owner.table.setCurrentItem(self.owner.table.topLevelItem(index))

    def reverse(self):
        if self.current():
            self.choose_first(self.second.currentData())

    def follow(self):
        if not self.current():
            return
        i = self.owner.table.currentItem().data(0, Qt.UserRole)
        if self.active_pair and self.active_pair[0] == i:
            return
        old = self.active_pair
        self.first.setCurrentIndex(i)
        self.second.blockSignals(True)
        try:
            self.second.clear()
            for j in range(len(self.report["colliders"])):
                if j != i:
                    self.add(self.second, j)
            if old:
                self.second.setCurrentIndex(self.second.findData(old[0] if old[1]==i else old[1]))
        finally:
            self.second.blockSignals(False)
        self.start()

    def toggle(self):
        self.raw.setVisible(self.info.isChecked())
        self.scroll.widget().layout().activate()
        if self.info.isChecked():
            self.scroll.ensureWidgetVisible(self.raw)
        else:
            self.scroll.verticalScrollBar().setValue(0)

    def busy(self, active):
        self.stop.setVisible(active)
        self.stop.setEnabled(active)
        self.retry.setVisible(not active)

    def reset(self):
        if self.job:
            self.job.cancel()
            self.job = None
        self.data = None
        self.locate.setEnabled(False)
        self.plot.set_data(None)
        self.table.setRowCount(0)
        self.table.hide()
        self.note.clear()
        self.note.setToolTip("")
        self.summary.clear()
        self.hint.setText(tr(LIMIT))
        self.raw.clear()
        self.status.setToolTip("")

    def start(self, *_):
        if not self.current():
            return
        self.reset()
        self.active_pair = (self.first.currentData(),self.second.currentData())
        for control in (self.first,self.second):
            control.setToolTip(control.currentData(Qt.ToolTipRole))
        try:
            query = gap.options(self.evidence,*self.active_pair)
            self.job = gap.Review(self.source,self.evidence,query)
            self.job.finished.connect(self.completed)
            self.job.progress.connect(self.progress)
            self.destroyed.connect(self.job.cancel)
            self.status.setText(self.job.verifying)
            self.busy(True)
            self.job.start()
        except failure.ERRORS as exc:
            self.error(str(exc))

    def progress(self, message):
        if self.job and self.sender() is self.job and not self.job.stopping:
            self.status.setText(message)

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.stop.setEnabled(False)
            self.status.setText(tr("正在取消夹层检查…"))

    def done(self, result):
        self.closing = True
        self.reset()
        super().done(result)

    def error(self, message, cancelled=False):
        self.reset()
        self.busy(False)
        self.status.setText(tr("已取消夹层检查。") if cancelled else tr(gap.INVALID))
        self.status.setToolTip(tr(gap.INVALID) if message == gap.INVALID else failure.explain(message))
        self.raw.setPlainText(message)

    def completed(self, error, result):
        if self.job is None or self.sender() is not self.job or not self.current():
            return
        cancelled = self.job.cancelled
        self.job = None
        self.busy(False)
        if error or not result:
            self.error(error or gap.INVALID, cancelled)
            return
        self.data = result["gap"]
        self.raw.setPlainText(json.dumps(self.data,ensure_ascii=False,indent=2,allow_nan=False))
        self.populate()

    def populate(self):
        data = self.data
        self.plot.set_data(data, self.owner.faces)
        self.status.setText(guidance(data))
        first = self.report["colliders"][self.active_pair[0]]
        second = self.report["colliders"][self.active_pair[1]]
        thickness = "{:.3f}".format(self.report["thicknessMm"])
        if "secondThicknessMm" in self.report:
            thickness += " / {:.3f}".format(self.report["secondThicknessMm"])
        self.summary.setText(tr("布厚 {} mm · 两侧半径 {:.3f} / {:.3f} mm · 自碰{} · 每段容差 {:.3f} mm").format(
            thickness, first["radiusMm"], second["radiusMm"],
            tr("开") if data["selfContact"] else tr("关"), self.report["toleranceMm"]))
        for mode in gap.MODES:
            line = data[mode]
            depth = [0.] + [h["distanceMm"] for h in line["hits"]] + [line["spanMm"]]
            for i,hit in enumerate(line["hits"]):
                label = tr(TITLES[mode])
                text = [label,str(i+1),self.owner.faces.compact(hit["face"]),"{:.5f}".format(depth[i+1]),
                        "{:.5f}".format(depth[i+1]-depth[i]),"{:.5f}".format(depth[i+2]-depth[i+1]),
                        tr("是") if i in line["selected"] else tr("否")]
                row_id = self.table.rowCount()
                self.table.insertRow(row_id)
                for j,value in enumerate(text):
                    cell = QtWidgets.QTableWidgetItem("  "+value+"  ")
                    cell.setData(Qt.UserRole, (mode,i))
                    cell.setToolTip(self.owner.faces.describe(hit["face"]))
                    if j == 0:
                        cell.setForeground(QtGui.QColor(COLORS[mode]))
                    cell.setTextAlignment(int(Qt.AlignVCenter|(Qt.AlignRight if 1<=j<=5 else Qt.AlignCenter)))
                    self.table.setItem(row_id,j,cell)
        self.table.resizeColumnsToContents()
        summary_width = self.summary.fontMetrics().horizontalAdvance(self.summary.text()) + 4
        fit_report_table(self.table, self.table.horizontalHeader(), self.scroll.viewport(),
                         max(summary_width, self.plot.text_width()))
        rows = min(self.table.rowCount(),6)
        height = self.table.horizontalHeader().sizeHint().height() + 2*self.table.frameWidth() + 6
        height += sum(self.table.rowHeight(i) for i in range(rows))
        self.table.setMinimumHeight(max(self.fontMetrics().height()*5, height))
        self.table.setVisible(self.table.rowCount()>0)
        if self.table.rowCount():
            self.table.setCurrentCell(0,0)
        else:
            self.note.setText(tr("此处没有确定的穿布交点。"))
        advice = (tr("按互不共享顶点的布三角计算，前提是这些面继续覆盖连线。") if data["selfContact"] else
                  tr("自碰关闭，只计单层下界。"))
        self.hint.setText(advice + " " + tr(LIMIT))

    def select(self, mode, i):
        for r in range(self.table.rowCount()):
            if tuple(self.table.item(r,0).data(Qt.UserRole)) == (mode,i):
                self.table.setCurrentCell(r,0)
                return

    def locate_face(self):
        if not self.current() or not self.data or not self.table.selectedItems():
            return
        if not self.owner.face.isEnabled():
            self.note.setText(tr("对象已变化，或当前正在播放、执行任务，暂不能选择。"))
            return
        mode, index = self.table.selectedItems()[0].data(Qt.UserRole)
        self.owner.show_face(self.data[mode]["hits"][index]["face"])
        self.note.setText(self.owner.hint.text())

    def highlight(self):
        selection = self.table.selectedItems()
        self.locate.setEnabled(bool(selection and self.data))
        if not self.data or not selection:
            self.plot.select(None)
            self.note.clear()
            return
        mode, index = selection[0].data(Qt.UserRole)
        self.plot.select((mode,index))
        line = self.data[mode]
        hit = line["hits"][index]
        faces = self.owner.faces
        text = tr("{} · 穿布 {} 次，计入 {} 次 · {} · 顶点 {} · 朝向 {}").format(
            tr(TITLES[mode]), len(line["hits"]), len(line["selected"]), faces.describe(hit["face"]),
            left_to_right(" / ".join(str(v) for v in faces.local_vertices(hit))),
            tr("正") if hit["sign"]>0 else tr("反"))
        self.note.setText(text)
        self.note.setToolTip(tr("两端碰撞三角 {} 和 {}\n布面重心坐标 {}\n面号从 0 开始，按采集顺序。").format(
            line["firstFace"],line["secondFace"],left_to_right(", ".join("{:.7f}".format(v) for v in hit["barycentric"]))))
