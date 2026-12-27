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


class ButtonRow(QtWidgets.QBoxLayout):
    """Keep actions side by side while their translated captions fit."""
    def __init__(self, *buttons):
        super().__init__(QtWidgets.QBoxLayout.LeftToRight)
        # Maya may report -1 for style-dependent spacing between mixed controls.
        self.setSpacing(appearance.gap(buttons[0]))
        self.available = None
        for button in buttons:
            self.addWidget(button)

    def fit(self, width=None):
        if width is not None:
            self.available = width
        if self.available is None:
            return
        # A hidden page has no useful geometry until it is first opened.
        # Ask each button for its minimum after a font or language change.
        needed = sum(self.itemAt(i).widget().minimumSizeHint().width() for i in range(self.count()))
        needed += self.spacing() * (self.count() - 1)
        self.setDirection(self.TopToBottom if needed > self.available else self.LeftToRight)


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
