"""Docked view of the scene graph and the session's current task."""
import os

from maya import cmds, mel, OpenMayaUI
from ._qt import QtCore, QtWidgets, shiboken

from . import collider_check
from . import MANAGER_ICON, _module_root, appearance, paint, review, scene, tasks, wrap_scene, resolution
from .appearance import role, section
from .wraps import Wraps
from .materials import Materials
from .constraints import Constraints
from .debug import DebugPanel
from .environment import Forces, Colliders, identity
from .widgets import ButtonRow, align_labels, button, combo, description, fields, fit_caption, row
from .versions import Versions
from .output import Output
from .watch import InputWatch
from . import i18n, support
from .i18n import tr

CONTROL = "PyrrhaPhysicsWorkspaceControl"
TITLE = "Pyrrha Physics"
_view = None


def show():
    if cmds.workspaceControl(CONTROL, exists=True):
        cmds.workspaceControl(CONTROL, edit=True, restore=True)
    else:
        cmds.workspaceControl(CONTROL, label=TITLE, retain=False,
                              dockToMainWindow=("right", True), initialWidth=360,
                              minimumWidth=230, loadImmediately=True,
                              uiScript="from pyrrha_physics import manager; manager.restore()")
    if _view and shiboken.isValid(_view):
        _view.refresh(force=True)
        _view.setFocus()
    return _view


def restore():
    global _view
    from . import load_plugin
    if not cmds.pluginInfo("PyrrhaMaya", query=True, loaded=True):
        load_plugin()
    parent = OpenMayaUI.MQtUtil.getCurrentParent()
    if _view and shiboken.isValid(_view) and _view.parent() is not None:
        return
    _view = Manager()
    OpenMayaUI.MQtUtil.addWidgetToMayaLayout(int(shiboken.getCppPointer(_view)[0]), int(parent))


def close():
    global _view
    review.stop()
    if cmds.workspaceControl(CONTROL, exists=True):
        cmds.deleteUI(CONTROL)
    _view = None


class ManagerEmblem(QtWidgets.QLabel):
    """Use the native title bar only when the Manager owns the floating window."""

    def __init__(self, panel):
        super().__init__(panel)
        self.host = None
        self.icon = appearance.manager_icon(_module_root() / "icons" / MANAGER_ICON)
        if self.icon.isNull():
            self.hide()
            return
        panel.installEventFilter(self)

    def fit(self, heading):
        if self.icon.isNull():
            return
        heading.ensurePolished()
        side = max(16, heading.fontMetrics().height())
        self.setFixedSize(side, side)
        self.setPixmap(self.icon.pixmap(self.size()))

    def eventFilter(self, panel, event):
        # Maya reparents an ancestor of the panel when docking or undocking.
        if event.type() == QtCore.QEvent.Show and self.host is None:
            self.attach()
        elif event.type() == QtCore.QEvent.Hide and self.host is not None:
            if shiboken.isValid(self.host):
                self.host.windowTitleChanged.disconnect(self._title_changed)
                self._title_changed("")
            self.host = None
        return False

    def attach(self):
        window = self.window()
        main = OpenMayaUI.MQtUtil.mainWindow()
        if window is self.parentWidget() or shiboken.getCppPointer(window)[0] == main:
            self.show()
            return
        self.host = window
        self.original = window.windowIcon()
        window.windowTitleChanged.connect(self._title_changed)
        self._title_changed(window.windowTitle())

    def _title_changed(self, title):
        # Maya clears the title when another workspace control shares the window.
        if title == TITLE:
            self.host.setWindowIcon(self.icon)
        elif self.host.windowIcon().cacheKey() == self.icon.cacheKey():
            self.host.setWindowIcon(self.original)
        self.setVisible(title != TITLE)


def number():
    widget = QtWidgets.QSpinBox()
    widget.setRange(-2147483648, 2147483647)
    widget.setKeyboardTracking(False)
    widget.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
    widget.setMinimumWidth(62)
    return widget


def connected(address, upstream=True):
    items = cmds.listConnections(address, source=upstream, destination=not upstream,
                                 shapes=True) or []
    return items[0] if len(items) == 1 else None


def scene_nodes(cloth=None):
    cloth = cloth or scene.current()
    if not cloth:
        return {}
    cache = scene.cache_for(cloth)
    nodes = {"Solver": connected(cloth + ".solver"), "Cloth": cloth,
             "Material": scene.material_for(cloth),
             "Input": connected(cloth + ".inMesh"), "Cache": cache,
             "Output": connected(cache + ".resultShape") if cache else None}
    for index, node in enumerate(scene.constraints(cloth), 1):
        nodes["约束 {}".format(index)] = node
        if cmds.getAttr(node + ".constraintType") != 0:
            nodes["控制 {}".format(index)] = scene.target_for(node)
            if cmds.getAttr(node + ".constraintType", asString=True) == "Goal":
                nodes["形状 {}".format(index)] = connected(node + ".targetMesh")
    for index, node in enumerate(scene.stitches(cloth), 1):
        nodes["缝线 {}".format(index)] = node
    for index, body in enumerate(scene.colliders(), 1):
        nodes["碰撞 {}".format(index)] = body
        nodes["目标 {}".format(index)] = connected(body + ".inMesh")
    return nodes


