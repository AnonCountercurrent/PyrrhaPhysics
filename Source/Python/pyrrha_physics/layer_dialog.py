"""Explicit two-garment preflight. Solving stays with the manager's session controller."""
from ._qt import QtCore, QtGui, QtWidgets, available_geometry, shiboken
from maya import cmds

from . import collider_check, layer_capture, layer_result, layer_scene, layer_start, scene
from .appearance import role, section
from .locate import handle, node_name
from .widgets import button, combo, description, fields, fit_report_table, row
from .i18n import tr, watch_language, apply_direction


def heading(text):
    return role(description(text), "heading")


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
        self.setLayoutDirection(parent.layoutDirection())
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("联合解算 · 两件布料"))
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
        self.title = section(tr("选择一起解算的两件布料"))
        layout.addWidget(self.title)
        self.primary = description()
        layout.addWidget(self.primary)
        self.peer = combo()
        for name in scene.garments():
            if name != first:
                identity = layer_scene.uid(name)
                self.options[identity] = handle(name)
                self.peer.addItem(layer_scene.label(name), identity)
        peers = scene.stitch_peers(first)
        if len(peers) == 1:
            self.peer.setCurrentIndex(self.peer.findData(layer_scene.uid(next(iter(peers)))))
        self.selector = fields(self, (tr("另一件"), self.peer))
        layout.addLayout(self.selector)
        self.peer.currentIndexChanged.connect(self.reset)
        layout.addWidget(line())
        self.check = button(tr("检查两件"), self.inspect)
        self.select = button(tr("定位起始两面"), self.locate)
        layout.addLayout(row(self.check, self.select))
        self.probe = self.probe_dialog = None
        self.probe_button = button(tr("入口截面与目标扫描…"), self.open_probe)
        layout.addWidget(self.probe_button)
        self.order_button = button(tr("局部层序…"), self.open_order)
        self.order_dialog = None
        layout.addWidget(self.order_button)
        self.finished.connect(self.close_order)
        self.info = description()
        self.status = description()
        layout.addWidget(self.info)
        self.rows = []
        self.contacts = QtWidgets.QTreeWidget()
        self.contacts.setRootIsDecorated(False)
        self.contacts.setUniformRowHeights(True)
        self.contacts.setAlternatingRowColors(True)
        self.contacts.setHeaderLabels([tr("起始检查"), tr("间距 mm"), tr("需大于 mm"), tr("余量 mm"), tr("摩擦")])
        self.contacts.setAccessibleName(tr("按余量排列的起始接触检查"))
        head = self.contacts.header()
        head.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        head.setStretchLastSection(True)
        for column in (1, 2, 3, 4):
            self.contacts.headerItem().setTextAlignment(column, int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter))
        self.contacts.currentItemChanged.connect(self.describe)
        layout.addWidget(self.contacts, 1)
        self.detail = description()
        layout.addWidget(self.detail)
        layout.addWidget(self.status)
        layout.addWidget(line())
        self.explanation = description(tr("衣件互相碰撞，共用一组碰撞体。解算后到缓存页挂载两件，当前回放保持不变。"))
        layout.addWidget(self.explanation)
        self.record_substeps = QtWidgets.QCheckBox(tr("记录子步位置"))
        self.record_substeps.setToolTip(tr("将每个实际子步的布料位置另存到新版本。默认沿用上一姿态，可在缓存页开启插值。文件会增大，整帧输出不变。"))
        source = getattr(parent, "record_substeps", None)
        self.record_substeps.setChecked(bool(source and source.isChecked()))
        layout.addWidget(self.record_substeps)
        self.start = role(button(tr("联合解算"), self.submit), "primary")
        self.cancel = button(tr("关闭"), self.close)
        layout.addLayout(row(self.cancel, self.start))
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.reset()
        watch_language(self)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.sync)
        self.timer.start(300)
        self.sync()
        size = self.fontMetrics().height()
        screen = available_geometry(self)
        self.resize(min(max(575, 34*size), int(.94*screen.width())), min(max(478, 28*size), int(.9*screen.height())))

    def fit_content(self):
        # Maya scales the style separately from Qt's device pixel ratio.
        # Respect the actual wrapped height when new detail lines appear.
        layout = self.layout()
        layout.activate()
        if self.rows:
            fit_report_table(self.contacts, self.contacts.header(), self.contacts.viewport())
        height = layout.totalHeightForWidth(self.width())
        if height > self.height():
            self.resize(self.width(), height)

    def names(self):
        a = node_name(self.first)
        b = node_name(self.options.get(self.peer.currentData()))
        if not a or not b or a == b or self.project != scene.project():
            raise ValueError(tr("场景或衣件已变，请关闭后重新打开。"))
        return a, b

    def reset(self, *_):
        self.close_order()
        self.order_stamp = None
        self.order_button.hide()
        self.observed.close()
        self.configure_probe(None)
        self.probe_button.hide()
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
        sentence(self.status, tr("请检查两件衣服的材质、帧段和起始间距。"))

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
                self.expire(tr("请等待当前任务结束后重新检查。"))
            return
        try:
            a, b = self.names()
            self.primary.setText(tr("本件    ") + layer_scene.short(layer_scene.label(a)))
            self.primary.setToolTip(layer_scene.label(a))
            self.peer.setItemText(self.peer.currentIndex(), layer_scene.label(b))
            self.peer.setToolTip(layer_scene.label(b))
            if self.report and not self.observed.current():
                self.expire(tr("输入已更改，请重新检查两件。"))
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
                text += tr(" · 半径 {} mm").format(layer_start.distance(item["radiusMm"]))
            if item["member"] == "self":
                text = collider_check.detail(item)
            self.detail.setText(text)

    def fill_contacts(self):
        self.rows = layer_start.rows(self.report)
        metrics = self.contacts.fontMetrics()
        for item in self.rows:
            name = layer_start.name(item)
            warn = item.get("state") == "borderline"
            label = tr("临界 · ") if warn else tr("通过 · ") if item["clear"] else tr("阻断 · ")
            line = QtWidgets.QTreeWidgetItem([
                label + name,
                *("  " + layer_start.reading(item, k) + "  " for k in ("gapMm", "requiredMm", "marginMm")),
                "{:.6g}".format(item["friction"]) if "friction" in item else "—"])
            # The object name at the end distinguishes two tests on the same
            # garment. A zero width hint allows Qt to elide that entire name.
            for column in range(self.contacts.columnCount()):
                width = metrics.horizontalAdvance(line.text(column)) + 16
                line.setSizeHint(column, QtCore.QSize(width, metrics.height() + 8))
            line.setToolTip(0, name + "\n" + layer_start.faces(self.report, item) + "\n" + item.get("source", ""))
            for i in (1, 2, 3, 4):
                line.setTextAlignment(i, int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter))
            if warn or not item["clear"]:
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
            data, self.order_stamp = layer_capture.inspect(a, b, order_stamp=True)
            self.observed.reset((a, b))
            self.report = data
            self.render_report()
            self.order_button.show()
            self.start.setEnabled(data["clear"])
            self.probe_button.setVisible(bool(data["colliders"]))
            self.fit_content()
        except layer_result.ERRORS as exc:
            self.expire(tr("检查未通过 · ") + str(exc))

    def render_report(self):
        data = self.report
        first, second = data["members"]
        method = "MAS" if data["preconditioner"] == "mas" else tr("对角")
        method += " · " + tr("速度预测") + " " + (tr("开") if data.get("velocityPrediction") else tr("关"))
        if data["velocityTolerance"] == .00025:
            method += " · " + tr("严格收敛")
        summary = [
            tr("{} – {} 帧   ·   {:g} fps   ·   {} 子步   ·   {}").format(
                first["start"], first["end"], first["fps"], data["substeps"], method),
            tr("{}   ·   自接触已开启   ·   {} 个碰撞体").format(
                tr("相同材质") if first["material"] == second["material"] else tr("分别使用各自材质"),
                data["colliders"]),
        ]
        from . import subframes
        self.record_substeps.setToolTip(tr("将每个实际子步的布料位置另存到新版本。默认沿用上一姿态，可在缓存页开启插值。文件会增大，整帧输出不变。") + "\n" +
                                       subframes.estimate((first, second), data["substeps"]))
        for letter, member in zip("AB", (first, second)):
            material = member["material"]
            summary.append(tr("{}   {} · {:,} 点 · {:g} mm · {:g} g/m²").format(
                letter, layer_scene.short(member["cloth"], 16), member["vertices"],
                material["thickness"] * 1000, material["arealDensity"] * 1000))
        summary.append(tr("A、B 自碰厚度 {:g} / {:g} mm · 自碰与层间摩擦 {:g}").format(
            first["material"]["thickness"]*1000, second["material"]["thickness"]*1000,
            data["fabricFriction"]))
        if data["colliderSelf"]:
            summary.append(collider_check.summary(data["colliderSelf"]))
        self.info.setText("\n".join(summary))
        self.info.setToolTip("\n".join(
            tr("{}   拉伸 {:g} · 剪切 {:g} · 弯曲 {:g}").format(
                m["source"], m["material"]["stretch"], m["material"]["shear"], m["material"]["bending"])
            for m in data["members"]))
        self.info.show()
        self.fill_contacts()
        if data["clear"]:
            note = (tr("两件与所有启用碰撞体的起始距离均通过。") if data["contacts"] else
                    tr("两件的起始间距通过。没有启用的碰撞体。"))
            if collider_check.findings(data["colliderSelf"]):
                sentence(self.status, tr("代理自身间距接近临界值，仍需检查建场结果。"))
            else:
                sentence(self.status, note, True)
        else:
            note = collider_check.advice() if self.rows[0]["member"] == "self" else layer_start.warning(data)
            sentence(self.status, note, False)

    def apply_language(self):
        # Keep the original selected pair and the checked report. Redrawing
        # the labels must not run preflight or grant permission to submit.
        apply_direction(self)
        self.setWindowTitle(tr("联合解算 · 两件布料"))
        self.title.setText(tr("选择一起解算的两件布料"))
        self.selector.labelForField(self.peer).setText(tr("另一件"))
        self.check.setText(tr("检查两件"))
        self.select.setText(tr("定位起始两面"))
        self.configure_probe(self.probe)
        self.order_button.setText(tr("局部层序…"))
        self.contacts.setHeaderLabels([tr("起始检查"), tr("间距 mm"), tr("需大于 mm"), tr("余量 mm"), tr("摩擦")])
        self.contacts.setAccessibleName(tr("按余量排列的起始接触检查"))
        self.explanation.setText(tr("衣件互相碰撞，共用一组碰撞体。解算后到缓存页挂载两件，当前回放保持不变。"))
        self.record_substeps.setText(tr("记录子步位置"))
        self.start.setText(tr("联合解算"))
        self.cancel.setText(tr("关闭"))
        if self.report:
            index = self.contacts.indexOfTopLevelItem(self.contacts.currentItem())
            self.contacts.clear()
            self.render_report()
            if 0 <= index < len(self.rows):
                self.contacts.setCurrentItem(self.contacts.topLevelItem(index))
        self.fit_content()

    def close_order(self, *_):
        if self.order_dialog and shiboken.isValid(self.order_dialog):
            self.order_dialog.close()
        self.order_dialog = None

    def open_order(self):
        from .layer_order_dialog import OrderDialog, ERRORS
        try:
            self.close_order()
            self.order_dialog = OrderDialog(self, self.checked())
            self.order_dialog.show()
        except ERRORS as exc:
            sentence(self.status, str(exc), False)

    def open_probe(self):
        from .probe_dialog import Setup
        try:
            if self.probe_dialog and shiboken.isValid(self.probe_dialog):
                self.probe_dialog.close()
            self.probe_dialog = Setup(self)
            self.probe_dialog.show()
        except layer_result.ERRORS as exc:
            self.expire(str(exc))

    def configure_probe(self, value):
        self.probe = value
        if value is None:
            self.probe_button.setText(tr("入口截面与目标扫描…"))
        else:
            self.probe_button.setText(tr("将记录 {} 个截面 · 更改…").format(value["last"]-value["first"]+1))

    def checked(self):
        a, b = self.names()
        if (self.controller.active or not self.report or not self.observed.current()
                or layer_capture.inspect(a, b) != self.report):
            raise ValueError(tr("输入已更改，请重新检查两件。"))
        return a, b

    def locate(self):
        try:
            names = self.checked()
            data = self.report
            layer_scene.select_start(names, data, self.chosen())
            if any(cmds.getAttr(scene.cache_for(g) + ".enabled") for g in names):
                sentence(self.status, tr("已选起始输入的两面。视口仍在播放缓存，可在缓存页切回本件输入。"))
        except layer_result.ERRORS as exc:
            self.expire(str(exc))

    def submit(self):
        try:
            names = self.checked()
            if not self.report["clear"]:
                return
            self.controller.start_layers(*names, probe=self.probe,
                                         record_substeps=self.record_substeps.isChecked())
            self.accept()
        except layer_result.ERRORS as exc:
            self.expire(tr("未提交 · ") + str(exc))
