"""Result discovery and explicit switching. Only the Maya command binds a result."""
import os
from pathlib import Path
from time import perf_counter

from maya import cmds
from PySide2 import QtCore, QtGui, QtWidgets

from . import compare_run, failure, layer_failure, layer_result, layer_scene, review, scene
from .appearance import gap, role, section
from .widgets import ButtonRow
from .i18n import tr


class Versions(QtWidgets.QWidget):
    inspected_face = QtCore.Signal()

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.joints = {}
        self.sample = layer_scene.Observation()
        self.destroyed.connect(self.sample.close)
        self.current = ""
        self.items = role(QtWidgets.QListWidget(), "versions")
        self.items.setAlternatingRowColors(True)
        self.items.setWordWrap(True)
        self.items.setResizeMode(QtWidgets.QListView.Adjust)
        self.items.setTextElideMode(QtCore.Qt.ElideNone)
        self.items.currentRowChanged.connect(self.update_buttons)
        self.info = role(QtWidgets.QLabel(), "note")
        self.info.setWordWrap(True)
        self.info.setTextFormat(QtCore.Qt.PlainText)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(gap(self))
        self.source = QtWidgets.QPushButton("输入")
        self.cache = QtWidgets.QPushButton("缓存")
        for button, enabled in ((self.source, False), (self.cache, True)):
            button.setCheckable(True)
            button.clicked[bool].connect(lambda checked=False, value=enabled: self.toggle(value))
        self.mode_row = ButtonRow(self.source, self.cache)
        self.mode_row.setSpacing(2)
        layout.addLayout(self.mode_row)
        self.blend = QtWidgets.QCheckBox()
        self.blend.clicked[bool].connect(self.blend_substeps)
        self.blend.hide()
        layout.addWidget(self.blend)
        self.blend_note = role(QtWidgets.QLabel(), "note")
        self.blend_note.setWordWrap(True)
        self.blend_note.hide()
        layout.addWidget(self.blend_note)
        layout.addWidget(self.items, 1)
        layout.addWidget(self.info)
        self.advice = role(QtWidgets.QLabel(), "note")
        self.advice.setWordWrap(True)
        self.advice.setTextFormat(QtCore.Qt.PlainText)
        self.advice.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.advice.hide()
        layout.addWidget(self.advice)
        self.explanation = None
        self.checked_path = None
        self.failures = []
        self.failure_dialog = None
        self.history = QtWidgets.QPushButton("失败任务…")
        self.history.clicked.connect(lambda: self.inspect_failures())
        self.history.setToolTip("查看当前衣件的单件及联合任务，复核首错子步。")
        self.history.hide()
        self.mount = role(QtWidgets.QPushButton("挂载所选版本"), "primary")
        self.mount.clicked.connect(self.attach)
        self.check = QtWidgets.QPushButton("核对输入")
        self.check.clicked.connect(self.compare)
        self.browse = QtWidgets.QPushButton("定位文件")
        self.browse.clicked.connect(self.open_directory)
        reload_button = QtWidgets.QPushButton("刷新")
        reload_button.clicked.connect(self.reload)
        self.detach = QtWidgets.QPushButton("解除两件挂载")
        self.detach.setToolTip("两件都返回输入动画。磁盘上的版本会保留，可以撤销。")
        self.detach.clicked.connect(self.detach_pair)
        self.detach.hide()
        self.mount_row = ButtonRow(self.mount, self.check)
        layout.addLayout(self.mount_row)
        layout.addLayout(ButtonRow(self.browse, reload_button))
        layout.addWidget(self.detach)
        self.checks = section("检查与比较")
        layout.addWidget(self.checks)
        self.metrics = QtWidgets.QPushButton("查看解算指标")
        self.metrics.clicked.connect(self.inspect)
        self.metrics.hide()
        self.motion = QtWidgets.QPushButton("停稳检查…")
        self.motion.clicked.connect(self.check_motion)
        self.motion.setToolTip("检查正在回放的版本。可同时选择解算输出网格的顶点。")
        self.motion_dialog = None
        self.comparable = {}
        self.differences = QtWidgets.QPushButton("比较缓存版本…")
        self.differences.setToolTip("预览两版的整帧或共同子步位移。可先在列表中选中对照版本。")
        self.differences.clicked.connect(lambda: self.inspect_differences())
        self.difference_dialog = None
        self.inspect_row = ButtonRow(self.metrics, self.motion)
        layout.addLayout(self.inspect_row)
        self.timing = QtWidgets.QPushButton("任务耗时…")
        self.timing.clicked.connect(self.inspect_timing)
        self.timing_dialog = None
        self.timing_row = ButtonRow(self.differences, self.timing)
        layout.addLayout(self.timing_row)
        layout.addWidget(self.history)
        self.review = review.ContactReview(controller)
        layout.addWidget(self.review)
        self.report = None
        layout.addStretch()
        self.labels = {}
        self.cache_node = None
        self.fingerprint = None
        self.checked_backend = None
        self.backends = {}

    def expire_check(self):
        if self.sample.fingerprints and not self.sample.current():
            self.sample.close()
            return True
        return False

    def checked_inputs(self, task):
        self.explanation = None
        comparison = task.comparison
        if comparison and task.physics:
            self.explanation = comparison, comparison.describe(task.info["start"], task.substeps)

    def checked_layers(self, capture):
        try:
            self.sample.reset(capture.names(), dict(capture.fingerprints))
        except layer_result.ERRORS:
            self.sample.close()

    def detach_pair(self):
        try:
            target = scene.current()
            if (not target or scene.cache_for(target) != self.cache_node or self.controller.active):
                raise RuntimeError(tr("当前衣件已变化或正在运行任务。"))
            review.stop()
            cmds.pyrDetachLayers(cloth=target)
            self.reload()
        except RuntimeError as exc:
            self.info.setText(tr("解除失败 · ") + str(exc))

    def toggle(self, enabled):
        try:
            if (not self.cache_node or scene.cache_for(scene.current()) != self.cache_node or
                    self.controller.phase == "capture"):
                raise RuntimeError(tr("请在采集结束后刷新当前衣件。"))
            if not enabled:
                review.stop()
            cmds.setAttr(self.cache_node + ".enabled", enabled)
        except RuntimeError as exc:
            self.info.setText(tr("切换失败 · 请确认缓存可编辑且当前衣件未改变。"))
            self.info.setToolTip(str(exc))
        self.review.sync()
        self.update_buttons()

    def blend_substeps(self, enabled):
        try:
            target = scene.current()
            if (not target or scene.cache_for(target) != self.cache_node or self.controller.active or
                    cmds.getAttr(self.cache_node + ".manifestPath") != self.current):
                raise RuntimeError(tr("当前衣件已变化或正在运行任务。"))
            review.stop()
            cmds.pyrBlendSubsteps(enabled, cloth=target)
        except RuntimeError as exc:
            self.info.setText(tr("切换失败 · 请检查子步记录，并确认所有相关衣件都在显示缓存且可编辑。"))
            self.info.setToolTip(str(exc))
        self.review.sync()
        self.update_buttons()

    def selected(self):
        item = self.items.currentItem()
        return item.data(QtCore.Qt.UserRole) if item else None

    def update_buttons(self, *_):
        selected = self.selected()
        self.items.setVisible(self.items.count() > 0)
        lines = 5 if review.active() else min(24, max(6, 4 * self.items.count() + 1))
        self.items.setMaximumHeight(lines * self.fontMetrics().height())
        has_metrics = self.backends.get(selected) == "uipc.cuda"
        self.checks.setVisible(bool(has_metrics or self.current or self.failures))
        self.history.setVisible(bool(self.failures))
        self.history.setEnabled(self.controller.phase != "capture")
        joint = selected in self.joints
        bound = bool(self.cache_node and cmds.objExists(self.cache_node)
                     and cmds.getAttr(self.cache_node + ".layerGroup"))
        can_attach = not bound or joint
        self.mount.setText(tr("挂载所选两件") if joint else tr("挂载所选版本"))
        self.mount.setEnabled(bool(selected) and self.controller.phase != "capture" and can_attach)
        self.mount.setToolTip("" if can_attach else tr("切换至独立版本前，先解除两件挂载。"))
        self.detach.setVisible(bound)
        self.detach.setEnabled(not self.controller.active)
        self.source.setText(tr("本件输入") if bound else tr("输入"))
        version = self.labels.get(self.current, "")
        label = tr("本件缓存") if bound else tr("缓存")
        self.cache.setText((label + " " + version).rstrip())
        check_path = selected or self.current
        self.check.setText(tr("核对所选两件") if joint else
                           (tr("核对当前两件") if check_path in self.joints else
                            (tr("核对所选输入") if selected else tr("核对输入"))))
        self.check.setEnabled(check_path in self.backends and not self.controller.active)
        self.advice.setVisible(bool(check_path and check_path == self.checked_path))
        self.browse.setEnabled(bool(selected))
        self.metrics.setText(tr("查看联合间距…") if joint else tr("查看解算指标"))
        self.metrics.setVisible(has_metrics)
        self.timing.setVisible(has_metrics)
        self.timing.setEnabled(self.controller.phase != "capture")
        # Switching to a pair changes captions without resizing the dock.
        for actions in (self.mode_row, self.mount_row, self.inspect_row, self.timing_row):
            actions.fit()
        self.metrics.setEnabled(not joint or self.controller.phase != "capture")
        enabled = bool(self.cache_node and cmds.objExists(self.cache_node)
                       and cmds.getAttr(self.cache_node + ".enabled"))
        self.motion.setVisible(bool(self.current))
        self.motion.setEnabled(bool(enabled and self.current in self.backends and not self.controller.active))
        self.differences.setVisible(bool(self.current))
        self.differences.setEnabled(self.motion.isEnabled() and self.current in self.comparable)
        recorded = bool(self.cache_node and cmds.objExists(self.cache_node)
                        and cmds.getAttr(self.cache_node + ".boundSubstepHash"))
        self.blend.setVisible(recorded)
        self.blend.setChecked(recorded and cmds.getAttr(self.cache_node + ".blendSubsteps"))
        self.blend.setEnabled((enabled or self.blend.isChecked()) and not self.controller.active)
        self.blend.setText(tr("两件同时线性插值") if bound else tr("子步间线性插值"))
        self.blend.setToolTip(tr("在相邻的实算位置之间线性回放，改变帧间显示和取形。重新挂载时关闭。"))
        self.blend_note.setVisible(enabled and self.blend.isChecked())
        self.blend_note.setText(tr("插值不求解碰撞。请检查间隔内的接触。"))
        self.source.setChecked(not enabled)
        self.cache.setChecked(enabled)
        for button in (self.source, self.cache):
            button.setEnabled(bool(self.current) and self.controller.phase != "capture")

    def attach(self):
        path = self.selected()
        if not path:
            return
        try:
            target = scene.current()
            if not target or scene.cache_for(target) != self.cache_node:
                raise RuntimeError(tr("当前衣件已变化，请刷新版本。"))
            review.stop()
            started = perf_counter()
            if path in self.joints:
                self.fresh(path)
                cmds.pyrAttachLayers(path, cloth=target)
            else:
                cmds.pyrAttachCache(path, cloth=target)
            elapsed = perf_counter() - started
            self.reload()
            self.info.setText(self.info.text() + " · " + tr("挂载 {:.3f} s").format(elapsed))
        except layer_result.ERRORS as exc:
            self.info.setText(tr("挂载失败 · ") + str(exc))

    def fresh(self, path):
        old = self.joints[path]
        if (scene.current() is None or scene.cache_for(scene.current()) != self.cache_node
                or layer_scene.uid(scene.current()) != old.doc["clothId"]):
            raise ValueError(tr("衣件已更改，请刷新版本。"))
        value = layer_result.record(scene.project() / path, old.doc["clothId"])
        if value != old:
            raise ValueError(tr("文件已更改，请刷新版本。"))
        return value

    def compare(self):
        try:
            from .input_change import Comparison
            path = self.selected() or self.current
            if path in self.joints:
                record = self.fresh(path)
                self.controller.start_layers(*record.garments(), compare=True,
                                             comparison=Comparison(record.doc, record.peer))
                return
            target = scene.current()
            if path not in self.backends or not target or scene.cache_for(target) != self.cache_node:
                raise RuntimeError(tr("当前版本不可用，请先挂载完整缓存。"))
            doc, joint = scene.summary_entry(scene.project() / path, layer_scene.uid(target))
            if joint or doc["backend"] != self.backends[path]:
                raise ValueError(tr("文件已更改，请刷新版本。"))
            physics = doc["backend"] == "uipc.cuda"
            self.controller.start(compare=True, physics=physics,
                                  comparison=Comparison(doc) if physics else None)
        except layer_result.ERRORS as exc:
            self.info.setText(tr("核对失败 · ") + str(exc))

    def inspect_timing(self):
        from .timing_dialog import TimingDialog
        import shiboken2
        selected = self.selected()
        if self.backends.get(selected) != "uipc.cuda":
            return
        if self.timing_dialog and shiboken2.isValid(self.timing_dialog):
            self.timing_dialog.close()
        try:
            if selected in self.joints:
                self.fresh(selected)
            self.timing_dialog = TimingDialog(self, self.controller, selected, self.labels[selected])
            self.timing_dialog.show()
        except layer_result.ERRORS as exc:
            self.info.setText(tr("此版本没有完整的耗时记录，回放不受影响。"))
            self.info.setToolTip(str(exc))

    def inspect(self):
        from .report_dialog import Report
        import shiboken2
        selected = self.selected()
        if not selected or self.backends.get(selected) != "uipc.cuda":
            return
        if self.report and shiboken2.isValid(self.report):
            self.report.close()
        try:
            if selected in self.joints:
                from .layer_plot import GapDialog
                self.report = GapDialog(self, self.controller, self.fresh(selected), self.labels[selected])
            else:
                self.report = Report(self,self.controller,selected,self.labels[selected])
            self.report.show()
        except layer_result.ERRORS as exc:
            self.info.setText(tr("无法打开此版指标，请刷新版本列表。"))
            self.info.setToolTip(str(exc))

    def inspect_failures(self, job_id=None):
        from .failure_dialog import FailureDialog
        import shiboken2
        if self.failure_dialog and shiboken2.isValid(self.failure_dialog):
            self.failure_dialog.close()
            self.failure_dialog = None
        try:
            self.reload()
            if job_id and not any(e.job == job_id for e in self.failures):
                raise ValueError(failure.CHANGED)
            history = failure.History(self.failures)
            self.failure_dialog = FailureDialog(self, history, job_id)
            self.failure_dialog.show()
        except failure.ERRORS as exc:
            self.info.setText(tr("无法打开失败记录，请刷新后重试。") + " " + failure.explain(str(exc)))

    def check_motion(self):
        from . import motion
        from .motion_dialog import MotionDialog
        import shiboken2
        if self.motion_dialog and shiboken2.isValid(self.motion_dialog):
            self.motion_dialog.close()
            self.motion_dialog = None
        try:
            source = motion.Source()
            self.motion_dialog = MotionDialog(self,source,self.labels.get(source.relative,""))
            self.motion_dialog.show()
        except motion.ERRORS as exc:
            self.info.setText(tr("无法检查当前缓存。")+str(exc))

    def inspect_differences(self, other_job=None):
        from .compare_dialog import CompareDialog
        import shiboken2
        if self.difference_dialog and shiboken2.isValid(self.difference_dialog):
            self.difference_dialog.close()
            self.difference_dialog = None
        try:
            self.difference_dialog = CompareDialog(self, other_job)
            self.difference_dialog.show()
        except compare_run.ERRORS as exc:
            self.info.setText(tr("无法比较缓存。") + str(exc))
        return self.difference_dialog

    def open_directory(self):
        if self.selected():
            path = scene.project() / self.selected()
            if path.parent.is_dir():
                os.startfile(str(path.parent))

    def reload(self):
        self.checked_path = None
        selected = self.selected()
        self.items.clear()
        self.labels.clear()
        self.comparable.clear()
        self.failures.clear()
        self.backends.clear()
        self.joints.clear()
        self.expire_check()
        self.cache_node = scene.cache_for(scene.current())
        self.current = ""
        cloth = scene.current()
        if not self.cache_node or not cloth:
            self.review.bind(None, None, "")
            self.info.setText(tr("请先创建布料。"))
            self.update_buttons()
            return
        self.current = cmds.getAttr(self.cache_node + ".manifestPath") or ""
        identity = cmds.ls(cloth, uuid=True)[0]
        try:
            topology = scene.validate()["topologyHash"]
        except RuntimeError:
            topology = None
        project = scene.project()
        mounted = None
        candidates = []
        unfinished = 0
        for directory in (project / "cache" / "pyrrha").glob("*"):
            path = directory / "result.json"
            try:
                if not path.is_file():
                    if (directory / "job.json").is_file():
                        doc = scene.read_json(directory / "job.json")
                        if doc.get("clothId") == identity:
                            unfinished += 1
                            entry = failure.discover(directory, doc, identity)
                            if entry:
                                self.failures.append(entry)
                    elif (directory / "pair.json").is_file():
                        entry = layer_failure.discover(directory, identity)
                        if entry:
                            self.failures.append(entry)
                    continue
                doc, joint = scene.summary_entry(path, identity)
                candidates.append((path.stat().st_mtime_ns, path, doc, joint))
            except layer_result.ERRORS:
                continue
        for index, (_, path, doc, joint) in reversed(list(enumerate(sorted(candidates), 1))):
            relative = path.relative_to(project).as_posix()
            label = "v{:03d}".format(index)
            self.labels[relative] = label
            self.backends[relative] = doc["backend"]
            if relative == self.current:
                mounted = doc
            compatible = doc.get("topologyHash") == topology and topology is not None
            status = [tr("当前") if self.current == relative else tr("未挂载")]
            partner = ""
            if joint:
                self.joints[relative] = joint
                try:
                    _, name = joint.garments()
                    partner = layer_scene.short(layer_scene.label(name))
                except layer_result.ERRORS:
                    compatible = False
                    partner = joint.peer["clothId"][:12]
            if not compatible:
                status.append(tr("衣件或拓扑不匹配") if joint else tr("拓扑或连接不匹配"))
            elif joint:
                matched = joint.matches(self.sample.fingerprints)
                status.append(tr("两件待核对") if matched is None else (tr("两件已核对") if matched else tr("联合版已过期")))
            elif self.fingerprint and self.checked_backend == doc["backend"]:
                matched = doc.get("inputHash") == self.fingerprint
                status.append(tr("已核对") if matched else tr("已过期"))
                if not matched and doc["schemaVersion"] in (2, 3, 4):
                    status.append(tr("旧版求解设置"))
            else:
                status.append(tr("待核对"))
            checked = self.sample.fingerprints if joint else self.fingerprint
            if checked and self.explanation:
                comparison, advice = self.explanation
                if comparison.matches(*((doc, joint.peer) if joint else (doc,))):
                    self.checked_path = relative
                    self.advice.setText(label + " · " + advice)
            kind = tr("诊断")
            if doc["backend"] == "uipc.cuda":
                schema = doc["layers"]["memberSchema"] if joint else doc["schemaVersion"]
                kind = tr("联合") if joint else tr("解算")
                if "initialization" in doc["physics"]:
                    startup = doc["physics"]["initialization"]
                    kind = tr("仅接触") if startup == "contact-only" else tr("无下坠")
                    if startup == "sag-free-v1":
                        kind += " v1"
                solver = doc["physics"].get("solver", {})
                kind += " MAS" if solver.get("femPreconditioner") == "mas" else tr(" 对角")
                if solver.get("velocityPrediction"):
                    kind += " · " + tr("速度预测")
                if schema == 10:
                    kind += " · " + tr("严格收敛")
                if "subframePositions" in doc:
                    kind += " · " + tr("子步回放 ×{}").format(doc["physics"]["substeps"])
            # Keep the frame range together when the list wraps on a narrow dock.
            title = "{} · {}  {}\u2060–\u2060{}\n{}".format(
                label, kind, doc["startFrame"], doc["endFrame"], " · ".join(status))
            if joint:
                title += tr("\n配对  ") + partner
            item = QtWidgets.QListWidgetItem(title)
            if relative == self.current:
                item.setForeground(QtGui.QColor("#add9e6"))
            item.setToolTip(relative)
            if compatible:
                item.setData(QtCore.Qt.UserRole, relative)
                try:
                    self.comparable[relative] = compare_run.Version(doc)
                except compare_run.ERRORS:
                    pass
            self.items.addItem(item)
            if relative == selected:
                self.items.setCurrentItem(item)
        self.history.setText(tr("失败记录 · {} 项…").format(len(self.failures)))
        self.review.bind(cloth, mounted, self.labels.get(self.current, ""))
        if self.current and self.current not in self.labels:
            self.items.insertItem(0, tr("当前 · 缺失或已损坏\n") + Path(self.current).parent.name[:8])
        if self.items.currentRow() < 0 and self.items.count():
            self.items.setCurrentRow(0)
        self.info.setText(tr("已完成 {} 版 · 未完成 {} 项").format(len(candidates), unfinished))
        self.update_buttons()
