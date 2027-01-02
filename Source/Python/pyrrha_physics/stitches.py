"""Walk open mesh chains and author paired, undoable cloth stitches."""
from maya import cmds
from maya.api import OpenMaya as om
from ._qt import QtWidgets, shiboken

from . import scene
from .appearance import role, section
from .i18n import tr
from .locate import handle, node_name
from .widgets import ButtonRow, button, combo, description, fields


def chain(vertices, edges):
    """Start at the smaller endpoint, never at a Maya selection-list index."""
    links = {v: set() for v in vertices}
    for a, b in edges:
        if a in links and b in links:
            links[a].add(b)
            links[b].add(a)
    if len(links) == 1:
        return list(links)
    ends = [v for v, neighbors in links.items() if len(neighbors) == 1]
    if len(ends) == 2 and all(1 <= len(side) <= 2 for side in links.values()):
        order = [min(ends)]
        while True:
            neighbors = links[order[-1]]
            if len(order) > 1:
                neighbors.discard(order[-2])
            if not neighbors:
                break
            order.append(neighbors.pop())
        if len(order) == len(links):
            return order
    raise ValueError(tr("每侧只选一条连续的开放边链。请去掉分叉、闭环和孤立点。"))


def selection():
    message = tr("在一件布料上选一段边、连续顶点或一个定位点。")
    cloth = cmds.pyrClothForSelection()
    if not cloth:
        raise ValueError(message)
    info = scene.validation_info(cmds.pyrValidate(cloth=cloth))
    items = om.MGlobal.getActiveSelectionList()
    vertices, edges = set(), []
    kind = shape = None
    for i in range(items.length()):
        try:
            path, component = items.getComponent(i)
        except (TypeError, RuntimeError):
            raise ValueError(message)
        name = path.fullPathName()
        if (name not in (info["source"], info["result"]) or (shape and name != shape)
                or component.isNull() or (kind and component.apiType() != kind)):
            raise ValueError(message)
        kind, shape = component.apiType(), name
        if kind == om.MFn.kMeshEdgeComponent:
            mesh = om.MFnMesh(path)
            for edge in om.MFnSingleIndexedComponent(component).getElements():
                ends = mesh.getEdgeVertices(edge)
                vertices.update(ends)
                edges.append(ends)
        elif kind == om.MFn.kMeshVertComponent:
            it = om.MItMeshVertex(path, component)
            while not it.isDone():
                v = it.index()
                vertices.add(v)
                edges.extend((v, other) for other in it.getConnectedVertices())
                it.next()
        else:
            raise ValueError(message)
    if not vertices:
        raise ValueError(message)
    return handle(cloth), info["topologyHash"], chain(vertices, edges)


def pair_options(first, second, by_length=False):
    a, b = node_name(first[0]), node_name(second[0])
    if not a or not b or first[1] != (second[1] if a == b else
                                      scene.validation_info(cmds.pyrValidate(cloth=a))["topologyHash"]):
        raise ValueError(tr("A 侧或其拓扑已改变，请重新记录。"))
    left, right = first[2], second[2]
    if by_length and min(len(left), len(right)) < 2:
        raise ValueError(tr("弧长匹配需要两条边链。缝单点时请关闭此选项。"))
    if not by_length and len(left) != len(right):
        raise ValueError(tr("A 侧 {} 点，B 侧 {} 点。请选相同点数或勾选按弧长匹配。").format(len(left), len(right)))
    if a == b and not set(left).isdisjoint(right):
        raise ValueError(tr("两侧不能包含同一个顶点。"))
    return dict(clothA=a, clothB=b, verticesA=",".join(map(str, left)),
                verticesB=",".join(map(str, right)), autoReverse=True, byLength=by_length)


def pair(first, second, by_length=False):
    return cmds.pyrCreateStitch(**pair_options(first, second, by_length))


class Number(QtWidgets.QDoubleSpinBox):
    def textFromValue(self, value):
        return super().textFromValue(value).rstrip("0").rstrip(self.locale().decimalPoint())


