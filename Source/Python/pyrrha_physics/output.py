"""Output page for one mounted simulation or its bound display mesh."""
import os
from pathlib import Path

from maya import cmds
from PySide2 import QtCore,QtWidgets

from . import delivery,scene,wrap_scene
from .appearance import role
from .diagnostics import single_line
from .environment import identity
from .pose_page import PosePage
from .widgets import ButtonRow, ModeTabs, button, combo, description, fields, row
from .i18n import tr


def frame_number():
    field = QtWidgets.QSpinBox()
    field.setRange(-2147483648,2147483647)
    field.setKeyboardTracking(False)
    field.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Fixed)
    field.setMinimumWidth(48)
    return field


def label(mesh):
    return (wrap_scene.parent(mesh) or tr("缺失")).rsplit("|",1)[-1]


def bold(text):
    widget = description(text)
    font = widget.font()
    font.setBold(True)
    widget.setFont(font)
    return widget


def hint(error):
    text = str(error)
    for key,message in (
            ("frame rate",tr("请将 Maya 帧率设为缓存帧率。")),
            ("within the mounted",tr("帧段须在缓存内，起始帧不能晚于结束帧。")),
            ("Wrap unavailable",tr("请在回绑页核对目标、启用状态和间隔。")),
            ("unavailable",tr("请在缓存页重新挂载可用版本。")),
            ("UV set",tr("目标缺少所选 UV，请重选 UV 集。")),
            ("Insufficient space",tr("工程所在磁盘空间不足，请缩短帧段或清理空间。"))):
        if key in text:
            return message
    return single_line(text)


def choices(cloth,cache):
    if not cloth or not cache:
        return ()
    shapes = [(cloth,wrap_scene.display(cache),None)]
    for node in wrap_scene.bindings(cloth):
        shapes.append((node,wrap_scene.display(node),cmds.getAttr(node+".contactMode")))
    modes = {n:mode for n, shape, mode in shapes}
    from . import shape_hold
    for node in sorted(cmds.ls(type="pyrShapeHold") or []):
        try:
            if not cmds.getAttr(node+".approval"):
                continue
            source = shape_hold.source_node(node)
            if source in modes:
                shapes.append((node,shape_hold.result(node),modes[source]))
        except (RuntimeError, ValueError, TypeError, KeyError):
            continue
    return tuple((node,identity(node),shape,identity(shape),mode) for node,shape,mode in shapes)


def caption(node,mode):
    if cmds.objExists(node) and cmds.nodeType(node)=="pyrShapeHold":
        return tr("停姿修型") + " · " + node
    return tr("解算网格" if mode is None else "回绑")


