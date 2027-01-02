"""Shared read-only inspection controls and a reversible viewport focus."""
from maya.api import OpenMaya as om

from ._qt import QtCore, QtGui, QtWidgets, available_geometry
from .appearance import role
from .i18n import current_text
from .widgets import LocalizedDialog, ButtonRow, button, description, fit_caption
from .review_process import ERRORS


def _signature(selection):
    return (tuple(om.MObjectHandle(selection.getDependNode(i)).hashCode()
                  for i in range(selection.length())), tuple(selection.getSelectionStrings()))


class TemporarySelection:
    """Own the selection only until the user picks something else."""
    original = None

    def show(self, selection):
        self.restore()
        previous = om.MGlobal.getActiveSelectionList()
        before = _signature(previous)
        expected = _signature(selection)
        om.MGlobal.setActiveSelectionList(selection)
        self.original = previous, before, expected

    def restore(self, *_):
        if self.original is None:
            return
        previous, before, expected = self.original
        self.original = None
        try:
            if (_signature(om.MGlobal.getActiveSelectionList()) == expected
                    and _signature(previous) == before):
                om.MGlobal.setActiveSelectionList(previous)
        except ERRORS:
            # Deleting an object or opening a scene invalidates saved paths.
            pass


class InspectionDialog(LocalizedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.focus = TemporarySelection()
        self.finished.connect(self.focus.restore)
        self.destroyed.connect(self.focus.restore)
        frame = QtWidgets.QVBoxLayout(self)
        # A horizontal action row otherwise becomes a hard minimum width,
        # preventing the resize event that would stack its translated buttons.
        frame.setSizeConstraint(QtWidgets.QLayout.SetNoConstraint)
        self.setMinimumSize(320, 330)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        page = QtWidgets.QWidget()
        self.body = QtWidgets.QVBoxLayout(page)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(page)
        frame.addWidget(self.scroll, 1)
        self.notice = role(description(), "note")
        self.notice.hide()
        self.message = ""
        frame.addWidget(self.notice)
        self.watch = QtCore.QTimer(self)
        self.watch.setInterval(750)
        self.finished.connect(self.watch.stop)

    def prepare(self, *actions):
        self.actions = ButtonRow(*actions, button("关闭", self.close))
        self.layout().addLayout(self.actions)
        for b in self.findChildren(QtWidgets.QPushButton):
            b.setAutoDefault(False)
        self.bind_language()
        screen = available_geometry(self)
        unit = self.fontMetrics().height()
        self.resize(min(int(screen.width()*.92), 51*unit), min(int(screen.height()*.88), 46*unit))

    def inform(self, message="", detail=""):
        self.message = message
        self.notice.setVisible(bool(message))
        self.notice.setText(current_text(message))
        self.notice.setToolTip(str(detail))

    def _arrange(self):
        margins = self.layout().contentsMargins()
        available = self.width()-margins.left()-margins.right()
        for i in range(self.actions.count()):
            fit_caption(self.actions.itemAt(i).widget(), available)
        self.actions.fit(available)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "actions"):
            self._arrange()

    def apply_language(self):
        super().apply_language()
        self.notice.setText(current_text(self.message))
        self._arrange()


class _Rows(QtCore.QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.records = []
        self.columns = []
        self.order = None

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.records)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, index, orientation, role):
        if role == QtCore.Qt.DisplayRole and orientation == QtCore.Qt.Horizontal:
            return self.columns[index][0]

    def data(self, index, role):
        if index.isValid() and role == QtCore.Qt.FontRole and index.row() == self.parent().currentIndex().row():
            font = self.parent().font()
            font.setBold(True)
            return font
        if index.isValid() and role in (QtCore.Qt.DisplayRole, QtCore.Qt.ToolTipRole):
            _, value, render = self.columns[index.column()]
            item = value(self.records[index.row()])
            return "—" if item is None else render(item)

    def sort(self, column, order):
        if 0 <= column < len(self.columns):
            self.order = column, order
            self.parent().update_rows(self.columns, self.records)


class ReportTable(QtWidgets.QTableView):
    """Lazy formatting and numeric sorting. Rebuilding never issues a query."""
    picked = QtCore.Signal(object)

    def __init__(self, height=7):
        super().__init__()
        self.rows = _Rows(self)
        self.setModel(self.rows)
        self.verticalHeader().hide()
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height()+7)
        self.setMinimumHeight(self.fontMetrics().height()*(height+2))
        self.horizontalHeader().setResizeContentsPrecision(60)
        self.horizontalHeader().setSortIndicator(-1, QtCore.Qt.AscendingOrder)
        self.setSortingEnabled(True)
        self.refreshing = False
        self.selectionModel().currentRowChanged.connect(self._picked)

    def _picked(self, index, _):
        if index.isValid() and not self.refreshing:
            self._fit_current(index.row())
            self.picked.emit(self.rows.records[index.row()])

    def _fit_current(self, row):
        # A numeric cell can be wider in the current (bold) row. Qt's
        # automatic content width only measures a sample of large tables.
        font = self.font()
        font.setBold(True)
        metrics = QtGui.QFontMetrics(font)
        pad = max(10, metrics.horizontalAdvance("  "))
        for col in range(len(self.rows.columns)):
            value = self.rows.index(row, col).data(QtCore.Qt.DisplayRole)
            width = metrics.horizontalAdvance(str(value)) + pad
            if self.columnWidth(col) < width:
                self.setColumnWidth(col, width)

    def update_rows(self, columns, records, selected=None):
        model = self.rows
        if selected is None and self.currentIndex().isValid():
            selected = model.records[self.currentIndex().row()]
        data = list(records)
        if model.order and model.order[0] < len(columns):
            index, order = model.order
            value = columns[index][1]
            missing = [r for r in data if value(r) is None]
            data = sorted((r for r in data if value(r) is not None), key=value,
                          reverse=order == QtCore.Qt.DescendingOrder) + missing
        self.refreshing = True
        try:
            model.beginResetModel()
            model.columns, model.records = columns, data
            model.endResetModel()
            self.resizeColumnsToContents()
            if selected is not None and selected in data:
                row = data.index(selected)
                self.setCurrentIndex(model.index(row, 0))
                self.selectRow(row)
                self._fit_current(row)
        finally:
            self.refreshing = False
