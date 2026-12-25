"""Small controls shared by the Physics Manager pages."""
from PySide2 import QtCore, QtWidgets

from . import appearance


def button(text, slot):
    widget = QtWidgets.QPushButton(text)
    widget.clicked.connect(slot)
    return widget


def description(text=""):
    label = QtWidgets.QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(QtCore.Qt.PlainText)
    label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    return label


def row(*widgets):
    layout = QtWidgets.QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def fields(parent, *rows):
    layout = QtWidgets.QFormLayout()
    layout.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
    layout.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
    layout.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
    layout.setVerticalSpacing(appearance.gap(parent))
    layout.setHorizontalSpacing(2 * appearance.gap(parent))
    for label, editor in rows:
        layout.addRow(label, editor)
    return layout


def align_labels(*forms):
    """Line up fields across groups that can be hidden independently."""
    labels = [form.itemAt(i, QtWidgets.QFormLayout.LabelRole).widget()
              for form in forms for i in range(form.rowCount())]
    for label in labels:
        label.ensurePolished()
        # A previous alignment can otherwise keep the larger display's minimum.
        label.setMinimumWidth(0)
    width = max(label.sizeHint().width() for label in labels)
    for label in labels:
        label.setMinimumWidth(width)


def combo(minimum=8):
    widget = QtWidgets.QComboBox()
    widget.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(minimum)
    return widget
