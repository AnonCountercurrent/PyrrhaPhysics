"""Edit offline coefficient rows explicitly in the published layer and region order."""
from ._qt import QtCore, QtWidgets

from . import atlas
from .i18n import left_to_right, tr
from .widgets import button, combo, description, row


class Coefficients(QtCore.QAbstractTableModel):
    def __init__(self, parent, ref):
        super().__init__(parent)
        self.ref = ref
        self.frames = []
        self.tables = []

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() or not self.ref else len(self.frames)*len(self.ref.regions)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() or not self.ref else len(self.ref.poses)-1

    def headerData(self, section, side, role):
        if not self.ref or role not in (QtCore.Qt.DisplayRole, QtCore.Qt.ToolTipRole):
            return None
        if side == QtCore.Qt.Horizontal:
            return self.ref.poses[section+1]
        k, r = divmod(section, len(self.ref.regions))
        pair = left_to_right("{} → {:04d}".format(self.frames[k], k+1))
        return pair + "  ·  " + self.ref.regions[r]

    def flags(self, index):
        return super().flags(index) | QtCore.Qt.ItemIsEditable

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        if role in (QtCore.Qt.DisplayRole, QtCore.Qt.EditRole):
            k, r = divmod(index.row(), len(self.ref.regions))
            return self.tables[k][r][index.column()]
        if role == QtCore.Qt.TextAlignmentRole:
            return int(QtCore.Qt.AlignCenter)
        return None

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        if not index.isValid() or role != QtCore.Qt.EditRole:
            return False
        k, r = divmod(index.row(), len(self.ref.regions))
        self.tables[k][r][index.column()] = str(value).strip()
        self.dataChanged.emit(index, index, [])
        return True

    def append(self, frame):
        if self.frames and frame <= self.frames[-1]:
            raise ValueError(tr("请添加比当前末帧更大的帧号。"))
        if len(self.frames) >= 4096:
            raise ValueError(tr("一份序列最多 4096 帧。"))
        n = len(self.ref.regions)
        self.beginInsertRows(QtCore.QModelIndex(), self.rowCount(), self.rowCount()+n-1)
        self.frames.append(frame)
        new = [row[:] for row in self.tables[-1]] if self.tables else [
            ["0"] * self.columnCount() for _ in range(n)]
        self.tables.append(new)
        self.endInsertRows()
        return self.index(self.rowCount()-n, 0)

    def remove_frame(self, row):
        n = len(self.ref.regions)
        k = row // n
        self.beginRemoveRows(QtCore.QModelIndex(), k*n, (k+1)*n-1)
        self.frames.pop(k)
        self.tables.pop(k)
        self.endRemoveRows()

    def set_endpoint(self, row, column):
        n = len(self.ref.regions)
        k = row // n
        self.tables[k] = [[str(int(j == column)) for j in range(self.columnCount())]
                          for _ in range(n)]
        self.dataChanged.emit(self.index(k*n, 0), self.index((k+1)*n-1, self.columnCount()-1), [])

    def mix(self):
        samples = []
        for f, table in zip(self.frames, self.tables):
            values = []
            for region, items in zip(self.ref.regions, table):
                try:
                    values.append([float(v) for v in items])
                    if not sum(abs(x) for x in values[-1]) <= 16:
                        raise ValueError
                except (ValueError, OverflowError):
                    raise ValueError(tr("请检查第 {} 帧的 {}。填入有限数字，各项绝对值之和不超过 16。")
                                     .format(f, region))
            samples.append((f, values))
        return atlas.Mix(self.ref, samples)


