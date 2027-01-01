"""Small controls shared by the Physics Manager pages."""
from ._qt import QtCore, QtWidgets, available_geometry

from . import appearance, i18n


def button(text, slot):
    widget = QtWidgets.QPushButton(text)
    widget.clicked.connect(slot)
    return widget


def caption_lines(widget, text, width):
    """Balance long translated captions across two lines at word boundaries."""
    measure = widget.fontMetrics().horizontalAdvance
    if not width or measure(text) <= width:
        return text
    words = text.split()
    if len(words) < 2:
        return text
    cuts = ((" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words)))
    return "\n".join(min(cuts, key=lambda pair: max(map(measure, pair))))


def fit_caption(button, width, text=None):
    if text is None:
        text = button.text().replace("\n", " ")
    caption = caption_lines(button, text, width - 24 if width else None)
    if button.text() != caption:
        button.setText(caption)


def description(text=""):
    label = QtWidgets.QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(QtCore.Qt.PlainText)
    label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    return label


class LocalizedDialog(QtWidgets.QDialog):
    """Translate in place so a language change never replaces a pending review."""

    def bind_language(self):
        # Capture only fixed captions, before populating any scene or project data.
        self._captions = i18n.PanelText(self)
        self._captions.apply(self)
        i18n.watch_language(self)

    def apply_language(self):
        self._captions.apply(self)
        self.translate_controls()


class ModeTabs(QtWidgets.QTabBar):
    """Use the same selection and signals when long tab names need a dropdown."""
    def __init__(self, *titles):
        super().__init__()
        self.picker = combo()
        self.picker.hide()
        self.setExpanding(True)
        for title in titles:
            self.addTab(title)
            self.picker.addItem(title)
        self.picker.activated[int].connect(self.setCurrentIndex)
        self.currentChanged.connect(self.picker.setCurrentIndex)
        self.set_titles(*titles)

    def set_titles(self, *titles):
        for index, title in enumerate(titles):
            self.setTabText(index, title)
            self.picker.setItemText(index, title)
            self.picker.setItemData(index, title, QtCore.Qt.ToolTipRole)

    def arrange(self, width):
        measure = self.fontMetrics().horizontalAdvance
        compact = any(measure(self.tabText(i)) + 14 > width // self.count()
                      for i in range(self.count()))
        self.setVisible(not compact)
        self.picker.setVisible(compact)
        self.picker.setEnabled(self.isEnabledTo(self.parentWidget()))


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
        # Leave enough space for each translated option in a compact combo.
        needed = 0
        for i in range(self.count()):
            widget = self.itemAt(i).widget()
            minimum = widget.minimumSizeHint().width()
            if isinstance(widget, QtWidgets.QComboBox) and widget.count():
                metrics = widget.fontMetrics()
                text = max(metrics.horizontalAdvance(widget.itemText(j)) for j in range(widget.count()))
                arrow = widget.style().pixelMetric(QtWidgets.QStyle.PM_ScrollBarExtent)
                minimum = max(minimum, text + arrow + 2 * self.spacing())
            needed += minimum
        needed += self.spacing() * (self.count() - 1)
        direction = QtWidgets.QBoxLayout.Direction
        self.setDirection(direction.TopToBottom if needed > self.available else direction.LeftToRight)


def row(*widgets):
    layout = QtWidgets.QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def fit_report_table(table, header, viewport, plot_width=0):
    """Show full warnings and units, letting a narrow screen scroll."""
    # A stretched last column retains Qt's default section width. The table
    # may be hidden during review, so measure the visible viewport instead.
    widths = [max(header.sectionSizeHint(i), table.sizeHintForColumn(i)) for i in range(header.count())]
    widths[-1] = max(widths[-1], header.defaultSectionSize())
    dialog = table.window()
    table_width = sum(widths) + table.verticalScrollBar().sizeHint().width() + 2*table.frameWidth()
    extra = max(plot_width, table_width) - viewport.width()
    if extra > 0:
        screen = available_geometry(dialog)
        width = min(dialog.width()+extra, int(.94*screen.width()))
        if width > dialog.width():
            dialog.resize(width, dialog.height())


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
