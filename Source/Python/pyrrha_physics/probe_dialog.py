"""A bounded, opt-in section of two cloth surfaces and one shared collider."""
from maya import cmds
from maya.api import OpenMaya as om
from PySide2 import QtCore, QtGui, QtWidgets

from . import layer_probe, layer_result, layer_scene, scene
from .appearance import role, section
from .diagnostics import short_number
from .i18n import tr
from .widgets import button, combo, fields, row, description


def spin(low, high, value, decimals=None):
    if decimals is None:
        edit = QtWidgets.QSpinBox()
    else:
        edit = QtWidgets.QDoubleSpinBox()
        edit.setDecimals(decimals)
    edit.setRange(low, high)
    edit.setValue(value)
    edit.setKeyboardTracking(False)
    return edit


def axis(choice):
    widget = combo(3)
    for i, name in enumerate("XYZ"):
        for sign in (1, -1):
            widget.addItem(("+" if sign > 0 else "−") + name, [sign*int(k == i) for k in range(3)])
    widget.setCurrentIndex(choice)
    return widget


def by_id(identity):
    names = cmds.ls(identity, long=True) or []
    return names[0] if len(names) == 1 else identity


def name(identity):
    value = by_id(identity)
    if value == identity:
        return identity[:12]
    src = cmds.listConnections(value+".inMesh", source=True, destination=False, shapes=False) or []
    return (src[0] if src else value).split("|")[-1]


def explain(exc):
    message = str(exc)
    for key, hint in (("boundary vertex", tr("请指定外片的一个边界点。")),
                      ("Goal weights", tr("Goal 权重必须覆盖至少一个完整三角形。")),
                      ("weighted Goal", tr("请选择外片上有权重的 Goal。")),
                      ("Probe cancelled", tr("已取消测量。"))):
        if key in message:
            return hint
    return message