class Mixer(QtWidgets.QWidget):
    def __init__(self, owner):
        super().__init__()
        self.host = owner
        self.ref = self.output = self.peaks = None
        self.model = None
        self.packages = combo()
        self.packages.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.verify = button("核验图层", self.validate)
        self.source = description()
        self.source.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.frame = QtWidgets.QSpinBox()
        self.frame.setRange(-(2**31), 2**31-1)
        self.frame.setValue(1)
        self.frame.setPrefix(tr("帧号")+"  ")
        self.add = button("追加帧", self.append)
        self.add.setToolTip("首帧全部为零。后续帧复制前一帧系数。")
        self.remove = button("删除选中帧", self.drop)
        self.zero = button("整帧归零", lambda: self.endpoint(-1))
        self.one = button("只用选中层", self.only_selected)
        self.grid = QtWidgets.QTableView()
        self.grid.setAlternatingRowColors(True)
        self.grid.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.grid.horizontalHeader().setMinimumSectionSize(92)
        self.grid.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.grid.setMinimumHeight(90)
        self.grid.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Ignored)
        self.grid.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.export = button("输出混合贴图", self.render)
        self.reread = button("核对输出", self.recheck)
        self.details = button("输出明细", self.show_report)
        self.risk = description()
        self.risk.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        layout = QtWidgets.QVBoxLayout(self)
        source = row(self.packages, self.verify)
        source.setStretch(0, 1)
        layout.addLayout(source)
        layout.addWidget(self.source)
        layout.addLayout(row(self.frame, self.add, self.remove, self.zero, self.one))
        layout.addWidget(self.grid, 1)
        help_text = description("行头为场景帧 → 文件序号和区域。双击编辑，系数全零为中立。追加帧沿用末帧系数。"
                                "\n文件从 0001 连续编号，跳帧时按回执对应。输出仅用于着色。")
        help_text.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        help_text.setMinimumWidth(380)
        layout.addWidget(help_text)
        layout.addWidget(self.risk)
        layout.addLayout(row(self.export, self.reread, self.details))
        self.packages.currentIndexChanged.connect(self.select)
        self.load(())

    def translate_controls(self):
        self.frame.setPrefix(tr("帧号")+"  ")
        self.packages.setItemText(0, tr("选择工程中的图层包"))
        if self.model.rowCount():
            self.model.headerDataChanged.emit(QtCore.Qt.Vertical, 0, self.model.rowCount()-1)
        self._risk_text()
        self.controls()

    def load(self, entries, prefer=None):
        selected = prefer or self.ref
        self.packages.blockSignals(True)
        self.packages.clear()
        self.packages.addItem(tr("选择工程中的图层包"), None)
        for ref in entries:
            label = "{}  ·  {} × {}  ·  {}".format(
                ref.id[:10], ref.width, ref.height, " / ".join(ref.poses))
            self.packages.addItem(label, ref)
            self.packages.setItemData(self.packages.count()-1, label, QtCore.Qt.ToolTipRole)
            if ref == selected:
                self.packages.setCurrentIndex(self.packages.count()-1)
        self.packages.blockSignals(False)
        self.select()

    def select(self, *_):
        ref = self.packages.currentData()
        if self.ref != ref or self.model is None:
            self.ref = ref
            old = self.model
            self.model = Coefficients(self, ref)
            self.grid.setModel(self.model)
            if old is not None:
                old.deleteLater()
            self.grid.selectionModel().currentChanged.connect(self.controls)
            self.model.dataChanged.connect(self.edited)
            self.frame.setValue(1)
            self.edited()
        self.controls()

    def forget_result(self):
        self.output = self.peaks = None
        self.risk.setText("")
        self.controls()

    def validate(self):
        self.edited()
        self.host.submit(lambda: self.host.controller.verify_atlas(self.ref))

    def edited(self, *_):
        self.output = self.peaks = None
        self.risk.setText("")
        self.host.notice("")
        self.controls()

    def append(self):
        try:
            f = self.frame.value()
            idx = self.model.append(f)
            self.grid.setCurrentIndex(idx)
            self.grid.scrollTo(idx)
            self.frame.setValue(min(self.frame.maximum(), f+1))
            self.edited()
        except ValueError as exc:
            self.host.notice(str(exc))

    def drop(self):
        idx = self.grid.currentIndex()
        if idx.isValid():
            self.model.remove_frame(idx.row())
            self.edited()

    def endpoint(self, column):
        index = self.grid.currentIndex()
        if index.isValid():
            self.model.set_endpoint(index.row(), column)

    def only_selected(self):
        self.endpoint(self.grid.currentIndex().column())

    def render(self):
        self.edited()
        self.host.submit(lambda: self.host.controller.mix_atlas(self.model.mix()))

    def recheck(self):
        self.host.submit(lambda: self.host.controller.verify_mix(self.output))

    def show_report(self):
        if self.output:
            self.host.show_details(tr("混合贴图与风险"), self.output.check())

    def result(self):
        job = self.host.job
        if job.mixed and job.mixed.atlas == self.ref:
            if job.operation == "mix-atlas" and job.request != self.model.mix():
                return
            if job.operation == "verify-mix" and job.mixed != self.output:
                return
            self.output = job.mixed
            frames = job.report["outputs"]
            self.peaks = (len(frames), max(f["nonPositiveZ"] for f in frames),
                          max(f["beyondHalfTurn"] for f in frames))
            self._risk_text()
        self.controls()

    def _risk_text(self):
        if self.peaks:
            self.risk.setText(tr("{} 帧  ·  每帧最大非正 Z {:,}  ·  最大超半圈 {:,}").format(*self.peaks))

    def controls(self, *_):
        ready = self.host.job.can_mix(self.ref)
        allowed = ready and not self.host.controller.active
        self.verify.setEnabled(bool(self.ref) and not self.host.controller.active)
        for widget in (self.frame, self.add, self.grid):
            widget.setEnabled(allowed)
        for widget in (self.remove, self.zero, self.one):
            widget.setEnabled(allowed and self.grid.currentIndex().isValid())
        self.export.setEnabled(allowed and bool(self.model.frames))
        self.reread.setEnabled(bool(self.output))
        self.details.setEnabled(bool(self.output))
        if self.ref:
            ref = self.ref
            self.source.setText(tr("{} · 中立 {} · UV {} · {} 个区域").format(
                tr("已核验") if ready else tr("待核验"), ref.poses[0], ref.uv, len(ref.regions)))
            self.source.setToolTip(tr("{}\n{}\n区域  {}").format(ref.path, ref.stamp, " / ".join(ref.regions)))
        else:
            self.source.setText(tr("先选择图层包并核验。名称顺序和分区取自发布记录。"))
            self.source.setToolTip("")
