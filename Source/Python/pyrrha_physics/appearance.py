"""Compact Maya controls. Install the stylesheet only on a Physics Manager instance."""
from PySide2 import QtCore, QtGui, QtWidgets


class _EmblemEngine(QtGui.QIconEngine):
    """Render the mark without the artwork's dark background at each requested size."""

    def __init__(self, renderer):
        super().__init__()
        self.renderer = renderer

    def clone(self):
        return _EmblemEngine(self.renderer)

    def paint(self, painter, rect, mode, state):
        bounds = self.renderer.boundsOnElement("layer1")
        target = QtCore.QRectF(rect)
        size = bounds.size().scaled(target.size(), QtCore.Qt.KeepAspectRatio)
        center = target.center()
        target.setSize(size)
        target.moveCenter(center)
        self.renderer.render(painter, "layer1", target)

    def pixmap(self, size, mode, state):
        # Qt 5's default icon engine does not clear the canvas to transparent.
        image = QtGui.QPixmap(size)
        image.fill(QtCore.Qt.transparent)
        painter = QtGui.QPainter(image)
        try:
            self.paint(painter, image.rect(), mode, state)
        finally:
            painter.end()
        return image


def manager_icon(png):
    """Use the matching vector artwork for Qt, keeping the shelf PNG as a fallback."""
    svg = png.with_suffix(".svg")
    if svg.is_file():
        from PySide2 import QtSvg
        renderer = QtSvg.QSvgRenderer(str(svg))
        if renderer.isValid() and renderer.elementExists("layer1"):
            return QtGui.QIcon(_EmblemEngine(renderer))
    return QtGui.QIcon(QtGui.QPixmap(str(png)))


def body_pixels(dpi):
    """9.3 pt on the current display, with a minimum for low-DPI screens."""
    return max(13, int(9.3 * dpi / 72 + .5))


def text_family(families, language="zh"):
    if language == "zh-TW":
        for name in ("Microsoft JhengHei", "微軟正黑體", "Noto Sans TC"):
            if name in families:
                return name
    if language not in ("zh", "ja", "en", "zh-TW") and "Segoe UI" in families:
        return "Segoe UI"
    # Qt 5 can list the same Windows font under either its local or English name.
    return next((name for name in ("Microsoft YaHei", "微软雅黑", "Microsoft YaHei UI", "Noto Sans SC")
                 if name in families), None)


def role(widget, name):
    """Assign visual roles before Qt polishes the widget."""
    widget.setProperty("pyrrhaRole", name)
    return widget


def section(text):
    label = role(QtWidgets.QLabel(text), "section")
    label.setTextFormat(QtCore.Qt.PlainText)
    label.setWordWrap(True)
    return label


def gap(widget):
    return max(3, round(widget.fontMetrics().height() * .24))


