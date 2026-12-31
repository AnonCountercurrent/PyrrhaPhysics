"""Frame review for artists. All scene-changing navigation is explicit."""
from maya import cmds
from maya.api import OpenMaya as om
from PySide2 import QtCore, QtWidgets

from . import display_scan as audit, wrap_scene
from .appearance import role
from .i18n import tr
from .locate import handle, node_name
from .probe_dialog import spin
from .widgets import button, combo, description, fields, row


def short(name):
    return name.rsplit("|", 1)[-1]


def obstacle_label(paths, index):
    name = short(paths[index])
    if len(paths) == 1:
        return name
    if sum(short(other) == name for other in paths) > 1:
        name = paths[index].lstrip("|")
    return "{} · {}".format(index+1, name)


def current(ref):
    name = node_name(ref)
    if not name:
        raise RuntimeError(tr("对象已变化，请重新指定。"))
    return name


def named_metric(key):
    return {"nearest": tr("最小间隙"), "obstacle": tr("比较面"),
            "jump": tr("运动二阶差分"), "speed": tr("单步位移"),
            "added": tr("新增二阶差分"), "offset": tr("本级偏移"),
            "locked": tr("零权重点漂移"), "selfPair": tr("自交面"),
            "turnFace": tr("法线突转"), "stretchFace": tr("伸长比")}[key]


def measure(stage, key):
    if key == "obstacle":
        return stage.get("nearest")
    return stage.get(key)


def frame_label(frame):
    return "F" + ("{:.8f}".format(frame).rstrip("0").rstrip("."))


def playback(row, options):
    lines = []
    for item in row.get("playback", []):
        index = item["surface"]
        name = tr("最终面") if index == -1 else obstacle_label(options["obstacles"], index)
        if "frame" in item:
            pose = tr("布料缓存 ×{} · {}").format(
                item["rate"], frame_label(item["frame"]))
            recorded = om.MTime(item["frame"], om.MTime.uiUnit()).value
            if "blend" in item:
                pose += tr(" → {}（线性插值 {:.2%}）").format(
                    frame_label(item["nextFrame"]), item["blend"])
            elif recorded < row["frame"]:
                pose += tr("（沿用较早样本）")
            elif recorded > row["frame"]:
                pose += tr("（缓存时刻较晚）")
        elif item.get("input"):
            pose = tr("显示输入")
        else:
            pose = tr("场景网格")
        if item.get("hold"):
            pose += tr(" · 修型预览")
        lines.append(name+" · "+pose)
    return lines


def detail(stage, obstacles, obstacle=None):
    lines = []
    if "totalVertices" in stage:
        lines.append(tr("局部 · {} / {} 点 · {} / {} 三角形").format(
            stage["vertices"], stage["totalVertices"], stage["triangles"], stage["totalTriangles"]))
    pair = audit.clearance(stage, obstacle)
    if pair:
        lines.append(tr("{} · {:.4f} mm · 面 {} ↔ {} · 三角形 {} ↔ {}").format(
            obstacle_label(obstacles, pair["obstacle"]), pair["mm"], pair["face"], pair["obstacleFace"],
            pair["triangle"], pair["obstacleTriangle"]))
        lines.append(tr("相交或接触 {} 个三角面 / {} 对 · 分离但不足 {} 个三角面 / {} 对").format(
            pair["touching"], pair["touchingPairs"], pair["near"], pair["nearPairs"]))
    for a,b in (("speed","jump"), ("offset","added")):
        values = [named_metric(key)+" {:.4f} mm · v{}".format(stage[key]["mm"], stage[key]["vertex"])
                  for key in (a,b) if stage.get(key)]
        if values:
            lines.append("    ".join(values))
    if stage.get("locked"):
        locked = stage["locked"]
        lines.append(tr("零权重 {} 点 · 最大偏移 {:.5f} mm · v{}").format(
            locked["count"], locked["mm"], locked["vertex"]))
    notes = [tr("三角形 {} · 相对首样本最大边长比 {:.3f}").format(
        stage["triangles"], stage["stretch"])]
    if stage.get("turns"):
        notes.append(tr("法线突转 {}").format(stage["turns"]))
    if stage.get("changedDiagonal"):
        notes.append(tr("三角化已变化"))
    if "selfPairs" in stage:
        notes.append(tr("非邻接自交 {} 对").format(stage["selfPairs"]))
    lines.append(" · ".join(notes))
    return "\n".join(lines)


