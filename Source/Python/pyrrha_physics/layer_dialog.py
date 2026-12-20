"""Explicit two-garment preflight. Solving stays with the manager's session controller."""
from PySide2 import QtCore, QtGui, QtWidgets
from maya import cmds

from . import layer_capture, layer_result, layer_scene, layer_start, scene
from .locate import handle, node_name
from .widgets import button, combo, description, row


def heading(text):
    label = description(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def line():
    divider = QtWidgets.QFrame()
    divider.setFrameShape(QtWidgets.QFrame.HLine)
    divider.setFrameShadow(QtWidgets.QFrame.Sunken)
    return divider


def sentence(label, text, positive=None):
    label.setText(text)
    color = "" if positive is None else ("#9fddbf" if positive else "#ffd292")
    label.setStyleSheet(("color: " + color + ";") if color else "")


class JointDialog(QtWidgets.QDialog):
    def __init__(self, parent, controller, first):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle("联合解算 · 两件布料")
        self.controller = controller
        self.project = scene.project()
        self.observed = layer_scene.Observation()
        self.destroyed.connect(self.observed.close)
        self.report = None
        self.first = handle(first)
        self.options = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        layout.addWidget(heading("选择一起解算的两件布料"))
        self.primary = description()
        layout.addWidget(self.primary)
        self.peer = combo()
        for name in scene.garments():
            if name != first:
                identity = layer_scene.uid(name)
                self.options[identity] = handle(name)
                self.peer.addItem(layer_scene.label(name), identity)
        layout.addLayout(row(QtWidgets.QLabel("另一件"), self.peer))
        self.peer.currentIndexChanged.connect(self.reset)
        layout.addWidget(line())
        self.check = button("检查两件", self.inspect)
        self.select = button("定位起始两面", self.locate)
        layout.addLayout(row(self.check, self.select))
        self.info = description()
        self.status = description()
        layout.addWidget(self.info)
        self.rows = []
        self.contacts = QtWidgets.QTreeWidget()
        self.contacts.setRootIsDecorated(False)
        self.contacts.setUniformRowHeights(True)
        self.contacts.setAlternatingRowColors(True)
        self.contacts.setHeaderLabels(["起始检查", "间距 mm", "需大于 mm", "余量 mm"])
        self.contacts.setAccessibleName("按余量排列的起始接触检查")
        head = self.contacts.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for i in (1, 2, 3):
            head.setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeToContents)
        self.contacts.currentItemChanged.connect(self.describe)
        layout.addWidget(self.contacts, 1)
        self.detail = description()
        layout.addWidget(self.detail)
        layout.addWidget(self.status)
        layout.addWidget(line())
        layout.addWidget(description("衣件互相碰撞，共用一组碰撞体。解算后到缓存页挂载两件，当前回放保持不变。"))
        self.start = button("联合解算", self.submit)
        self.cancel = button("关闭", self.close)
        layout.addLayout(row(self.cancel, self.start))
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.reset()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.sync)
        self.timer.start(300)
        self.sync()
        size = self.fontMetrics().height()
        screen = QtWidgets.QApplication.desktop().availableGeometry(self)
        self.resize(min(max(480, 30*size), int(.94*screen.width())), min(max(478, 28*size), int(.9*screen.height())))

    def fit_content(self):
        # Maya scales the style separately from Qt's device pixel ratio.
        # Respect the actual wrapped height when new detail lines appear.
        layout = self.layout()
        layout.activate()
        height = layout.totalHeightForWidth(self.width())
        if height > self.height():
            self.resize(self.width(), height)

    def names(self):
        a = node_name(self.first)
        b = node_name(self.options.get(self.peer.currentData()))
        if not a or not b or a == b or self.project != scene.project():
            raise ValueError("场景或衣件已变，请关闭后重新打开。")
        return a, b

    def reset(self, *_):
        self.observed.close()
        self.report = None
        self.info.clear()
        self.info.hide()
        self.contacts.clear()
        self.contacts.hide()
        self.rows = []
        self.detail.clear()
        self.detail.hide()
        self.select.setEnabled(False)
        self.start.setEnabled(False)
        sentence(self.status, "请检查两件衣服的材质、帧段和起始间距。")

    def expire(self, reason):
        self.reset()
        sentence(self.status, reason, False)
        self.fit_content()

    def sync(self):
        idle = not self.controller.active
        self.peer.setEnabled(idle)
        self.check.setEnabled(idle)
        if not idle:
            if self.report:
                self.expire("请等待当前任务结束后重新检查。")
            return
        try:
            a, b = self.names()
            self.primary.setText("本件    " + layer_scene.short(layer_scene.label(a)))
            self.primary.setToolTip(layer_scene.label(a))
            self.peer.setItemText(self.peer.currentIndex(), layer_scene.label(b))
            self.peer.setToolTip(layer_scene.label(b))
            if self.report and not self.observed.current():
                self.expire("输入已更改，请重新检查两件。")
        except layer_result.ERRORS as exc:
            self.expire(str(exc))
            self.check.setEnabled(False)

    def chosen(self):
        row = self.contacts.indexOfTopLevelItem(self.contacts.currentItem())
        if 0 <= row < len(self.rows):
            return self.rows[row]

    def describe(self, *_):
        item = self.chosen()
        self.select.setEnabled(bool(item and not self.controller.active))
        if item:
            text = layer_start.faces(self.report, item)
            if item["member"] is not None:
                text += " · 半径 {} mm".format(layer_start.distance(item["radiusMm"]))
            self.detail.setText(text)

    def fill_contacts(self):
        self.rows = layer_start.rows(self.report)
        for item in self.rows:
            name = layer_start.name(item)
            line = QtWidgets.QTreeWidgetItem([
                ("通过 · " if item["clear"] else "阻断 · ") + name,
                *("  " + layer_start.reading(item, k) + "  " for k in ("gapMm", "requiredMm", "marginMm"))])
            line.setSizeHint(0, QtCore.QSize(0, self.contacts.fontMetrics().height() + 8))
            line.setToolTip(0, name + "\n" + layer_start.faces(self.report, item) + "\n" + item.get("source", ""))
            for i in (1, 2, 3):
                line.setTextAlignment(i, int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter))
            if not item["clear"]:
                for i in (0, 3):
                    line.setForeground(i, QtGui.QColor("#ffbf81"))
            for i, key in enumerate(("gapMm", "requiredMm", "marginMm"), 1):
                line.setToolTip(i, "{:.17g} mm".format(item[key]))
            self.contacts.addTopLevelItem(line)
        self.contacts.show()
        self.detail.show()
        self.contacts.setCurrentItem(self.contacts.topLevelItem(0))
        count = min(7, len(self.rows))
        height = self.contacts.header().sizeHint().height() + self.contacts.sizeHintForRow(0)*count
        self.contacts.setMinimumHeight(height + 2*self.contacts.frameWidth() + 5)

    def inspect(self):
        self.reset()
        if self.controller.active:
            return
        try:
            a, b = self.names()
            data = layer_capture.inspect(a, b)
            self.observed.reset((a, b))
            self.report = data
            first, second = data["members"]
            method = "MAS" if data["preconditioner"] == "mas" else "对角"
            summary = [
                "{} – {} 帧   ·   {:g} fps   ·   {} 子步   ·   {}".format(
                    first["start"], first["end"], first["fps"], data["substeps"], method),
                "材质参数一致   ·   自接触已开启   ·   {} 个碰撞体".format(data["colliders"]),
            ]
            summary.append("     ".join("{}   {} · {:,} 点".format(
                letter, layer_scene.short(member["cloth"], 16), member["vertices"])
                for letter, member in zip("AB", (first, second))))
            self.info.setText("\n".join(summary))
            self.info.setToolTip("\n".join(m["source"] for m in data["members"]))
            self.info.show()
            self.fill_contacts()
            if data["clear"]:
                note = ("两件与所有启用碰撞体的起始距离均通过。" if data["contacts"] else
                        "两件的起始间距通过。没有启用的碰撞体。")
                sentence(self.status, note, True)
            else:
                sentence(self.status, layer_start.warning(data), False)
            self.start.setEnabled(data["clear"])
            self.fit_content()
        except layer_result.ERRORS as exc:
            self.expire("检查未通过 · " + str(exc))

    def checked(self):
        a, b = self.names()
        if (self.controller.active or not self.report or not self.observed.current()
                or layer_capture.inspect(a, b) != self.report):
            raise ValueError("输入已更改，请重新检查两件。")
        return a, b

    def locate(self):
        try:
            names = self.checked()
            data = self.report
            layer_scene.select_start(names, data, self.chosen())
            if any(cmds.getAttr(scene.cache_for(g) + ".enabled") for g in names):
                sentence(self.status, "已选起始输入的两面。视口仍在播放缓存，可在缓存页切回本件输入。")
        except layer_result.ERRORS as exc:
            self.expire(str(exc))

    def submit(self):
        try:
            names = self.checked()
            if not self.report["clear"]:
                return
            self.controller.start_layers(*names)
            self.accept()
        except layer_result.ERRORS as exc:
            self.expire("未提交 · " + str(exc))