class Manager(QtWidgets.QWidget):
    PAGE_NAMES = ("配置", "材质", "约束", "运行", "缓存", "回绑", "输出", "调试")
    SETUP, MATERIALS, CONSTRAINTS, SIMULATION, CACHE, WRAP, OUTPUT, DEBUG = range(8)

    def __init__(self):
        super().__init__()
        self.setObjectName("PyrrhaPhysicsManager")
        code = i18n.load_language()
        self.gap = appearance.gap(self)
        automatic = mel.eval("mayaDpiSetting -q -mode") == 0
        self.appearance = appearance.ManagerStyle(self, automatic)
        self.controller = tasks.instance()
        self.nodes = {}
        self.signature = None
        self.selection_key = None
        self.watch = InputWatch()
        self.destroyed.connect(self.watch.close)
        self.destroyed.connect(review.stop)
        self.tree_items = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.gap)
        inset = self.gap * 2
        header = QtWidgets.QVBoxLayout()
        header.setContentsMargins(inset, self.gap, inset, 0)
        self.emblem = ManagerEmblem(self)
        self.heading = role(description(), "heading")
        self.locate = button("定位", self.select_solver)
        self.locate.setToolTip("在场景中选择当前解算器。")
        self.language = QtWidgets.QComboBox()
        self.language.setMaxVisibleItems(16)
        for key, name in i18n.LANGUAGES.items():
            self.language.addItem(name, key)
        self.language.setCurrentIndex(self.language.findData(code))
        self.language.currentIndexChanged.connect(self.change_language)
        title = row(self.emblem, self.heading, self.locate)
        title.setStretch(1, 1)
        self.header_row = QtWidgets.QHBoxLayout()
        self.header_row.addLayout(title, 1)
        self.header_row.addWidget(self.language)
        header.addLayout(self.header_row)
        self.cloth_box = combo()
        self.cloth_box.setToolTip("选择当前衣件。在运行页可将两件衣服一起解算。")
        self.cloth_box.activated[int].connect(self.switch_cloth)
        header.addWidget(self.cloth_box)
        layout.addLayout(header)
        self.emblem.fit(self.heading)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.setUsesScrollButtons(True)
        self.page_picker = combo()
        self.page_picker.activated[int].connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.page_picker.setCurrentIndex)
        header.addWidget(self.page_picker)
        layout.addWidget(self.tabs, 1)
        self._setup_page()
        self.materials = Materials(self.refresh)
        self.page().addWidget(self.materials)
        self.constraints = Constraints(self.refresh)
        self.page().addWidget(self.constraints)
        self._simulation_page()
        self._cache_page()
        self.wraps = Wraps(self.controller,self.refresh)
        self.page().addWidget(self.wraps)
        self.output = Output(self.controller,self.versions,lambda:self.tabs.setCurrentIndex(self.CACHE))
        self.page().addWidget(self.output)
        self.debug = DebugPanel()
        self.page().addWidget(self.debug)
        self.wraps.export_result.clicked.connect(lambda:self.open_output(self.wraps.node))
        footer = role(QtWidgets.QFrame(), "footer")
        controls = QtWidgets.QVBoxLayout(footer)
        controls.setContentsMargins(inset, self.gap, inset, inset)
        controls.setSpacing(self.gap)
        self.current = role(description(), "playback")
        self.progress = QtWidgets.QProgressBar()
        self.status = description()
        self.constraints.fixed.edited.connect(self.status.setText)
        self.cancel = button("取消", self.controller.cancel)
        self.log = button("任务目录", self.open_job)
        controls.addWidget(self.current)
        controls.addWidget(self.status)
        self.jump = button("跳到问题帧",lambda:self.locate_issue(True))
        self.pick_issue = button("定位输入",lambda:self.locate_issue(False))
        controls.addLayout(ButtonRow(self.jump,self.pick_issue))
        self.inspect_issue = button("复核首错子步…", self.open_failure)
        controls.addWidget(self.inspect_issue)
        controls.addWidget(self.progress)
        controls.addLayout(ButtonRow(self.log, self.cancel))
        layout.addWidget(footer)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.controller.changed.connect(self.task_changed)
        self.controller.ended.connect(self.finished)
        self.controller.probe.changed.connect(self.availability)
        self.captions = i18n.PanelText(self)
        self.translate_controls()
        self.availability()
        if not self.controller.probe.device and not self.controller.active:
            self.controller.probe.start()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(350)
        self.refresh(force=True)
        painted = paint.current()
        if painted:
            self.tabs.setCurrentIndex(self.WRAP if cmds.nodeType(painted)=="pyrWrap" else self.CONSTRAINTS)
        self.task_changed()

    def change_language(self, index):
        i18n.set_language(self.language.itemData(index))
        self.translate_controls()
        if self.support_dialog and shiboken.isValid(self.support_dialog):
            self.support_dialog.translate()
        self.collisions.signature = None
        self.availability()
        self.refresh(force=True)
        self.task_changed()

    def translate_controls(self):
        rtl = self.language.currentData() in i18n.RIGHT_TO_LEFT
        self.setLayoutDirection(QtCore.Qt.RightToLeft if rtl else QtCore.Qt.LeftToRight)
        self.captions.apply()
        self.record_substeps.setText(tr("记录子步位置"))
        self.record_substeps.setToolTip(tr("将每个实际子步的布料位置另存到新版本。默认沿用上一姿态，可在缓存页开启插值。文件会增大，整帧输出不变。"))
        self.page_picker.clear()
        self.page_picker.addItems([tr(name) for name in self.PAGE_NAMES])
        self.page_picker.setCurrentIndex(self.tabs.currentIndex())
        self.language.setToolTip(tr("面板语言"))
        self.language.setAccessibleName(tr("面板语言"))
        self.tree.setHeaderLabels([tr("场景关系"), tr("对象")])
        self.debug.display.translate_legend()
        self.versions.review.translate_controls()
        self.materials.preview(self.materials.preset.currentIndex())
        for palette in (self.constraints.palette, self.wraps.palette):
            palette.update_mode()
        for index, label in enumerate(("快测", "预览", "标准", "精细")):
            count = self.quality.itemData(index)
            self.quality.setItemText(index, tr("{} · {} 子步").format(tr(label), count))
        self.output.translate_controls()
        align_labels(self.simulation_form, self.forces.form)
        self.fit_layout()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "versions"):
            self.fit_layout()

    def fit_layout(self):
        width = self.width()
        if self.appearance.fit(self, width, self.language.currentData()):
            self.emblem.fit(self.heading)
            align_labels(self.simulation_form, self.forces.form)
        self.fit_tree_header()
        header_width = (self.emblem.width() + self.heading.fontMetrics().horizontalAdvance(tr("解算器") + "   pyrSolver1")
                        + self.locate.sizeHint().width() + self.language.sizeHint().width() + 10 * self.gap)
        box = QtWidgets.QBoxLayout
        self.header_row.setDirection(box.TopToBottom if width < header_width else box.LeftToRight)
        bar = self.style().pixelMetric(QtWidgets.QStyle.PM_ScrollBarExtent)
        # Keep room for the captions of controls in a narrow, high-DPI dock.
        inset = min(2 * self.gap, max(3, width // 60))
        for index in range(self.tabs.count()):
            layout = self.tabs.widget(index).widget().layout()
            if layout.contentsMargins().left() != inset:
                layout.setContentsMargins(inset, 2 * self.gap, inset, 2 * self.gap)
        available = width - 2 * inset - bar
        self.output.fit_layout(available)
        fit_caption(self.mesh_preview, available)
        for actions in self.findChildren(ButtonRow):
            actions.fit(available)
        full = [tr(name) for name in self.PAGE_NAMES]
        metrics = self.tabs.tabBar().fontMetrics()
        # The stylesheet gives tabs a one-pixel divider and no horizontal
        # padding. Reserve the same side allowance for both caption sets.
        def fits(names):
            return sum(metrics.horizontalAdvance(name) + 2 * self.gap for name in names) <= width

        short = {"en": ("Setup", "Mat", "Con", "Sim", "Cache", "Wrap", "Out", "Debug"),
                 "ja": ("設定", "材質", "拘束", "計算", "キャッシュ", "ラップ", "出力", "デバッグ")}
        labels = full if fits(full) else short.get(self.language.currentData(), full)
        compact = self.language.currentData() != "zh" and not fits(labels)
        self.page_picker.setVisible(compact)
        self.tabs.tabBar().setVisible(not compact)
        policy = QtWidgets.QFormLayout.WrapAllRows if compact else QtWidgets.QFormLayout.WrapLongRows
        for form in (self.simulation_form, self.forces.form):
            if form.rowWrapPolicy() != policy:
                form.setRowWrapPolicy(policy)
        for index, name in enumerate(labels):
            if self.tabs.tabText(index) != name:
                self.tabs.setTabText(index, name)
            self.tabs.setTabToolTip(index, full[index])

    def page(self):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        container = role(QtWidgets.QWidget(), "page")
        layout = QtWidgets.QVBoxLayout(container)
        margin = 2 * self.gap
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(self.gap)
        scroll.setWidget(container)
        self.tabs.addTab(scroll, tr(self.PAGE_NAMES[self.tabs.count()]))
        return layout

    def fit_tree_header(self):
        header = self.tree.header()
        header.ensurePolished()
        title = self.tree.headerItem().text(0)
        metrics = self.tree.fontMetrics()
        widths = [header.fontMetrics().horizontalAdvance(title)]
        widths.extend(metrics.horizontalAdvance(item.text(0)) for item in self.tree_items.values())
        # Leave space for the unchanged Maya node name in a narrow dock.
        self.tree.setColumnWidth(0, min(max(widths) + 4 * self.gap, self.width() // 2))

    def _setup_page(self):
        page = self.page()
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.tree.itemClicked.connect(self.select_item)
        self.tree.itemDoubleClicked.connect(self.edit_item)
        self.tree.setMaximumHeight(self.fontMetrics().height() * 13)
        page.addWidget(self.tree, 1)
        self.fit_tree_header()
        self.setup_help = role(description(), "note")
        page.addWidget(self.setup_help)
        self.create = role(button("创建布料", self.create_cloth), "primary")
        self.add_collider = button("创建碰撞体", self.create_collider)
        self.add_collider.setToolTip("选择身体或道具的三角网格。按子步采集动画，软约束跟随目标。")
        page.addLayout(ButtonRow(self.create, self.add_collider))
        self.collisions = Colliders(self.controller, self.refresh)
        page.addWidget(self.collisions)
        self.rest_help = role(description(), "note")
        self.bind = button("绑定静止帧", self.bind_rest)
        self.bind.setToolTip("记录起始帧的网格和点序，保留固定顶点与其他约束。起步方式在运行页选择。")
        page.addWidget(self.rest_help)
        page.addWidget(self.bind)
        self.mesh_preview = button("局部加密预览…", self.open_mesh_preview)
        self.mesh_dialog = None
        page.addWidget(self.mesh_preview)
        page.addStretch()

    def _simulation_page(self):
        page = self.page()
        page.addWidget(section("求解设置"))
        self.mode = combo()
        self.mode.addItems(["数据诊断", "布料解算 · CUDA"])
        self.mode.currentIndexChanged.connect(self.mode_changed)
        page.addWidget(self.mode)
        self.start = number()
        self.end = number()
        for widget in (self.start, self.end):
            widget.editingFinished.connect(self.edit_range)
        self.quality = combo(minimum=5)
        for count in (2, 4, 6, 8):
            self.quality.addItem("", count)
        self.quality.addItem("自定义",None)
        self.quality.setToolTip("只调整每帧子步数。提高子步数后仍需检查收敛和接触间隙。")
        self.quality.activated[int].connect(self.set_quality)
        self.quality_label = QtWidgets.QLabel("质量")
        self.substeps = number()
        self.substeps.setRange(1, 128)
        self.substeps.editingFinished.connect(self.edit_substeps)
        self.steps_label = QtWidgets.QLabel("每帧子步")
        self.forces = Forces(self.controller, self.refresh)
        form = fields(self, ("起始帧", self.start), ("结束帧", self.end),
                      (self.quality_label, self.quality), (self.steps_label, self.substeps))
        page.addLayout(form)
        page.addWidget(self.forces)
        self.simulation_form = form
        align_labels(form, self.forces.form)
        self.range_button = button("取播放范围", self.playback_range)
        page.addWidget(section("检查与运行"))
        self.check_label = description("创建布料后检查场景。")
        page.addWidget(self.check_label)
        self.check_button = button("检查", self.validate)
        page.addLayout(ButtonRow(self.range_button, self.check_button))
        self.support_dialog = None
        self.support_button = button("初始承托检查…", self.open_support)
        self.support_button.setToolTip("仅测起始帧的间隙、合力和力矩。可以定位接触候选点。")
        page.addWidget(self.support_button)
        self.dense = self.dense_status = None
        self.dense_button = button("到起始帧并选择过密面", self.select_dense)
        self.dense_button.hide()
        page.addWidget(self.dense_button)
        self.proxy = None
        self.proxy_button = button("定位代理冲突面", self.select_proxy)
        self.proxy_button.hide()
        page.addWidget(self.proxy_button)
        self.explanation = role(description(), "note")
        page.addWidget(self.explanation)
        self.record_substeps = QtWidgets.QCheckBox()
        page.addWidget(self.record_substeps)
        self.run_button = role(button("运行诊断", self.submit), "primary")
        self.joint = button("联合解算两件…", self.open_layers)
        self.joint.setToolTip("选另一件衣服，检查起始间距，在同一次解算中处理相互碰撞。")
        self.layer_dialog = None
        page.addLayout(ButtonRow(self.run_button, self.joint))
        self.device = role(description(), "note")
        page.addWidget(self.device)
        page.addStretch(1)

    def open_support(self):
        from .support_dialog import SupportDialog
        if self.controller.active:
            return
        try:
            info = support.inspect(scene.current())
            if self.support_dialog and shiboken.isValid(self.support_dialog):
                self.support_dialog.close()
            self.support_dialog = SupportDialog(self,self.controller,info)
            self.support_dialog.show()
        except (RuntimeError,ValueError) as exc:
            self.check_label.setText(tr("检查未通过 · ") + scene.guidance(str(exc)))

    def open_layers(self):
        from .layer_dialog import JointDialog
        cloth = scene.current()
        if not cloth or self.controller.active:
            return
        self.edit_range()
        self.edit_substeps()
        if self.layer_dialog and shiboken.isValid(self.layer_dialog):
            self.layer_dialog.close()
        try:
            self.layer_dialog = JointDialog(self, self.controller, cloth)
            self.layer_dialog.show()
        except (RuntimeError, ValueError) as exc:
            self.status.setText(str(exc))

    def availability(self):
        probe = self.controller.probe
        ready = bool(probe.device)
        self.mode.setVisible(ready)
        self.binding_controls()
        if not ready:
            self.mode.setCurrentIndex(0)
        self.device.setText(probe.device or (tr("CUDA 不可用 · ") + probe.issue if probe.issue else ""))
        self.device.setVisible(bool(self.device.text()))
        self.mode_changed()

    def binding_controls(self):
        available = bool(self.controller.probe.device and self.nodes.get("Cloth"))
        for widget in (self.bind, self.rest_help):
            widget.setVisible(available)

    def clear_resolution(self):
        if self.dense_status and self.status.text() == self.dense_status:
            self.status.clear()
        self.dense = self.dense_status = self.proxy = None
        self.dense_button.hide()
        self.proxy_button.hide()
        self.check_label.setToolTip("")

    def mode_changed(self, *_):
        self.clear_resolution()
        solve = self.mode.currentIndex() == 1
        self.forces.setVisible(solve)
        self.support_button.setVisible(solve)
        self.quality.setVisible(solve)
        self.quality_label.setVisible(solve)
        self.substeps.setVisible(solve)
        self.steps_label.setVisible(solve)
        self.record_substeps.setVisible(solve)
        self.check_label.setText(tr("请检查当前帧和输入。"))
        self.explanation.setText(
            tr("从绑定帧零速起步。改变姿势、重力或支撑后，请重新解算。可在缓存页查看起步指标。")
            if solve else tr("诊断按帧增加高度，用于检查数据传递，不模拟布料。"))
        self.run_button.setText(tr("解算") if solve else tr("运行诊断"))
        self.joint.setVisible(solve and self.cloth_box.count() > 1 and bool(self.nodes.get("Cloth")))

    def open_mesh_preview(self):
        from .mesh_dialog import MeshDialog, ERRORS
        try:
            if self.mesh_dialog and shiboken.isValid(self.mesh_dialog):
                self.mesh_dialog.close()
            self.mesh_dialog = MeshDialog(self, scene.current())
            self.mesh_dialog.show()
        except ERRORS as exc:
            self.status.setText(tr("请检查当前帧和输入。"))
            self.status.setToolTip(str(exc))

    def bind_rest(self):
        try:
            frame = cmds.pyrBindRest(cloth=self.nodes["Cloth"], restOnly=True)
            self.refresh(force=True)
            self.mode.setCurrentIndex(1)
            self.status.setText(tr("已将第 {} 帧绑定为静止帧。").format(frame))
        except RuntimeError as exc:
            self.status.setText(tr("绑定失败 · ") + scene.guidance(str(exc)))

    def set_quality(self,index):
        steps = self.quality.itemData(index)
        if steps:
            self.substeps.setValue(steps)
            self.edit_substeps()
        else:
            self.substeps.setFocus()
            self.substeps.selectAll()
        self.sync_quality()

    def sync_quality(self):
        index = self.quality.findData(self.substeps.value())
        self.quality.setCurrentIndex(index if index>=0 else self.quality.count()-1)

    def edit_substeps(self):
        solver = self.nodes.get("Solver")
        if solver and self.controller.phase != "capture":
            address = solver + ".substeps"
            if cmds.getAttr(address) != self.substeps.value():
                try:
                    cmds.setAttr(address,self.substeps.value())
                except RuntimeError as exc:
                    self.status.setText(tr("请检查子步数是否可编辑。"))
                    self.status.setToolTip(str(exc))
                self.refresh(force=True)

    def _cache_page(self):
        page = self.page()
        self.versions = Versions(self.controller)
        self.versions.inspected_face.connect(self.inspected_face)
        page.addWidget(self.versions)
        self.output_link = button("输出变形序列…",lambda:self.open_output(self.nodes.get("Cloth")))
        page.addWidget(self.output_link)

    def open_output(self,node=None,poses=False):
        self.refresh(force=True)
        self.output.mode.setCurrentIndex(int(poses))
        self.tabs.setCurrentIndex(self.OUTPUT)
        self.output.refresh()
        if node and self.controller.phase!="capture":
            page = self.output.poses if poses else self.output
            page.choose(node)

    def switch_cloth(self, index):
        node = self.cloth_box.itemData(index)
        if node and self.controller.phase != "capture":
            scene.choose(node)
            self.refresh(force=True)

    def select_solver(self):
        if self.nodes.get("Solver"):
            cmds.select(self.nodes["Solver"], replace=True)

    def select_item(self, item, column):
        target = self.nodes.get(item.data(0, QtCore.Qt.UserRole))
        if target and cmds.objExists(target):
            cmds.select(target, replace=True)

    def edit_item(self, item, column):
        self.select_item(item, column)
        mel.eval("openAEWindow")

    def create_cloth(self):
        from .menu import create_cloth
        try:
            create_cloth()
            self.refresh(force=True)
        except RuntimeError as exc:
            self.status.setText(str(exc))

    def create_collider(self):
        from .menu import create_collider
        try:
            node = create_collider()
            self.collisions.choose_id = identity(node)
            self.refresh(force=True)
            self.status.setText(tr("碰撞体 · ") + node)
        except RuntimeError as exc:
            self.status.setText(str(exc))

    def edit_range(self):
        if self.nodes.get("Solver") and self.controller.phase != "capture":
            scene.change_range(self.start.value(), self.end.value())
            self.refresh(force=True)

    def playback_range(self):
        import math
        scene.change_range(math.floor(cmds.playbackOptions(q=True, minTime=True)),
                           math.floor(cmds.playbackOptions(q=True, maxTime=True)))
        self.refresh(force=True)

    def select_proxy(self):
        if self.controller.active or self.proxy is None:
            return
        try:
            self.proxy.select()
        except (RuntimeError, ValueError) as exc:
            self.clear_resolution()
            self.check_label.setText(str(exc))

    def select_dense(self):
        if self.controller.active or self.dense is None:
            return
        try:
            info = self.dense.select()
            self.dense_status = tr("已选中 {} 个过密面 · 第 {} 帧").format(info["count"], info["start"])
            self.status.setText(self.dense_status)
        except RuntimeError as exc:
            self.clear_resolution()
            self.check_label.setText(str(exc))

    def validate(self):
        self.clear_resolution()
        solve = self.mode.currentIndex() == 1
        initial = None
        try:
            info = resolution.inspect() if solve else scene.validate()
            issues = collider_check.findings(info["colliderSelf"]) if solve else []
            if issues:
                self.proxy = resolution.ProxyLocation(info, issues[0])
                self.proxy_button.show()
            blocked = issues and issues[0]["state"] == "blocked"
            if solve and (info["count"] or blocked):
                notes = []
                if info["count"]:
                    self.dense = resolution.Location(info)
                    self.dense_button.show()
                    notes.append(resolution.summary(info))
                if issues:
                    notes.extend([collider_check.summary(info["colliderSelf"]), collider_check.detail(issues[0]),
                                  collider_check.advice()])
                self.check_label.setText(tr("检查未通过 · {}\n{}").format(
                    info["source"].rsplit("|", 1)[-1], "\n".join(notes)))
                self.check_label.setToolTip(issues[0]["source"] if issues else info["source"])
                return False
            if solve and cmds.getAttr(info["cloth"]+".initialization")==2:
                initial = support.inspect(info["cloth"])
                if not support.passed(initial):
                    self.check_label.setText(tr("检查未通过 · ") + support.summary(initial)
                                             + tr("\n请打开「初始承托检查」定位。"))
                    return False
        except (RuntimeError,ValueError) as exc:
            self.check_label.setText(tr("检查未通过 · ") + scene.guidance(str(exc)))
            return False
        self.check_label.setText(tr("{} · {} 帧 · {} 点 · {} 面\n当前帧检查通过，采集时逐帧核对拓扑。").format(
            info["cloth"], info["end"] - info["start"] + 1, info["vertices"], info["triangles"]))
        if self.mode.currentIndex() == 1:
            count = len(scene.colliders(active_only=True))
            text = tr("\n重力 Y {:g} m/s² · 自碰撞{} · {} 子步\n已启用 {} / {} 个碰撞体").format(
                cmds.getAttr(self.nodes["Solver"] + ".gravityY"),
                tr("开") if cmds.getAttr(self.nodes["Cloth"] + ".selfContact") else tr("关"),
                self.substeps.value(), count, len(scene.colliders()))
            method = "MAS" if cmds.getAttr(self.nodes["Solver"] + ".femPreconditioner") else tr("对角")
            if count:
                text += tr(" · 跟随上限 0.5\u00a0mm")
            prediction = info.get("velocityPrediction", False)
            text += tr("\n预条件器 ") + method
            text += " · " + tr("速度预测") + " " + (tr("开") if prediction else tr("关"))
            if info.get("strictConvergence"):
                text += " · " + tr("严格收敛")
            elif info.get("extendNewtonLimit"):
                text += " · " + tr("最多 320 次迭代")
            if prediction or method == "MAS" or info.get("strictConvergence"):
                text += tr(" · 切换方法可能改变褶皱")
            if self.forces.startup.currentData():
                text += "\n" + tr("起步方式") + " · " + self.forces.startup.currentText()
                if initial:
                    text += "\n" + support.summary(initial)
            sizes = resolution.summary(info)
            if sizes:
                text += "\n" + sizes
                self.check_label.setToolTip(info["source"] + tr("\n此检查只覆盖相邻面的局部距离。"))
            if info["colliderSelf"]:
                text += "\n" + collider_check.summary(info["colliderSelf"])
                if issues:
                    text += "\n" + collider_check.detail(issues[0])
                    text += "\n" + tr("代理自身间距接近临界值，仍需检查建场结果。")
            if self.record_substeps.isChecked():
                from . import subframes
                text += "\n" + subframes.estimate([info], self.substeps.value())
            self.check_label.setText(self.check_label.text() + text)
        return True

    def submit(self):
        if self.mode.currentIndex() == 1 and scene.stitch_peers(scene.current()):
            self.open_layers()
            return
        self.edit_range()
        if self.validate():
            try:
                solve = self.mode.currentIndex() == 1
                self.controller.start(physics=solve, record_substeps=solve and self.record_substeps.isChecked())
            except (RuntimeError, OSError) as exc:
                self.status.setText(str(exc))

    def tab_changed(self, index):
        if index==self.OUTPUT:
            self.output.refresh()
        if index == self.WRAP:
            self.wraps.refresh(self.nodes.get("Cloth"))
        if index == self.CONSTRAINTS:
            self.constraints.refresh(self.nodes.get("Cloth"), force=True)
        if index == self.MATERIALS:
            self.materials.refresh(self.nodes.get("Cloth"), self.nodes.get("Material"), force=True)
        if index == self.CACHE:
            self.versions.reload()
        else:
            review.stop()
        # In Qt 5 a hidden page can retain the old font's minimum width
        # after a dock resize, even when the scroll area reports no overflow.
        if index >= 0:
            layout = self.tabs.widget(index).widget().layout()
            layout.invalidate()
            layout.activate()

    def inspected_face(self):
        # Selecting a peer's face in a report must not invalidate the report.
        self.selection_key = tuple(cmds.ls(selection=True, long=True, objectsOnly=True) or [])

    def refresh(self, force=False):
        if not force and (not self.isVisible() or self.controller.phase == "capture"):
            return
        # A dock can cross displays without resizing. Reuse the existing refresh.
        if self.appearance.dpi != self.logicalDpiY():
            self.fit_layout()
        choices = scene.garments()
        selection = tuple(cmds.ls(selection=True, long=True, objectsOnly=True) or [])
        if self.selection_key != selection and self.controller.phase != "capture":
            self.selection_key = selection
            selected_cloth = cmds.pyrClothForSelection()
            if not selected_cloth:
                linked = wrap_scene.selected(selection)
                selected_cloth = wrap_scene.source(linked,"cloth") if linked else None
            if selected_cloth and selected_cloth in choices:
                scene.choose(selected_cloth)
        nodes = scene_nodes()
        solver = nodes.get("Solver")
        values = tuple(cmds.getAttr(solver + "." + attr) for attr in ("startFrame", "endFrame", "substeps")) if solver else ()
        signature = (nodes, choices, values, scene.project(), cmds.file(query=True, sceneName=True))
        changed = signature != self.signature or self.watch.changed
        if self.versions.expire_check() and not (force or changed):
            self.versions.reload()
        if changed:
            self.versions.fingerprint = None
            self.watch.reset(nodes)
        if force or changed:
            if self.nodes.get("Cloth") != nodes.get("Cloth") and paint.current():
                active = nodes.get("Cloth")
                if not active or paint.current() not in [active] + scene.constraints(active) + wrap_scene.bindings(active):
                    paint.stop()
            self.nodes, self.signature = nodes, signature
            self.heading.setText(tr("解算器") + "   " + (solver or (tr("请选择衣件") if choices else tr("未配置"))))
            self.locate.setEnabled(bool(solver))
            self.cloth_box.clear()
            if not nodes:
                self.cloth_box.addItem(tr("请选择衣件"), None)
            for choice in choices:
                self.cloth_box.addItem(tr("当前衣件 · ") + choice, choice)
            self.cloth_box.setCurrentIndex(max(0, self.cloth_box.findData(nodes.get("Cloth"))))
            self.cloth_box.setVisible(len(choices) > 1)
            self.clear_resolution()
            self.check_label.setText(tr("请检查当前帧和输入。") if solver else tr("创建或选择布料后检查场景。"))
            self.current.setText(tr("当前回放    输入动画"))
            self.tree.clear()
            self.tree.setVisible(bool(nodes))
            self.setup_help.setText(tr("单击定位对象，双击编辑属性。") if nodes else
                                    tr("选择一个已三角化的网格，点击「创建布料」。"))
            self.binding_controls()
            self.tree_items.clear()
            for kind, node in nodes.items():
                item = QtWidgets.QTreeWidgetItem([i18n.scene_role(kind), node or tr("缺失")])
                item.setData(0, QtCore.Qt.UserRole, kind)
                item.setToolTip(0, item.text(0))
                if node:
                    item.setToolTip(1, node)
                self.tree.addTopLevelItem(item)
                self.tree_items[kind] = item
            self.fit_tree_header()
            if values:
                self.start.setValue(values[0])
                self.end.setValue(values[1])
                self.substeps.setValue(values[2])
                self.sync_quality()
                bound = cmds.getAttr(nodes["Cloth"] + ".restTopology")
                if bound:
                    frame = cmds.getAttr(nodes["Cloth"] + ".restFrame")
                    if cmds.getAttr(nodes["Cloth"] + ".initialization") == 0:
                        self.rest_help.setText(tr("静止帧 {} · 在 Constraints（约束）页固定顶点。").format(frame))
                    else:
                        self.rest_help.setText(tr("静止帧 {} · 请检查碰撞体与衣服的起始间距。").format(frame))
                else:
                    self.rest_help.setText(tr("回到起始帧 {}，切换至输入。无需选择顶点。").format(values[0]))
            self.controls()
            self.versions.reload()
        self.debug.refresh(nodes.get("Cloth"), force or changed)
        self.forces.refresh(nodes, force=force or changed)
        self.collisions.refresh(force=force or changed)
        if self.tabs.currentIndex() == self.WRAP:
            self.wraps.refresh(nodes.get("Cloth"))
        if self.tabs.currentIndex() == self.CONSTRAINTS:
            self.constraints.refresh(nodes.get("Cloth"), force=force or changed)
        if self.tabs.currentIndex() == self.MATERIALS:
            self.materials.refresh(nodes.get("Cloth"), nodes.get("Material"), force=force)
        cache = nodes.get("Cache")
        if cache:
            path = cmds.getAttr(cache + ".manifestPath") or ""
            if path != self.versions.current:
                self.versions.reload()
            self.versions.update_buttons()
            self.versions.review.sync()
            status = cmds.getAttr(cache + ".outStatus")
            version = self.versions.labels.get(path, tr("缺失"))
            if self.controller.phase == "complete" and self.controller.directory:
                from pathlib import Path
                attached = Path(path).parent.name == self.controller.directory.name
                if self.controller.layers:
                    attached = cmds.getAttr(cache + ".layerGroup") == self.controller.directory.name
                self.status.setText(self.controller.target + (tr(" · 已挂载") if attached else tr(" · 新版本已就绪，尚未挂载")))
            if status == "cache":
                if cmds.getAttr(cache + ".blendSubsteps") and cmds.getAttr(cache + ".boundSubstepHash"):
                    version += tr(" · 线性插值")
                self.current.setText(tr("当前回放    ") + version)
            elif status == "input":
                self.current.setText(tr("当前回放    输入动画"))
            else:
                self.current.setText(tr("正在显示输入 · ") + str(status))
        if self.tabs.currentIndex()==self.OUTPUT:
            self.output.refresh()
        if self.controller.issue:
            self.issue_actions()
        selected = set(cmds.ls(selection=True, objectsOnly=True) or [])
        if nodes.get("Input"):
            parent = cmds.listRelatives(nodes["Input"], parent=True) or []
            if selected.intersection(parent):
                selected.add(nodes["Cloth"])
        for kind, item in self.tree_items.items():
            item.setSelected(nodes[kind] in selected)

    def controls(self):
        task = self.controller
        editable = bool(self.nodes.get("Solver")) and task.phase != "capture"
        self.materials.setEnabled(task.phase != "capture")
        self.constraints.setEnabled(editable)
        self.debug.setEnabled(editable)
        self.wraps.setEnabled(editable)
        self.forces.setEnabled(editable)
        self.collisions.setEnabled(editable)
        self.constraints.fixed.setEnabled(editable and not task.active)
        self.bind.setEnabled(editable and not task.active)
        self.add_collider.setEnabled(editable and not task.active)
        self.mode.setEnabled(not task.active)
        self.language.setEnabled(not task.active)
        self.dense_button.setEnabled(editable and not task.active)
        self.proxy_button.setEnabled(editable and not task.active)
        self.support_button.setEnabled(editable and not task.active)
        self.quality.setEnabled(editable)
        for widget in (self.start, self.end, self.substeps, self.range_button, self.check_button):
            widget.setEnabled(editable)
        self.create.setEnabled(not task.active)
        self.mesh_preview.setEnabled(bool(self.nodes.get("Cloth")) and not task.active)
        self.cloth_box.setEnabled(task.phase != "capture")
        self.run_button.setEnabled(editable and not task.active)
        self.record_substeps.setEnabled(editable and not task.active)
        self.joint.setVisible(self.mode.currentIndex() == 1 and self.cloth_box.count() > 1
                              and bool(self.nodes.get("Cloth")))
        self.joint.setEnabled(editable and not task.active)
        self.versions.update_buttons()
        self.output_link.setEnabled(editable)
        self.output.result_changed()
        self.cancel.setVisible(task.active)
        self.cancel.setEnabled(not task.cancel_pending)
        self.progress.setVisible(task.active)
        self.log.setVisible(task.directory is not None)

    def open_failure(self):
        task = self.controller
        if task.directory and task.phase == "failed":
            self.versions.inspect_failures(task.directory.name)

    def issue_actions(self):
        task = self.controller
        failure = task.issue
        show = bool(failure and failure.frame is not None and task.phase=="failed")
        allowed = bool(show and task.targets.resolve(failure.identity))
        recorded = False
        if task.phase == "failed" and task.directory and task.targets:
            if task.layers:
                try:
                    recorded = (scene.current() in task.layers.names()
                                and (task.directory / "simulation" / "contact-failure.bin").is_file())
                except RuntimeError:
                    recorded = False
            else:
                recorded = bool(show and task.targets.current() and
                                (task.directory / "contact-failure.bin").is_file())
        self.inspect_issue.setVisible(recorded)
        for button in (self.jump,self.pick_issue):
            button.setVisible(show)
            button.setEnabled(allowed)
            button.setToolTip(tr("使用当前回放，仅定位问题时间或输入对象。") if allowed else
                              tr("请核实当前衣件、场景及目标与失败时一致。"))
        if show:
            self.pick_issue.setText(tr("选择碰撞体") if failure.identity else tr("选择布料"))

    def locate_issue(self,jump):
        task = self.controller
        self.issue_actions()
        if self.jump.isEnabled() and task.issue:
            try:
                task.targets.act(task.issue.identity,task.issue.frame if jump else None)
            except RuntimeError as exc:
                self.status.setText(str(exc))

    def task_changed(self):
        task = self.controller
        self.controls()
        labels = {"idle": "就绪", "capture": "采集输入", "starting": "启动 Worker",
                  "validating": "校验输入", "processing": "处理数据", "verifying": "校验结果",
                  "complete": "新版本已就绪，尚未挂载", "failed": "失败", "cancelled": "已取消"}
        labels["checked"] = "核对完成"
        if task.physics:
            labels["processing"] = "CUDA 解算"
            labels.update(support="检查初始承托", factorize="分解静力平衡矩阵", equilibrium="反求材料应力")
        if task.compare:
            labels["capture"] = "核对输入"
        if task.layers:
            labels["capture"] = "复核两件输入" if task.layers.reading else "同步采集两件"
            labels["processing"] = "联合解算"
            labels["checked"] = "两件核对完成"
            labels["complete"] = "联合版已就绪，尚未挂载"
        if task.baking:
            labels.update(capture="采集姿势", mapping="建立材料对应", rasterizing="检查 UV",
                          inspecting="检查姿势", reviewed="检查完成", rendering="烘焙贴图",
                          verifying="复核贴图", publishing="发布贴图", baked="烘焙完成")
        if task.is_atlas:
            from .atlas_run import LABELS
            labels.update(LABELS)
        if task.shading:
            from .material_task import LABELS
            labels.update(LABELS)
        if task.mapping:
            from .clip_maps import LABELS
            labels.update(LABELS)
        if task.clipping:
            from .clip_run import LABELS
            labels.update(LABELS)
        if task.fitting:
            labels.update(checking="核对快照", targets="读取碰撞目标", fitting="拟合低模",
                          publishing="写入拟合包", refitting="独立重算", comparing="比对拟合包",
                          fitted="拟合通过", rejected="拟合超限", installed="已安装修正")
        if task.exporting:
            labels.update(capture="采样序列",exchange="启动 Alembic 转换",writing="写入 Alembic",
                          opening="启动独立 Maya",reading="回读 Alembic",exported="输出完成")
        status = tr("取消待确认" if task.cancel_pending else labels[task.phase])
        from .diagnostics import single_line
        self.issue_actions()
        message = single_line(i18n.current_text(task.message))
        detail = task.issue.text if task.issue else message
        self.status.setToolTip(message)
        heading = " · ".join(x for x in (i18n.current_text(task.target), status) if x)
        self.status.setText(heading + ("\n" + detail if detail else ""))
        done,total = (task.fit_steps if task.phase in ("support","factorize","equilibrium")
                      else (task.completed,task.total))
        self.progress.setRange(0,total)
        self.progress.setValue(done)
        self.progress.setFormat("%v / %m    %p%")

    def finished(self):
        self.refresh(force=True)
        if self.controller.phase == "checked":
            self.versions.checked_backend = "uipc.cuda" if self.controller.physics else "diagnostic.offset"
            self.versions.fingerprint = self.controller.fingerprint
            if self.controller.layers:
                self.versions.checked_layers(self.controller.layers)
            self.versions.checked_inputs(self.controller)
            self.versions.reload()

    def open_job(self):
        directory = self.controller.directory
        if directory and directory.is_dir():
            os.startfile(str(directory))