class DisplayDialog(QtWidgets.QDialog):
    def __init__(self, parent, wrap=None, final=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("逐帧检查显示面"))
        self.wrap = handle(wrap) if wrap else None
        self.refs = {}
        self.report = None
        form = QtWidgets.QVBoxLayout(self)
        self.names = {}
        rows = []
        for key, name in (("final", tr("最终面")), ("obstacles", tr("比较网格")),
                          ("reference", tr("刚性参考体"))):
            edit = self.names[key] = QtWidgets.QLineEdit()
            edit.setReadOnly(True)
            pick = button(tr("取选择"), lambda checked=False, k=key: self.pick(k))
            clear = button(tr("清除"), lambda checked=False, k=key: self.assign(k, []))
            rows.append((name, row(edit, pick, clear)))
            self.assign(key, [])
        self.steps = spin(1, 128, 1)
        self.percent = spin(0, 99, 0)
        self.percent.setSuffix(" %")
        self.percent.setToolTip(tr("0% 检查等分点，含首尾。其余值在每个等分间隔内取一次，跳过端点。50% 查中点，99% 查接近下一个样本的时刻。"))
        self.grid = button(tr("按缓存等分"), self.match_grid)
        self.grid.setToolTip(tr("读取首帧上各面实际挂载的缓存频率，设置能覆盖所有记录时刻的等分数。"))
        self.first = spin(-1000000, 1000000, int(cmds.playbackOptions(q=True, minTime=True)))
        self.last = spin(-1000000, 1000000, int(cmds.playbackOptions(q=True, maxTime=True)))
        self.gap = spin(0, 1.e6, 1., 3)
        self.wrap_mode = QtWidgets.QCheckBox(tr("同时核对回绑各阶段"))
        self.wrap_mode.setEnabled(bool(wrap))
        if wrap:
            self.wrap_mode.setChecked(True)
            self.wrap_mode.setToolTip(wrap)
            known = [n for uid, n in wrap_scene.surfaces(wrap) if n]
            if known:
                self.assign("obstacles", known)
        self.assign("final", [final] if final else [])
        self.self_check = QtWidgets.QCheckBox(tr("检查非邻接自交"))
        offset = QtWidgets.QLabel(tr("间隔内位置"))
        offset.setToolTip(self.percent.toolTip())
        form.addLayout(fields(self, *rows,
                              (tr("起止帧"), row(self.first, self.last, offset, self.percent)),
                              (tr("每帧等分数"), row(self.steps, QtWidgets.QLabel(tr("目标间隙 · mm")), self.gap))))
        self.region = None
        self.scope = description(tr("整个显示面"))
        self.use_region = button(tr("取选中点或面"), self.pick_region)
        self.use_region.setToolTip(tr("顶点选区检查所选点和接触这些点的三角形。面选区检查整面及其顶点。自交检查包含区域外的对面。"))
        self.all_mesh = button(tr("整件"), self.clear_region)
        form.addLayout(row(self.scope, self.use_region, self.all_mesh))
        form.addLayout(row(self.wrap_mode, self.self_check, self.grid))
        self.run = button(tr("检查整段 · Esc 可取消"), self.inspect)
        form.addWidget(self.run)
        self.status = role(description(), "note")
        form.addWidget(self.status)
        self.comparison = QtWidgets.QWidget()
        self.compare_choice = combo()
        choose = QtWidgets.QHBoxLayout(self.comparison)
        choose.setContentsMargins(0, 0, 0, 0)
        choose.addWidget(QtWidgets.QLabel(tr("间距对象")))
        choose.addWidget(self.compare_choice, 1)
        self.comparison.setToolTip(tr("只切换间距、接触统计和两侧面定位。查找最近时刻请点下方按钮。"))
        form.addWidget(self.comparison)
        self.stage = combo()
        self.measure_choice = combo()
        self.extreme = button(tr("找峰值或最小间隙"), self.find)
        form.addLayout(row(self.stage, self.measure_choice, self.extreme))
        self.scrub = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.scrub.setRange(0, 0)
        self.time = QtWidgets.QLabel()
        form.addLayout(row(self.time, self.scrub))
        self.details = QtWidgets.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMinimumHeight(7*self.fontMetrics().lineSpacing()+15)
        form.addWidget(self.details)
        form.addWidget(description(tr("只测所列网格在采样时刻的表面距离。未查封闭体包含和采样间的运动。缓存按当前模式取上一姿态或线性插值。二阶差分也可能来自真实冲击。")))
        self.go = button(tr("跳到当前样本并定位"), self.locate)
        self.camera_help = button(tr("视口碎点排查…"), self.show_camera)
        form.addLayout(row(self.camera_help, button(tr("关闭"), self.close), self.go))
        for box in (self.first, self.last, self.steps, self.gap, self.percent):
            box.valueChanged.connect(self.reset)
        for opt in (self.wrap_mode, self.self_check):
            opt.toggled.connect(self.reset)
        self.compare_choice.currentIndexChanged.connect(self.refresh)
        self.stage.currentIndexChanged.connect(self.choose)
        self.measure_choice.currentIndexChanged.connect(self.refresh)
        self.scrub.valueChanged.connect(self.refresh)
        self.reset()
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.resize(max(640, self.fontMetrics().height()*39), self.sizeHint().height())

    def show_camera(self):
        """A snapshot from the current view, independent of the scan slider."""
        from maya import OpenMaya as om, OpenMayaUI as ui
        dialog = self.camera_dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(tr("检查视口深度"))
        dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        form = QtWidgets.QVBoxLayout(dialog)
        try:
            path = om.MDagPath()
            ui.M3dView.active3dView().getCamera(path)
            camera = om.MFnCamera(path)
            snapshot = tr("当前视口 · {} · F{:g}\n近裁剪面 {:g} mm · 远裁剪面 {:g} mm").format(
                path.fullPathName(), cmds.currentTime(q=True),
                camera.nearClippingPlane()*10, camera.farClippingPlane()*10)
        except (RuntimeError, TypeError, AttributeError):
            snapshot = tr("无法读取视口相机。请激活模型视口后重试。")
        self.camera_values = role(description(snapshot), "heading")
        form.addWidget(self.camera_values)
        form.addWidget(description(tr("如果显示面间距合格，画面却有闪烁或碎点，请在相同帧、相同机位用相机副本稍微调大近裁剪距离。确认前景仍完整，再切回原值比较。")))
        form.addWidget(description(tr("若碎点只随裁剪距离变化，优先排查视口深度精度。真实相交仍需处理。此处只读当前视口，未修改相机或解算。")))
        form.addWidget(button(tr("关闭"), dialog.close))
        dialog.resize(max(450, 29*self.fontMetrics().height()), dialog.sizeHint().height())
        dialog.open()

    def assign(self, key, names):
        self.refs[key] = [handle(n) for n in names]
        text = ", ".join(obstacle_label(names, i) if key == "obstacles" else short(n)
                         for i, n in enumerate(names))
        self.names[key].setText(text)
        self.names[key].setToolTip("\n".join(names))
        if hasattr(self, "status"):
            self.reset()

    def pick(self, key):
        try:
            names = cmds.ls(sl=True, long=True) or []
            if not names or (key != "obstacles" and len(names) != 1):
                raise ValueError(tr("请为此栏选择对象。"))
            if key != "reference":
                names = [audit.shape(n) for n in names]
            elif not cmds.objectType(names[0], isAType="transform"):
                raise ValueError(tr("请选择一个参考变换。"))
            self.assign(key, names)
        except Exception as exc:
            self.status.setText(str(exc))

    def pick_region(self):
        self.reset()
        try:
            if not self.refs["final"]:
                raise ValueError(tr("请先指定最终显示面。"))
            self.region = audit.selected_region(current(self.refs["final"][0]))
            self.scope.setText((tr("已选 {} 点") if self.region["kind"] == "vertices"
                                else tr("已选 {} 面")).format(len(self.region["ids"])))
            self.run.setEnabled(True)
        except Exception as exc:
            self.region = None
            self.scope.setText(tr("请重新选择或改为整件"))
            self.run.setEnabled(False)
            self.status.setText(str(exc))

    def clear_region(self):
        self.region = None
        self.scope.setText(tr("整个显示面"))
        self.run.setEnabled(True)
        self.reset()

    def reset(self, *_):
        self.report = None
        self.details.clear()
        self.time.clear()
        self.compare_choice.clear()
        self.comparison.hide()
        self.stage.clear()
        self.measure_choice.clear()
        self.go.setEnabled(False)
        self.scrub.setRange(0, 0)
        self.extreme.setEnabled(False)
        self.status.setText(tr("留空比较网格仅查运动与形变。时间和选择只在主动定位时改变。"))

    def match_grid(self):
        self.reset()
        try:
            if not self.refs["final"]:
                raise ValueError(tr("请先指定最终显示面。"))
            rate = audit.playback_grid(current(self.refs["final"][0]), self.first.value(),
                                       [current(h) for h in self.refs["obstacles"]])
            self.steps.setValue(rate)
            limit = self.first.value() + (4096 if self.percent.value() else 4095)//rate
            if self.last.value() > limit:
                self.status.setText(tr("每帧 {} 等分。本次最多检查至 F{}，请缩短帧段。").format(rate, limit))
            else:
                self.status.setText(tr("按首帧的缓存频率设为每帧 {} 等分。").format(rate))
        except Exception as exc:
            self.status.setText(str(exc))

    def inspect(self):
        self.reset()
        try:
            chosen = {k: [current(h) for h in refs] for k, refs in self.refs.items()}
            if not chosen["final"]:
                raise ValueError(tr("请先指定最终显示面。"))
            self.report = audit.scan(chosen["final"][0], self.first.value(), self.last.value(),
                                     chosen["obstacles"], current(self.wrap) if self.wrap_mode.isChecked() else None,
                                     next(iter(chosen["reference"]), None), self.gap.value(),
                                     self.steps.value(), self.self_check.isChecked(), self.region,
                                     interval_percent=self.percent.value())
            rows = self.report["rows"]
            self.scrub.setRange(0, len(rows)-1)
            self.status.setText(tr("{} 个样本 · {:.2f} s · {} 个比较网格 · {}").format(
                len(rows), self.report["seconds"], len(chosen["obstacles"]),
                tr("检查非邻接自交") if self.self_check.isChecked() else
                tr("未检查自交")))
            if self.percent.value():
                note = tr("只查每个间隔的 {}%，不含端点。").format(self.percent.value())
                self.status.setText(note + " " + self.status.text())
            if self.region:
                note = (tr("局部检查，不含模拟低模。") if self.wrap_mode.isChecked()
                        else tr("仅检查所选显示区域。"))
                self.status.setText(note + " " + self.status.text())
            paths = self.report["options"]["obstacles"]
            if len(paths) > 1:
                self.compare_choice.addItem(tr("全部比较网格"))
                for i, path in enumerate(paths):
                    self.compare_choice.addItem(obstacle_label(paths, i), i)
                    self.compare_choice.setItemData(i+1, path, QtCore.Qt.ToolTipRole)
                self.comparison.show()
            for key in ("final","corrected","raw","sim","input"):
                if key in rows[0]["stages"]:
                    self.stage.addItem(audit.label(key), key)
            self.find()
        except Exception as exc:
            self.reset()
            self.status.setText(str(exc))

    def choose(self, *_):
        if not self.report or not self.stage.currentData():
            return
        previous = self.measure_choice.currentData()
        self.measure_choice.clear()
        stage = self.stage.currentData()
        for metric in ("nearest", "obstacle", "added", "offset", "jump", "speed", "locked", "selfPair",
                       "turnFace", "stretchFace"):
            if any(measure(r["stages"][stage], metric) is not None for r in self.report["rows"]):
                self.measure_choice.addItem(named_metric(metric), metric)
        self.measure_choice.setCurrentIndex(max(0, self.measure_choice.findData(previous)))
        self.refresh()

    def find(self):
        if not self.report:
            return
        metric = self.measure_choice.currentData()
        ranking = {"obstacle":"nearest", "stretchFace":"stretch", "turnFace":"turns", "selfPair":"selfPairs"}
        idx = audit.worst(self.report, self.stage.currentData(), ranking.get(metric, metric),
                          obstacle=self.compare_choice.currentData())
        if idx is not None:
            self.scrub.setValue(idx)
        self.refresh()

    def refresh(self, *_):
        key = self.stage.currentData()
        if not self.report or not key:
            return
        current_row = self.report["rows"][self.scrub.value()]
        data = current_row["stages"][key]
        self.time.setText(frame_label(current_row["frame"]))
        lines = playback(current_row, self.report["options"])
        selected = self.compare_choice.currentData()
        self.compare_choice.setToolTip(self.report["options"]["obstacles"][selected]
                                       if selected is not None else self.comparison.toolTip())
        text = "\n".join(lines + [detail(data, self.report["options"]["obstacles"], selected)])
        if current_row.get("correction") == "locked":
            text += "\n"+tr("修正与锁定点冲突，已保留原位。")
        if current_row.get("correction") == "invalid":
            text += "\n"+tr("修正无效，请检查回绑设置。")
        if key == "raw":
            text += "\n"+tr("原始偏移相对于绑定三角形插值点，包含绑定时的离面距离。")
        self.details.setPlainText(text)
        self.go.setEnabled(measure(data, self.measure_choice.currentData()) is not None)
        self.extreme.setEnabled(True)

    def locate(self):
        try:
            audit.locate(self.report, self.scrub.value(), self.stage.currentData(), self.measure_choice.currentData(),
                         obstacle=self.compare_choice.currentData())
        except Exception as exc:
            self.reset()
            self.status.setText(str(exc))