class SectionPlot(QtWidgets.QWidget):
    """Horizontal distance is signed depth along the requested world normal."""
    def __init__(self):
        super().__init__()
        self.lines = []
        self.setMinimumHeight(7*self.fontMetrics().height())
        self.setAccessibleName(tr("从内向外的截面交点"))

    def show_hits(self, lines, span):
        self.lines, self.span = lines, span
        self.update()

    def paintEvent(self, event):
        if not self.lines:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#26282d"))
        h = self.fontMetrics().height()
        x0 = max(self.fontMetrics().horizontalAdvance(label) for label, _ in self.lines) + h
        x1 = self.width()-h
        center = (x0+x1)*.5
        depth = max([1.] + [abs(hit["depthMm"]) for _, line in self.lines for hit in line["hits"]])
        span = min(self.span, 1.15*depth)
        scale = (x1-x0)/(2*span)
        p.setPen(QtGui.QColor("#969ba4"))
        p.drawLine(int(center), h, int(center), self.height()-h)
        for i, (label, line) in enumerate(self.lines):
            y = int((i+.62)*(self.height()-h)/len(self.lines))
            p.setPen(QtGui.QColor("#464a51"))
            p.drawLine(x0, y, x1, y)
            color = QtGui.QColor(("#78d3b0", "#9cb8f5", "#f4b568", "#68c8e5")[i])
            p.setPen(color)
            p.setBrush(color)
            p.drawText(6, y+h//3, label)
            for hit in line["hits"]:
                x = center+scale*hit["depthMm"]
                p.drawEllipse(QtCore.QPointF(x, y), h*.25, h*.25)
        p.setPen(QtGui.QColor("#dadce2"))
        p.drawText(QtCore.QRect(x0, self.height()-h-3, x1-x0, h+2), QtCore.Qt.AlignCenter,
                   "−{:.3g} mm    ←    0    →    +{:.3g} mm".format(span, span))
        p.end()


class Setup(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.host = parent
        self.names = parent.checked()
        self.report = parent.report
        self.ids = [m["clothId"] for m in self.report["members"]]
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("入口截面与目标扫描"))
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(section(tr("记录两层布和一个代理")))
        self.inner, self.body, self.goal = combo(), combo(), combo()
        for identity in self.ids:
            self.inner.addItem(name(identity), identity)
        for r in self.report["colliderSelf"]:
            self.body.addItem(r["source"].split("|")[-2], r["colliderId"])
        self.normal, self.entry = axis(4), axis(2)
        self.point = [spin(-1.e9, 1.e9, 0., 4) for _ in range(3)]
        self.span = spin(.001, 1.e6, 50., 3)
        self.edge = spin(-1, 128000000, -1)
        self.edge.setSpecialValueText(tr("不测边界"))
        m = self.report["members"][0]
        self.sub = self.report["substeps"]
        self.start = m["start"]
        self.first = spin(m["start"], m["end"], m["start"])
        self.last = spin(m["start"], m["end"], min(m["end"], m["start"]+4095//self.sub))
        self.count = description()
        layout.addLayout(fields(self,
            (tr("内层衣件"), self.inner), (tr("共用代理"), self.body),
            (tr("起止帧"), row(self.first, self.last)),
            (tr("截面中心 XYZ · mm"), row(*self.point)),
            (tr("外法向 / 进入方向"), row(self.normal, self.entry)),
            (tr("截面半长 · mm"), self.span),
            (tr("外片边界点号"), self.edge),
            (tr("外片 Goal"), self.goal)))
        layout.addWidget(self.count)
        self.pick = button(tr("用所选顶点的世界坐标"), self.pick_point)
        self.scan = button(tr("扫描两个动画目标"), self.inspect)
        layout.addLayout(row(self.pick, self.scan))
        self.status = description()
        layout.addWidget(self.status)
        layout.addWidget(description(tr("在固定世界截面上测量。只检查三个顶点都有权重的 Goal 面。目标间距不足不代表布面穿插。")))
        self.use = role(button(tr("本次解算记录截面"), self.apply), "primary")
        layout.addLayout(row(button(tr("不记录"), self.skip),
                             button(tr("关闭"), self.close), self.use))
        self.inner.currentIndexChanged.connect(self.goals)
        self.goals()
        previous = parent.probe
        if previous:
            self.inner.setCurrentIndex(self.ids.index(previous["inner"]))
            self.body.setCurrentIndex(self.body.findData(previous["collider"]))
            for edit, v in zip(self.point, previous["originMm"]):
                edit.setValue(v)
            for edit, key in ((self.normal, "normal"), (self.entry, "entry")):
                edit.setCurrentIndex(next(i for i in range(6) if edit.itemData(i) == previous[key]))
            self.first.setValue(self.start + previous["first"]//self.sub)
            self.last.setValue(self.start + previous["last"]//self.sub)
            self.span.setValue(previous["halfSpanMm"])
            self.edge.setValue(previous["edgeVertex"])
        for widget in self.findChildren(QtWidgets.QComboBox):
            widget.currentIndexChanged.connect(self.refresh)
        for widget in self.findChildren(QtWidgets.QAbstractSpinBox):
            widget.valueChanged.connect(self.refresh)
        for widget in self.findChildren(QtWidgets.QPushButton):
            widget.setAutoDefault(False)
        self.refresh()
        self.resize(max(570, 36*self.fontMetrics().height()), self.sizeHint().height())

    def goals(self, *_):
        self.goal.clear()
        self.edge.setValue(-1)
        for node in scene.constraints(self.names[1-self.inner.currentIndex()]):
            if cmds.getAttr(node+".constraintType", asString=True) == "Goal":
                self.goal.addItem(node, layer_scene.uid(node))
        self.scan.setEnabled(bool(self.goal.count()))

    def refresh(self, *_):
        count = (self.last.value()-self.first.value())*self.sub+1
        self.count.setText(tr("{} 子步/帧 · 共 {} 次测量 · 最多 4096 次").format(self.sub, max(0, count)))
        self.status.clear()

    def pick_point(self):
        try:
            chosen = cmds.filterExpand(selectionMask=31, expand=True, fullPath=True) or []
            if len(chosen) != 1:
                raise ValueError(tr("请只选择一个网格顶点。"))
            path, comp = om.MSelectionList().add(chosen[0]).getComponent(0)
            i, = om.MFnSingleIndexedComponent(comp).getElements()
            p = om.MFnMesh(path).getPoint(i, om.MSpace.kWorld)
            for edit, v in zip(self.point, (p.x, p.y, p.z)):
                edit.setValue(v*10)
        except layer_result.ERRORS as exc:
            self.status.setText(explain(exc))

    def settings(self):
        if self.host.checked() != self.names or self.host.report != self.report:
            raise ValueError(tr("输入已更改，请重新检查两件。"))
        data = dict(inner=self.inner.currentData(), collider=self.body.currentData(),
                    first=(self.first.value()-self.start)*self.sub, last=(self.last.value()-self.start)*self.sub,
                    normal=self.normal.currentData(), entry=self.entry.currentData(),
                    originMm=[e.value() for e in self.point], halfSpanMm=self.span.value(),
                    edgeVertex=self.edge.value())
        checked = layer_probe.for_capture(self.report, data)
        if checked["edgeVertex"] >= 0:
            source = self.report["members"][1-self.inner.currentIndex()]["source"]
            it = om.MItMeshVertex(om.MSelectionList().add(source).getDagPath(0))
            it.setIndex(checked["edgeVertex"])
            if not it.onBoundary():
                raise ValueError(tr("请指定外片的一个边界点。"))
        return checked

    def inspect(self):
        try:
            data = layer_probe.targets(self.names, self.report, self.settings(), by_id(self.goal.currentData()))
            windows = layer_probe.conflicts(data)
            active = [r for r in data["rows"] if r["strength"] > 0]
            if not active:
                raise ValueError(tr("此段 Goal 力度始终为零。"))
            worst = min(active, key=lambda r: r["gapMm"])
            value = tr("{} 个目标面 · F{} 最小间距 {:.4f} mm · 预算 {:.4f} mm").format(
                data["faces"], short_number(self.start + worst["step"]/self.sub), worst["gapMm"], data["requiredMm"])
            if windows:
                value += "\n" + tr("目标挤压时段") + "   " + ", ".join(
                    "F{}–{}".format(short_number(a), short_number(b)) for a, b in windows[:6])
                if len(windows) > 6:
                    value += " …"
            else:
                value += "\n" + tr("活动目标间距均达到预算。")
            self.status.setText(value)
        except layer_result.ERRORS as exc:
            self.status.setText(explain(exc))

    def apply(self):
        try:
            self.host.configure_probe(self.settings())
            self.accept()
        except layer_result.ERRORS as exc:
            self.status.setText(explain(exc))

    def skip(self):
        self.host.configure_probe(None)
        self.reject()


def order_label(order):
    return {"between": tr("位于两层之间"),
            "inside": tr("在内层的内侧"),
            "outside": tr("在外层的外侧"),
            "crossing": tr("截面重叠"),
            "missing": tr("交点不足"),
            "reversed": tr("内外层顺序相反"),
            "fold": tr("截面有折返"),
            "ambiguous": tr("无法判定")}[order]


def axial_summary(row_data, inner_index, label, key):
    values = layer_probe.opening(row_data, inner_index, key)
    if values is None:
        return tr("{} · 此截面无法量取两侧余量").format(label)
    return tr("{} · 开口 {:.3f} / 跨度 {:.3f} / 需 {:.3f} / 剩 {:+.3f} mm").format(
        label, values["widthMm"], values["spanMm"], values["requiredMm"], values["spareMm"]) + "\n    " + (
        tr("沿外法向的余量 · 内侧 {:+.3f} mm · 外侧 {:+.3f} mm").format(
            values["innerMm"], values["outerMm"]))


class ProbeReview(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.host = parent
        self.record = parent.fresh()
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("夹层截面"))
        self.rows = []
        self.start = self.record.mapping["startFrame"]
        self.sub = self.record.doc["physics"]["substeps"]
        self.ids = [m["clothId"] for m in self.record.mapping["members"]]
        layout = QtWidgets.QVBoxLayout(self)
        self.inner, self.body = combo(), combo()
        for ident in self.ids:
            self.inner.addItem(name(ident), ident)
        for body in self.record.doc["physics"].get("colliders", []):
            self.body.addItem(name(body["id"]), body["id"])
        self.point = [spin(-1.e9, 1.e9, 0., 4) for _ in range(3)]
        self.normal, self.entry = axis(4), axis(2)
        self.span = spin(.001, 1.e6, 50., 3)
        end = self.record.mapping["endFrame"]
        self.first = spin(self.start, end, self.start)
        self.last = spin(self.start, end, min(end, self.start+4095//self.sub))
        self.edit = QtWidgets.QGroupBox(tr("整数帧截面设置"))
        self.edit.setLayout(fields(self.edit,
            (tr("内层衣件"), self.inner), (tr("共用代理"), self.body),
            (tr("起止帧"), row(self.first, self.last)),
            (tr("截面中心 XYZ · mm"), row(*self.point)),
            (tr("外法向 / 进入方向"), row(self.normal, self.entry)),
            (tr("截面半长 · mm"), self.span)))
        self.settings_button = button(tr("编辑截面"), self.toggle)
        self.refresh = button(tr("复算整数帧"), self.whole)
        self.original = button(tr("读取实算子步"), self.load)
        layout.addLayout(row(self.settings_button, self.refresh, self.original))
        layout.addWidget(self.edit)
        self.info = description()
        self.status = role(description(), "heading")
        layout.addWidget(self.info)
        layout.addWidget(self.status)
        self.chart = SectionPlot()
        layout.addWidget(self.chart)
        self.scrub = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.scrub.valueChanged.connect(self.show_row)
        layout.addWidget(self.scrub)
        self.axial = role(description(), "note")
        self.axial.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.axial)
        self.reading = description()
        self.reading.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.reading)
        self.minimum = button(tr("最小代理余量"), self.worst)
        self.tightest = button(tr("截面最小单侧余量"), self.find_side)
        self.tightest.setToolTip(tr("在实际代理和两层都有明确交点且位置重叠的截面中，找出单侧余量最小的时刻。"))
        self.select_layer = combo()
        for ident in self.ids:
            self.select_layer.addItem(name(ident), ident)
        self.select_layer.currentIndexChanged.connect(self.show_row)
        layout.addLayout(row(self.select_layer, self.minimum, self.tightest, button(tr("关闭"), self.close)))
        layout.addWidget(description(tr("截面沿外法向估算。总量够也可能偏向一侧。整件最近距离另列，均不能单独证明夹紧或无穿插。边界按进入方向投影。")))
        for widget in self.findChildren(QtWidgets.QPushButton):
            widget.setAutoDefault(False)
        self.resize(max(680, 41*self.fontMetrics().height()), 620)
        self.edit.hide()
        self.reset()
        self.original.setEnabled("probe" in self.record.mapping)
        if self.original.isEnabled():
            self.load()
        else:
            self.edit.show()
            self.status.setText(tr("此版本未记录成功子步的截面。可复核整数帧。"))
        self.select_layer.setEnabled(bool(self.rows))

    def reset(self):
        self.rows = []
        self.status.clear()
        self.info.clear()
        self.reading.clear()
        self.axial.clear()
        self.tightest.setEnabled(False)
        self.tightest_index = None
        self.scrub.setEnabled(False)
        self.select_layer.setEnabled(False)
        self.minimum.setEnabled(False)
        self.chart.hide()

    def toggle(self):
        self.edit.setVisible(self.edit.isHidden())
        if not self.edit.isHidden():
            self.reset()

    def load(self):
        self.reset()
        try:
            record = self.host.fresh()
            s = record.mapping["probe"]["settings"]
            self.inner.setCurrentIndex(self.ids.index(s["inner"]))
            self.body.setCurrentIndex(self.body.findData(s["collider"]))
            self.first.setValue(self.start + (s["first"]+self.sub-1)//self.sub)
            self.last.setValue(self.start + s["last"]//self.sub)
            for edit, v in zip(self.point, s["originMm"]):
                edit.setValue(v)
            self.span.setValue(s["halfSpanMm"])
            for key, box in (("normal", self.normal), ("entry", self.entry)):
                found = next((i for i in range(box.count()) if box.itemData(i) == s[key]), -1)
                if found < 0:
                    box.addItem(str(s[key]), s[key])
                    found = box.count()-1
                box.setCurrentIndex(found)
            self.display(layer_probe.recorded(record), s, True)
        except layer_result.ERRORS as exc:
            self.status.setText(explain(exc))

    def whole(self):
        self.reset()
        try:
            record = self.host.fresh()
            settings = dict(inner=self.inner.currentData(), collider=self.body.currentData(),
                            normal=self.normal.currentData(), entry=self.entry.currentData(),
                            first=(self.first.value()-self.start)*self.sub, last=(self.last.value()-self.start)*self.sub,
                            originMm=[w.value() for w in self.point], halfSpanMm=self.span.value(), edgeVertex=-1)
            saved = record.mapping.get("probe", {}).get("settings", {})
            if saved.get("inner") == settings["inner"]:
                settings["edgeVertex"] = saved["edgeVertex"]
            self.display(layer_probe.frames(record, settings), settings, False)
        except layer_result.ERRORS as exc:
            self.status.setText(explain(exc))
            self.edit.show()

    def display(self, rows, settings, dense):
        self.rows = rows
        self.settings = settings
        self.inner_index = self.ids.index(settings["inner"])
        self.edit.hide()
        mode = tr("实算子步") if dense else tr("复算整数帧")
        self.info.setText(tr("{} · {} → {} → {} · {} 个样本").format(
            mode, name(settings["inner"]), name(settings["collider"]), name(self.ids[1-self.inner_index]), len(rows)))
        self.select_layer.setEnabled(True)
        self.minimum.setEnabled(True)
        self.tightest_index = layer_probe.tightest(rows, self.inner_index)
        self.tightest.setEnabled(self.tightest_index is not None)
        self.scrub.setRange(0, len(rows)-1)
        self.scrub.setEnabled(True)
        self.chart.show()
        self.scrub.setValue(next((i for i, r in enumerate(rows) if r["proxy"]["order"] == "between"), 0))
        self.show_row()

    def show_row(self, *_):
        if not self.rows:
            return
        row_data = self.rows[self.scrub.value()]
        i = self.inner_index
        labels = [tr("内层"), tr("动画目标"), tr("实际代理"), tr("外层")]
        surfaces = (row_data["cloth"][i], row_data["target"], row_data["proxy"], row_data["cloth"][1-i])
        self.chart.show_hits(list(zip(labels, surfaces)), self.settings["halfSpanMm"])
        self.status.setText(tr("F{} · 代理 {} · 目标 {} · 跟踪误差 {:.4f} mm").format(
            short_number(self.start + row_data["step"]/self.sub), order_label(row_data["proxy"]["order"]),
            order_label(row_data["target"]["order"]), row_data["trackingMm"]))
        self.axial.setText("\n".join(axial_summary(row_data, i, label, key)
                                     for label, key in zip(labels[1:3], ("target", "proxy"))))
        selected = self.select_layer.currentIndex()
        lines = []
        for label, key in zip(labels[1:3], ("target", "proxy")):
            rec = row_data[key]
            m = rec["gaps"][selected]
            lines.append(tr("{} · 布面 {} / 代理面 {} · {:.4f} mm · 预算 {:.4f} mm · 余量 {:+.4f} mm").format(
                label, m["clothFace"], m["bodyFace"], m["gapMm"], m["requiredMm"], m["marginMm"]))
        if "edgeMm" in row_data:
            lines.append(tr("前缘超过边界点 {} 的投影 {:+.4f} mm").format(
                self.settings["edgeVertex"], row_data["proxy"]["pastEdgeMm"]))
        self.reading.setText("\n".join(lines))

    def find_side(self):
        if self.tightest_index is not None:
            self.scrub.setValue(self.tightest_index)

    def worst(self):
        layer = self.select_layer.currentIndex()
        if self.rows:
            self.scrub.setValue(min(range(len(self.rows)),
                                    key=lambda j: self.rows[j]["proxy"]["gaps"][layer]["marginMm"]))