class Output(QtWidgets.QWidget):
    def __init__(self,controller,versions,open_cache):
        super().__init__()
        self.controller = controller
        self.versions = versions
        self.request = self.key = self.doc = None
        self.options = ()
        self.mode = ModeTabs("变形序列", "姿势烘焙")
        self.poses = PosePage(controller)
        if controller.baking or controller.fitting or controller.clipping:
            self.mode.setCurrentIndex(1)
        self.form = QtWidgets.QWidget()
        self.source = bold("")
        self.fresh = description()
        self.fresh.setToolTip("以已挂载的结果为准。核对输入只比较求解参数和采集数据。")
        self.cache = button("前往缓存",open_cache)
        self.target = combo()
        self.target.currentIndexChanged.connect(self.changed_target)
        self.start = frame_number()
        self.end = frame_number()
        self.full = button("全段",self.use_full)
        self.space = combo()
        self.space.addItem("世界空间","world")
        self.space.addItem("物体空间","object")
        self.space.setToolTip("世界空间直接写入点。物体空间另存父级世界变换，只应用一次。")
        self.uv = combo()
        self.bind = QtWidgets.QCheckBox("另存绑定输入")
        self.bind.setChecked(True)
        self.bind.setToolTip("当前场景在绑定帧的输入动画。与运动分开保存。")
        self.abc = QtWidgets.QCheckBox("同时生成 Alembic")
        self.abc.setChecked(True)
        self.abc.setToolTip("序列位置使用双精度，单位为 m。Alembic 单位为 cm，另启独立 Maya 回读。")
        self.unchecked = QtWidgets.QCheckBox("允许未检查间隔")
        self.unchecked.setToolTip("允许导出尚未做间隔检查的回绑。已检查但未通过的回绑仍会停止。")
        self.unchecked.hide()
        self.note = description()
        self.note.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Preferred)
        self.note.hide()
        self.check = button("检查输出",self.preview)
        self.go = role(button("确认输出",self.submit), "primary")
        self.go.setEnabled(False)
        self.recent = bold("")
        self.audit = button("逐点回读最近序列…", self.verify_sequence)
        self.audit_dialog = None
        self.open_sequence = button("序列目录",lambda:self.open(False))
        self.open_abc = button("Alembic 目录",lambda:self.open(True))
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.mode)
        layout.addWidget(self.mode.picker)
        layout.addWidget(self.source)
        self.cache_row = row(self.fresh, self.cache)
        layout.addLayout(self.cache_row)
        layout.addWidget(self.form)
        layout.addWidget(self.poses)
        form = QtWidgets.QVBoxLayout(self.form)
        form.setContentsMargins(0,0,0,0)
        form.addWidget(self.target)
        for choice in (self.uv,self.space,self.target):
            choice.setMinimumContentsLength(4)
        self.full.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        interval = row(self.start,QtWidgets.QLabel("至"),self.end,self.full)
        interval.setSpacing(4)
        interval.setStretch(0,1)
        interval.setStretch(2,1)
        form.addLayout(interval)
        form.addLayout(fields(self, ("坐标", self.space), ("UV", self.uv)))
        form.addWidget(self.bind)
        form.addWidget(self.abc)
        form.addWidget(self.unchecked)
        form.addWidget(self.note)
        form.addLayout(ButtonRow(self.check,self.go))
        layout.addWidget(self.recent)
        layout.addWidget(self.audit)
        self.links = row(self.open_sequence,self.open_abc)
        self.links.setDirection(QtWidgets.QBoxLayout.TopToBottom)
        layout.addLayout(self.links)
        layout.addStretch(1)
        for widget in (self.uv,self.space):
            widget.currentIndexChanged.connect(self.clear)
        for widget in (self.start,self.end):
            widget.valueChanged.connect(self.clear)
        for widget in (self.abc,self.bind,self.unchecked):
            widget.toggled.connect(self.clear)
        self.mode.currentChanged.connect(self.switch)
        self.poses.setVisible(self.mode.currentIndex()==1)
        self.form.setVisible(False)
        self.result_changed()

    def fit_layout(self, width):
        self.poses.fit_layout(width)
        self.mode.arrange(width)
        needed = self.cache.minimumSizeHint().width() + self.fontMetrics().horizontalAdvance(tr("输入待核对")) + 18
        self.cache_row.setDirection(QtWidgets.QBoxLayout.TopToBottom if width < needed else
                                    QtWidgets.QBoxLayout.LeftToRight)

    def translate_controls(self):
        self.mode.set_titles(tr("变形序列"), tr("姿势烘焙"))
        for index, (node, _, mesh, _, mode) in enumerate(self.options):
            self.target.setItemText(index, caption(node,mode) + " · " + label(mesh))
        if self.uv.count():
            self.uv.setItemText(0, tr("当前 UV 集"))
        self.poses.translate_controls()

    def switch(self, mode):
        self.clear()
        self.poses.setVisible(mode==1)
        self.form.setVisible(bool(mode==0 and self.doc))
        self.refresh()
        self.result_changed()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        needed = self.open_sequence.minimumSizeHint().width()+self.open_abc.minimumSizeHint().width()+12
        vertical = event.size().width()<needed
        self.links.setDirection(QtWidgets.QBoxLayout.TopToBottom if vertical else QtWidgets.QBoxLayout.LeftToRight)

    def use_full(self):
        if self.doc:
            self.start.setValue(self.doc["startFrame"])
            self.end.setValue(self.doc["endFrame"])

    def chosen(self):
        index = self.target.currentIndex()
        return self.options[index] if 0<=index<len(self.options) else None

    def choose(self,node):
        pos = self.target.findData(identity(node))
        if pos>=0:
            self.target.setCurrentIndex(pos)
        else:
            self.clear()
            self.notice(tr("找不到原目标。请核对衣件和回绑关系。"))

    def changed_target(self,*_):
        self.clear()
        self.unchecked.setChecked(False)
        item = self.chosen()
        self.unchecked.setVisible(bool(item and item[4]==0))
        self.uv.clear()
        self.uv.addItem(tr("当前 UV 集"),None)
        if item:
            node,_,mesh,_,mode = item
            self.target.setToolTip(node+"\n"+(mesh or tr("请修复网格连接。")))
            if mesh:
                for name in cmds.polyUVSet(mesh,query=True,allUVSets=True) or []:
                    self.uv.addItem(name,name)
        self.buttons()

    def notice(self,text,detail=""):
        self.note.setText(text)
        self.note.setToolTip(detail)
        self.note.setVisible(bool(text))

    def clear(self,*_):
        if self.request:
            self.destroyed.disconnect(self.request.close)
            self.request.close()
            self.request = None
        self.go.setEnabled(False)
        self.notice("")

    def buttons(self):
        idle = not self.controller.active
        self.form.setEnabled(idle)
        self.cache.setEnabled(self.controller.phase!="capture")
        self.check.setEnabled(bool(self.doc and self.chosen() and self.chosen()[2]))
        self.go.setEnabled(bool(idle and self.request))

    def restore_options(self):
        out = self.controller.delivery
        if not self.doc or not out.same_scene():
            return
        info = out.export.info
        if self.doc["jobId"]!=info["source"]["jobId"] or self.doc["clothId"]!=info["source"]["clothId"]:
            return
        index = next((i for i,o in enumerate(self.options) if o[3]==info["target"]["resultId"]),None)
        if index is None:
            return
        self.target.setCurrentIndex(index)
        self.start.setValue(info["startFrame"])
        self.end.setValue(info["endFrame"])
        self.abc.setChecked(out.alembic)
        self.bind.setChecked(info["includeBindPose"])
        self.space.setCurrentIndex(self.space.findData(info["space"]))
        self.uv.setCurrentIndex(max(0,self.uv.findData(info["mesh"]["uvSet"])))

    def refresh(self):
        if self.controller.phase=="capture":
            return
        cloth = scene.current()
        cache = scene.cache_for(cloth)
        path = cmds.getAttr(cache+".manifestPath") if cache else ""
        enabled = bool(path and cmds.getAttr(cache+".enabled"))
        items = choices(cloth,cache)
        key = (scene.project(),cmds.file(query=True,sceneName=True),path,enabled,
               identity(cache),items)
        if key!=self.key:
            old = self.key
            selected = self.target.currentData()
            self.clear()
            self.key = key
            self.options = items
            self.target.blockSignals(True)
            self.target.clear()
            for node,uid,mesh,_,mode in items:
                self.target.addItem(caption(node,mode) + " · " + label(mesh),uid)
            self.target.setCurrentIndex(max(0,self.target.findData(selected)))
            self.target.blockSignals(False)
            self.doc = None
            if enabled:
                try:
                    local = Path(path)
                    if local.is_absolute() or ".." in local.parts:
                        raise ValueError(tr("请重新挂载当前工程中的缓存。"))
                    self.doc = scene.result_summary(scene.project()/local,identity(cloth))
                except (OSError,TypeError,KeyError,ValueError) as exc:
                    self.source.setToolTip(str(exc))
            if self.doc and (not old or old[:5]!=key[:5]):
                self.use_full()
            self.changed_target()
            if not old:
                self.restore_options()
            self.result_changed()
        self.form.setVisible(bool(self.doc and self.mode.currentIndex()==0))
        if self.mode.currentIndex()==1:
            self.poses.refresh(cloth,cache,self.doc)
        if self.doc:
            doc = self.doc
            tag = self.versions.labels.get(path,doc["jobId"][:8])
            mode = tr("诊断数据") if doc["backend"]=="diagnostic.offset" else tr("布料解算")
            self.source.setText(tr("{} · {} · {} – {} 帧\n{:g} fps · {:,} 点").format(
                tag,mode,doc["startFrame"],doc["endFrame"],doc["fps"],doc["vertexCount"]))
            self.source.setToolTip(cloth+"\n"+path)
            stamp = self.versions.fingerprint if self.versions.checked_backend==doc["backend"] else None
            self.fresh.setText((tr("输入已核对") if stamp==doc["inputHash"] else tr("输入已过期")) if stamp else tr("输入待核对"))
        else:
            self.source.setText(tr("请先选择一件布料。") if not cloth else
                                (tr("请挂载完整的缓存。") if not path or enabled else tr("请在缓存页切到缓存回放。")))
            self.fresh.setText(tr("未选用缓存"))
        if self.request and not self.request.current():
            self.clear()
            self.notice(tr("场景有变动，请重新检查输出。"))
        self.buttons()

    def settings(self):
        return dict(start=self.start.value(),end=self.end.value(),
                    uv_set=self.uv.currentData(),space=self.space.currentData(),
                    include_bind_pose=self.bind.isChecked(),allow_unchecked=self.unchecked.isChecked())

    def preview(self):
        self.clear()
        try:
            key = self.key
            self.refresh()
            if key!=self.key or self.controller.active or not self.doc or not self.chosen():
                raise RuntimeError(tr("目标或版本已变，请核对后重试。"))
            node,_,mesh,_,mode = self.chosen()
            self.request = delivery.Request(node,self.abc.isChecked(),**self.settings())
            self.destroyed.connect(self.request.close)
            info = self.request.info
            target = info["mesh"]
            uv = target["uvSet"] if target["uvCount"] else tr("无 UV")
            if target["uvCount"] and target["missingUvCorners"]:
                uv += tr("（部分缺失）")
            lines = [
                tr("{} → {} · {:,} 点").format(node,label(mesh),target["vertexCount"]),
                "{} – {} · {} · {}".format(info["startFrame"],info["endFrame"],uv,self.space.currentText())]
            pose = info["target"].get("shapeHold")
            if pose:
                lines.append(tr("停姿修型 · {} 点 · 逐帧复核").format(pose["active"]))
                if not pose["comparisons"]:
                    lines.append(tr("修型未查外部接触"))
            if info["includeBindPose"]:
                lines.append(tr("另存第 {} 帧输入").format(info["bindFrame"]))
            if mode==0:
                lines.append(tr("未检查回绑间隔"))
            elif mode is not None:
                lines.append(tr("输出时逐帧核对回绑间隔"))
            size = (target["bytes"]+info["sampleBytes"]*info["sampleCount"])/1048576
            amount = "{:.2f} MiB".format(size) if size>=0.01 else "{:.1f} KiB".format(size*1024)
            lines.append(tr("序列数据 ")+amount + (" + Alembic" if self.request.alembic else ""))
            self.notice("\n".join(lines),mesh+"\n"+info["source"]["jobId"])
            self.buttons()
        except (RuntimeError,OSError,ValueError,TypeError,KeyError) as exc:
            self.clear()
            self.notice(hint(exc),str(exc))

    def submit(self):
        request = self.request
        try:
            if not request or self.chosen()[0]!=request.node or not request.current():
                raise RuntimeError(tr("目标或动画已变，请重新检查输出。"))
            self.controller.start_export(request)
            self.clear()
        except (RuntimeError,OSError,ValueError,TypeError,KeyError) as exc:
            self.clear()
            self.notice(hint(exc),str(exc))

    def result_changed(self):
        out = self.controller.delivery
        visible = self.mode.currentIndex()==0
        if not visible:
            self.poses.result_changed()
        available = bool(visible and out.sequence)
        self.open_sequence.setVisible(available)
        self.open_abc.setVisible(bool(visible and out.package))
        self.recent.setVisible(available)
        self.audit.setVisible(available)
        self.audit.setEnabled(available and out.same_scene())
        if available:
            info = out.export.info
            label = tr("最近输出") if out.same_scene() else tr("其他场景的输出")
            text = tr("{} · {}\n{} – {} 帧 · {:,} 点").format(
                label,out.mesh.rsplit("|",2)[-2],info["startFrame"],info["endFrame"],info["mesh"]["vertexCount"])
            if out.receipt:
                text += tr("\n回读最大误差 {:.6g} mm").format(out.receipt["worldErrorMm"])
                if "gapLowerMm" in out.receipt:
                    text += tr("\n间隔下界 {:.6f} mm").format(out.receipt["gapLowerMm"])
                if out.receipt["changedTriangles"]:
                    text += tr("\n{} 帧重新三角化").format(out.receipt["changedTriangles"])
            self.recent.setText(text)
            self.recent.setToolTip(str(out.sequence))
            self.open_sequence.setToolTip(str(out.sequence.parent))
            self.open_abc.setToolTip(str(out.package or ""))
        self.buttons()

    def verify_sequence(self):
        from .fidelity_dialog import FidelityDialog
        out = self.controller.delivery
        if not (out.sequence and out.same_scene()):
            return
        if not self.audit_dialog:
            self.audit_dialog = FidelityDialog(self)
            self.audit_dialog.destroyed.connect(self.audit_closed)
        self.audit_dialog.show()
        self.audit_dialog.raise_()
        info = out.export.info
        self.audit_dialog.verify(out.sequence,(info["startFrame"],info["endFrame"]))

    def audit_closed(self):
        self.audit_dialog = None

    def open(self,abc):
        out = self.controller.delivery
        path = out.package if abc else (out.sequence.parent if out.sequence else None)
        try:
            if not path or not path.is_dir():
                raise OSError(tr("找不到最近输出，请检查工程位置。"))
            os.startfile(str(path))
        except OSError as exc:
            self.recent.setText(tr("无法打开输出目录，请检查文件位置。"))
            self.recent.setToolTip(str(exc))