class ManagerStyle:
    def __init__(self, manager, automatic):
        # Derive spacing from Maya just once. The Chinese font has a taller line box.
        unit = manager.fontMetrics().height()
        self.families = QtGui.QFontDatabase().families()
        native = QtGui.QFontInfo(manager.font()).pixelSize()
        self.automatic = automatic
        self.pixels = native + 2
        self.applied = None
        self.rules = _RULES % dict(
            gap=gap(manager), pad=max(4, round(unit * .33)), edge=max(2, round(unit * .13)),
            button=max(19, round(unit * 1.44)), side=max(3, round(unit * .2)),
            indicator=max(13, round(native * 1.2)))
        manager.setAttribute(QtCore.Qt.WA_StyledBackground)
        role(manager, "manager")
        self.fit(manager, manager.width())

    def fit(self, manager, width, language="zh"):
        # Maya rounds the automatic scale to a preset. Use the window's logical
        # DPI directly in that mode. An explicit Maya scale already sizes native.
        self.dpi = manager.logicalDpiY()
        if self.automatic:
            self.pixels = body_pixels(self.dpi)
        # Reserve room for sixteen glyphs and the tab separators in a narrow dock.
        family = text_family(self.families, language)
        size = min(self.pixels, max(12, width // 17)) if family else 0
        if self.applied == (family, size, self.pixels):
            return False
        self.family = family
        self.applied = family, size, self.pixels
        rules = self.rules
        if family:
            detail = max(12, round(size * .9))
            rules += _TYPE % dict(family=family, size=size, detail=detail, dialog=self.pixels)
        manager.setStyleSheet(rules)
        return True


# Maya assigns its own font to individual controls. Set the actual text widgets
# explicitly, leaving monospaced source and report editors alone.
_TYPE = """
QLabel, QAbstractButton, QTabBar, QComboBox, QLineEdit, QAbstractSpinBox,
QProgressBar, QAbstractItemView, QGroupBox, QDialog {
    font-family: "%(family)s";
    font-size: %(size)dpx;
}
QLabel[pyrrhaRole="note"], QListWidget[pyrrhaRole="versions"] {
    font-size: %(detail)dpx;
}
QDialog, QDialog QLabel, QDialog QAbstractButton, QDialog QTabBar, QDialog QComboBox,
QDialog QLineEdit, QDialog QAbstractSpinBox, QDialog QProgressBar, QDialog QAbstractItemView {
    font-size: %(dialog)dpx;
}
"""


_RULES = """
QWidget[pyrrhaRole="manager"] { background: #353535; }
QWidget[pyrrhaRole="page"], QDialog { background-color: #434343; }
QLabel, QCheckBox, QRadioButton { color: #dedede; }
QCheckBox { spacing: %(pad)dpx; }
QCheckBox::indicator { width: %(indicator)dpx; height: %(indicator)dpx; }
QLabel:disabled, QCheckBox:disabled, QRadioButton:disabled { color: #989898; }
QLabel[pyrrhaRole="heading"] { font-weight: bold; color: #eeeeee; }
QLabel[pyrrhaRole="section"] {
    color: #ededed;
    font-weight: bold;
    background-color: #515151;
    padding: %(gap)dpx %(pad)dpx;
    border-left: %(edge)dpx solid #8ca8b1;
}
QLabel[pyrrhaRole="note"] { color: #c2c2c2; }
QLabel[pyrrhaRole="playback"] { color: #aed5e3; font-weight: bold; }
QFrame[pyrrhaRole="footer"] { background-color: #303030; }
QTabWidget::pane { border: none; background: #434343; }
QTabBar::tab {
    background: #393939;
    color: #cdcdcd;
    border: none;
    border-bottom: %(edge)dpx solid #303030;
    padding: %(pad)dpx 0px;
    border-right: 1px solid #272727;
}
QTabBar::tab:last { border-right: none; }
QTabBar::tab:hover { background: #505050; color: #ffffff; }
QTabBar::tab:selected {
    background: #535353;
    color: #ffffff;
    border-bottom-color: #93c4d6;
}
QTabBar::tab:disabled { color: #939393; }
QPushButton {
    color: #efefef;
    background: #5d5d5d;
    border: 1px solid #323232;
    border-radius: 2px;
    padding: 1px %(side)dpx;
    min-height: %(button)dpx;
}
QPushButton:hover { background: #707070; border-color: #818181; }
QPushButton[pyrrhaRole="primary"] {
    color: #f5fcff;
    background: #446978;
    border-color: #354f59;
}
QPushButton[pyrrhaRole="primary"]:hover { background: #507d8f; border-color: #83a6b4; }
QPushButton:checked { background: #354f5c; color: white; border-color: #82afc1; }
QPushButton:checked:hover { background: #416472; }
QPushButton:focus, QPushButton[pyrrhaRole="primary"]:focus { border-color: #abdaeb; }
QPushButton:pressed, QPushButton[pyrrhaRole="primary"]:pressed { background: #303d43; }
QPushButton:disabled, QPushButton[pyrrhaRole="primary"]:disabled {
    background: #484848;
    border-color: #3b3b3b;
    color: #a0a0a0;
}
QAbstractItemView {
    background: #2c2c2c;
    alternate-background-color: #333333;
    color: #e3e3e3;
    border: 1px solid #262626;
    selection-background-color: #416779;
    selection-color: white;
}
QHeaderView::section {
    background: #535353;
    color: #e6e6e6;
    border: none;
    border-right: 1px solid #383838;
    padding: %(gap)dpx;
}
QListWidget[pyrrhaRole="versions"] { padding-left: %(pad)dpx; }
QListWidget[pyrrhaRole="versions"]::item { padding: %(gap)dpx 0px; }
QListWidget[pyrrhaRole="versions"]::item:hover:!selected { background: #41494d; }
QLineEdit, QAbstractSpinBox, QComboBox {
    selection-background-color: #426d80;
    selection-color: white;
}
QProgressBar {
    text-align: center;
    border: 1px solid #262626;
    background: #262626;
    color: white;
}
QProgressBar::chunk { background: #3a6777; }
"""