class Stitches(QtWidgets.QWidget):
    def __init__(self, refresh_manager):
        super().__init__()
        self.refresh_manager = refresh_manager
        self.first = self.node = self.signature = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(section("新建缝线"))
        layout.addWidget(description("选一段边或一个点，记录 A 后再选 B。"))
        self.by_length = QtWidgets.QCheckBox("按弧长匹配 · 点数可不同")
        self.by_length.setToolTip("按创建时的边长比例缝到对侧线段。两侧都需要至少两个点。")
        layout.addWidget(self.by_length)
        self.remember = button("记录 A 侧", self.record)
        self.join = role(button("缝到 B 侧", self.create), "primary")
        self.dialog = None
        self.preview = button("预览配对…", lambda: self.inspect(False))
        self.preview.setEnabled(False)
        self.join.setEnabled(False)
        layout.addLayout(ButtonRow(self.remember, self.join))
        layout.addWidget(self.preview)
        self.by_length.toggled.connect(self.close_preview)
        self.pending = description()
        self.pending.hide()
        layout.addWidget(self.pending)
        self.notice = role(description(), "note")
        self.notice.hide()
        layout.addWidget(self.notice)
        layout.addWidget(section("当前缝线"))
        self.list = combo()
        self.list.activated[int].connect(self.choose)
        layout.addWidget(self.list)
        self.editor = QtWidgets.QWidget()
        layout.addWidget(self.editor)
        form = QtWidgets.QVBoxLayout(self.editor)
        form.setContentsMargins(0, 0, 0, 0)
        self.summary = description()
        form.addWidget(self.summary)
        form.addWidget(button("查看对应…", lambda: self.inspect(True)))
        form.addLayout(ButtonRow(button("选中 A 侧", lambda: self.select("A")),
                           button("选中 B 侧", lambda: self.select("B"))))
        self.enabled = QtWidgets.QCheckBox("启用缝线")
        self.reverse = QtWidgets.QCheckBox("反转 B 侧")
        self.enabled.clicked.connect(lambda checked: self.edit("enabled", checked))
        self.reverse.clicked.connect(lambda checked: self.edit("reverseB", checked))
        form.addLayout(ButtonRow(self.enabled, self.reverse))
        self.values = {}

        def number(attr, tip, minimum=0, decimal=False):
            widget = Number() if decimal else QtWidgets.QSpinBox()
            if decimal:
                widget.setDecimals(6 if minimum else 3)
                widget.setSingleStep(10 if minimum else 0.1)
            widget.setRange(minimum, 1000000)
            widget.setKeyboardTracking(False)
            widget.setToolTip(tip)
            widget.valueChanged.connect(lambda value: self.edit(attr, value))
            self.values[attr] = widget
            return widget

        form.addLayout(fields(self,
            ("每对刚度 N/m", number("stiffness", "拉力随超出松弛长度的距离增加。", 0.000001, True)),
            ("松弛长度 mm", number("gapMm", "只拉不推。开启自碰撞时，松弛长度至少为布料厚度。", decimal=True)),
            ("延迟帧数", number("delayFrames", "从解算起始帧开始计时。")),
            ("收紧帧数", number("closeFrames", "每对点从初始间距逐渐收紧，0 表示立即收紧。")),
            ("拉链帧数", number("zipFrames", "首尾开始收紧的时间差。0 同时收紧，负数反向。", -1000000)),
            ("保持帧数", number("holdFrames", "全部收紧后再保持这些帧，然后松开。0 表示一直保持。"))))
        self.timing = description()
        form.addWidget(self.timing)
        form.addLayout(ButtonRow(button("选中缝线", self.locate), button("删除缝线", self.remove)))
        form.addWidget(description("在「调试」中显示约束，检查蓝色连线。两件布料请用「联合解算两件」。"))
        layout.addStretch(1)

    def message(self, text=""):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def update_pending(self):
        name = node_name(self.first[0]) if self.first else None
        if not name:
            self.first = None
        self.pending.setVisible(bool(name))
        self.preview.setEnabled(bool(name))
        self.join.setEnabled(bool(name) and not self.trial_open())
        if name:
            self.pending.setText(tr("A 侧 · {} · {} 点").format(name, len(self.first[2])))

    def trial_open(self):
        return bool(self.dialog and shiboken.isValid(self.dialog) and self.dialog.trial_open())

    def close_preview(self, *_):
        if self.dialog and shiboken.isValid(self.dialog):
            self.dialog.close()
        self.dialog = None
        self.update_pending()

    def inspect(self, saved):
        from .seam_dialog import SeamDialog, ERRORS
        try:
            self.close_preview()
            flags = dict(stitch=self.node) if saved else pair_options(
                self.first, selection(), self.by_length.isChecked())
            self.dialog = SeamDialog(self.window(), flags)
            self.dialog.finished.connect(self._closed)
            self.dialog.changed.connect(self.update_pending)
            self.dialog.show()
            self.message()
        except ERRORS as exc:
            self.message(scene.guidance(str(exc)))

    def _closed(self, *_):
        if self.sender() is self.dialog:
            self.dialog = None
            self.update_pending()

    def record(self):
        self.close_preview()
        self.first = None
        self.update_pending()
        try:
            self.first = selection()
            self.update_pending()
            self.message()
        except (RuntimeError, ValueError) as exc:
            self.message(scene.guidance(str(exc)))

    def create(self):
        if self.trial_open():
            return
        try:
            self.close_preview()
            self.update_pending()
            if not self.first:
                raise ValueError(tr("A 侧或其拓扑已改变，请重新记录。"))
            node = pair(self.first, selection(), self.by_length.isChecked())
            self.first = None
            self.update_pending()
            self.message()
            self.refresh_manager(force=True)
            self.refresh(scene.current(), preferred=node)
            cmds.refresh(force=True)
        except (RuntimeError, ValueError) as exc:
            self.message(scene.guidance(str(exc)))

    def refresh(self, cloth, preferred=None):
        self.update_pending()
        names = scene.stitches(cloth)
        if self.signature != (cloth, names):
            self.signature = (cloth, names)
            self.list.clear()
            self.list.addItems(names)
            self.list.setEnabled(bool(names))
        chosen = preferred or self.node
        index = names.index(chosen) if chosen in names else 0
        self.list.setCurrentIndex(index if names else -1)
        self.choose(self.list.currentIndex())

    def choose(self, index):
        node = self.list.itemText(index) if index >= 0 else None
        if self.node != node:
            self.message()
        self.node = node
        self.editor.setVisible(bool(node))
        if not node:
            return
        names = [cmds.listConnections(node + ".cloth" + suffix, source=True, destination=False,
                                      type="pyrCloth") or ["?"] for suffix in ("A", "B")]
        self.count = len(cmds.getAttr(node + ".verticesA") or [])
        if cmds.getAttr(node + ".boundArcA"):
            detail = tr("按弧长 · {} 点 ↔ {} 点").format(self.count, len(cmds.getAttr(node + ".verticesB") or []))
            if names[0] != names[1]:
                detail += "\n{} ↔ {}".format(names[0][0], names[1][0])
        elif names[0] == names[1]:
            detail = tr("同一布料 · {} 对").format(self.count)
        else:
            detail = tr("{} ↔ {} · {} 对").format(names[0][0], names[1][0], self.count)
        self.summary.setText(detail)
        self.enabled.setChecked(cmds.getAttr(node + ".enabled"))
        self.reverse.setChecked(cmds.getAttr(node + ".reverseB"))
        for attr, widget in self.values.items():
            was_blocked = widget.blockSignals(True)
            widget.setValue(cmds.getAttr(node + "." + attr))
            widget.blockSignals(was_blocked)
        self.update_timing()

    def update_timing(self):
        solver = scene.first("pyrSolver")
        if not solver or not self.enabled.isChecked():
            self.timing.setText(tr("已停用缝线"))
            return
        start = cmds.getAttr(solver + ".startFrame") + self.values["delayFrames"].value()
        spread = abs(self.values["zipFrames"].value()) if self.count > 1 else 0
        end = start + spread + self.values["closeFrames"].value()
        hold = self.values["holdFrames"].value()
        release = tr("第 {} 帧后松开").format(end+hold) if hold else tr("持续保持")
        self.timing.setText(tr("第 {} 帧起，收紧至第 {} 帧").format(start, end) + " · " + release)

    def edit(self, attr, value):
        try:
            cmds.setAttr(self.node + "." + attr, value)
            self.update_timing()
            self.message()
            cmds.refresh(force=True)
        except RuntimeError as exc:
            self.message(scene.guidance(str(exc)))
            self.refresh(scene.current())

    def select(self, side):
        try:
            cloth = cmds.listConnections(self.node + ".cloth" + side, source=True, destination=False) or []
            if len(cloth) != 1:
                raise ValueError(tr("请检查两侧布料和拓扑，必要时重建缝线。"))
            info = scene.validation_info(cmds.pyrValidate(cloth=cloth[0]))
            ids = cmds.getAttr(self.node + ".vertices" + side) or []
            if (info["topologyHash"] != cmds.getAttr(self.node + ".boundTopology" + side)
                    or not ids or min(ids) < 0 or max(ids) >= info["vertices"]):
                raise ValueError(tr("请检查两侧布料和拓扑，必要时重建缝线。"))
            path = om.MSelectionList().add(info["result"]).getDagPath(0)
            component = om.MFnSingleIndexedComponent()
            data = component.create(om.MFn.kMeshVertComponent)
            component.addElements(ids)
            om.MGlobal.selectCommand(om.MSelectionList().add((path, data)), om.MGlobal.kReplaceList)
            self.message()
        except (RuntimeError, ValueError) as exc:
            self.message(scene.guidance(str(exc)))

    def locate(self):
        if self.node and cmds.objExists(self.node):
            cmds.select(self.node, replace=True)

    def remove(self):
        try:
            cmds.delete(self.node)
            self.refresh_manager(force=True)
        except RuntimeError as exc:
            self.message(scene.guidance(str(exc)))
