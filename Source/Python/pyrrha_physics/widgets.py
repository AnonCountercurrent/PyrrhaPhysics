"""Small controls shared by the Physics Manager pages."""
from PySide2 import QtCore, QtWidgets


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


def combo():
    widget = QtWidgets.QComboBox()
    widget.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(8)
    return widget
