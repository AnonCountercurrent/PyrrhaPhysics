"""Explicit per-version review. Reading a report never mounts or recomputes it."""
import csv
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import diagnostics, layer_result, layer_scene, scene
from .locate import Targets
from .widgets import button, description, row
from .i18n import tr


REPORT_ERRORS = layer_result.ERRORS + (csv.Error,AttributeError)


def select_component(shape,value):
    if value.edge_vertices:
        pair = [shape+".vtx[{}]".format(i) for i in value.edge_vertices]
        edges = cmds.polyListComponentConversion(*pair,fromVertex=True,toEdge=True,internal=True)
        if not edges or len(edges)!=1:
            raise ValueError(tr("网格拓扑已改变，请重新检查。"))
        cmds.select(edges[0],replace=True)
    else:
        cmds.select(shape+"."+value.component,replace=True)


class Report(QtWidgets.QDialog):
    def __init__(self, parent, controller, relative, label, pair=None):
        super().__init__(parent)
        self.controller = controller
        self.pair = pair
        self.path = scene.project()/relative
        if pair is None:
            cloth = scene.current()
            doc = scene.result_summary(self.path,cmds.ls(cloth,uuid=True)[0])
            self.versions = (doc,)
            self.relatives = (relative,)
            self.targets = (Targets(cloth,doc["fps"]),)
        else:
            doc = pair.doc
            first, second = pair.garments()
            self.versions = (doc, pair.peer)
            self.relatives = (relative, "cache/pyrrha/{}/result.json".format(pair.peer["jobId"]))
            self.targets = (Targets(first,doc["fps"],second), Targets(second,doc["fps"],first))
            cloth = first+" + "+second
        self.doc = doc
        self.startup = "initialization" in doc.get("physics", {})
        self.setWindowTitle(tr("Pyrrha · {} · {} 解算指标").format(cloth,label))
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        available = QtWidgets.QApplication.desktop().availableGeometry(parent)
        font = self.fontMetrics()
        width = min(max(720,font.horizontalAdvance("模")*54),int(.94*available.width()))
        self.resize(width,min(font.height()*35,int(.88*available.height())))
        self.first_layout = True
        layout = QtWidgets.QVBoxLayout(self)
        self.note = description(tr("正在读取该版本的任务记录…"))
        layout.addWidget(self.note)
        self.bounds = (doc["startFrame"], doc["endFrame"])
        self.range_row = QtWidgets.QWidget()
        tools = QtWidgets.QHBoxLayout(self.range_row)
        tools.setContentsMargins(0,0,0,0)
        self.first, self.last = QtWidgets.QSpinBox(), QtWidgets.QSpinBox()
        for field, initial in zip((self.first,self.last), self.bounds):
            field.setRange(*self.bounds)
            field.setValue(initial)
            field.setPrefix("F ")
        tools.addWidget(QtWidgets.QLabel(tr("统计帧段")))
        tools.addWidget(self.first)
        tools.addWidget(QtWidgets.QLabel("–"), 0, QtCore.Qt.AlignCenter)
        tools.addWidget(self.last)
        self.apply_range = button(tr("按选段统计"), self.measure)
        self.whole = button(tr("完整区间"), self.reset_range)
        tools.addWidget(self.apply_range)
        tools.addWidget(self.whole)
        self.range_row.setVisible(not self.startup and self.bounds[0] < self.bounds[1])
        layout.addWidget(self.range_row)
        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels([tr("对象 / 指标"),tr("值"),tr("帧")])
        self.table.setAlternatingRowColors(True)
        self.table.setUniformRowHeights(True)
        head = self.table.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(0,QtWidgets.QHeaderView.Stretch)
        for col in (1,2):
            head.setSectionResizeMode(col,QtWidgets.QHeaderView.ResizeToContents)
        layout.addWidget(self.table)
        self.jump = button(tr("跳到该帧"),lambda:self.act(True))
        self.pick = button(tr("定位对象"),lambda:self.act(False))
        layout.addLayout(row(self.jump,self.pick))
        self.hint = description()
        layout.addWidget(self.hint)
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.table.itemDoubleClicked.connect(lambda *_: self.act(True))
        self.values = []
        self.reader = None
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.measure()
        self.guard = QtCore.QTimer(self)
        self.guard.timeout.connect(self.update_actions)
        self.guard.start(400)
        self.update_actions()

    def reset_range(self):
        self.first.setValue(self.bounds[0])
        self.last.setValue(self.bounds[1])
        self.measure()

    def measure(self):
        self.timer.stop()
        if self.reader:
            self.reader.close()
        self.table.clear()
        self.values.clear()
        self.note.setToolTip("")
        self.update_actions()
        self.interval = (self.first.value(), self.last.value())
        if self.interval[0] > self.interval[1]:
            self.note.setText(tr("起始帧不能晚于结束帧。"))
            return
        self.note.setText(tr("正在读取该版本的任务记录…"))
        interval = None if self.interval == self.bounds else self.interval
        self.reader = diagnostics.report(self.path, self.doc, self.values, interval, self.pair)
        self.timer.start(1)

    def closeEvent(self,event):
        self.timer.stop()
        self.guard.stop()
        if self.reader:
            self.reader.close()
        super().closeEvent(event)

    def check_pair(self):
        if self.pair is None:
            return
        if (self.path != scene.project()/self.relatives[0] or
                layer_result.record(self.path,self.doc["clothId"]) != self.pair):
            raise ValueError(tr("工程或缓存已变化，请重新打开记录。"))

    def advance(self):
        try:
            done = object()
            if next(self.reader, done) is not done:
                return
            self.timer.stop()
            self.check_pair()
            self.populate()
        except REPORT_ERRORS as exc:
            self.timer.stop()
            self.note.setText(tr("指标文件缺失或不完整。请在任务目录检查对应记录。"))
            self.note.setToolTip(str(exc))

    def populate(self):
        self.note.setText(tr("按子步测量，余量已扣除双方厚度半径。软约束边缘可能出现较大偏差。")
                          if self.values else tr("此版本没有运动碰撞体或约束的子步记录。"))
        if self.startup:
            self.note.setText(tr("位移相对绑定帧。接触力取末次牛顿装配，非重力合力由动量变化估计。余量已扣除接触半径。"))
        if self.pair is not None:
            self.note.setText(tr("两件的驱动分开统计。点号属于各自的模拟网格。"))
        if self.interval != self.bounds:
            caption = tr("选段 F{}–{}（含端点）").format(*self.interval)
            self.note.setText(caption + "   " + (self.note.text() if self.values else
                              tr("该区间无子步记录。")))
        groups = {}
        for index,value in enumerate(self.values):
            uid = value.identity
            key = value.owner, uid
            target = self.targets[value.owner]
            if key not in groups:
                kind = {"follow":tr("动画跟随"),"grab":tr("抓取"),"pin":tr("固定"),"attach":tr("附着"),"goal":tr("目标形状"),
                        "surface":tr("表面附着"),"hold":tr("单向托举"),
                        "collider":tr("碰撞"),"startup":tr("起步指标")}.get(value.kind,value.kind)
                title = "{} · {}".format(kind,target.name(uid) or uid[:8])
                if self.pair is not None:
                    garment = target.name("")
                    name = layer_scene.label(garment) if garment else self.versions[value.owner]["clothId"][:8]
                    title = "{} · {}".format(name,title)
                group = QtWidgets.QTreeWidgetItem([title])
                group.setToolTip(0,title+"\n"+uid)
                self.table.addTopLevelItem(group)
                group.setExpanded(True)
                groups[key] = group
            item = QtWidgets.QTreeWidgetItem([value.label,value.value,diagnostics.short_number(value.frame)])
            for col in (1,2):
                item.setText(col,"  " + item.text(col) + "  ")
                item.setTextAlignment(col,int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter))
            item.setToolTip(0,value.label + ("\n"+value.component if value.component else ""))
            if value.label in (tr("折算静止面积"), tr("面积加权均方根峰值")):
                item.setToolTip(1,tr("按静止面给各角等分面积，乘绘制权重，排除固定点。面积不乘动画强度。"))
            elif value.label in (tr("切向位移 · 最大加权均方根"), tr("切向位移 · 单点最大值")):
                item.setToolTip(1,tr("相对当前时刻的绑定目标，沿支撑面的位移。不是累计路程。"))
            elif value.label == tr("自由侧离面 · 单点最大值"):
                item.setToolTip(1,tr("相对当前参考面向自由侧的距离。单向托举允许离开，不代表碰撞间距。"))
            item.setData(0,QtCore.Qt.UserRole,index)
            groups[key].addChild(item)
        if groups:
            if self.first_layout:
                # Reserve space for translated labels and formatted subframes.
                # Subsequent range changes respect a manual resize.
                self.first_layout = False
                font = self.table.fontMetrics()
                label = max(font.horizontalAdvance(v.label) for v in self.values)
                value = max(font.horizontalAdvance("  "+v.value+"  ") for v in self.values)
                frame = max(font.horizontalAdvance("  "+diagnostics.short_number(v.frame)+"  ") for v in self.values)
                padding = 2*self.table.indentation() + 6*font.height()
                available = QtWidgets.QApplication.desktop().availableGeometry(self)
                width = min(label+value+frame+padding,int(.94*available.width()))
                if width > self.width():
                    self.resize(width,self.height())
            self.table.setCurrentItem(next(iter(groups.values())).child(0))

    def selected(self):
        item = self.table.currentItem()
        index = item.data(0,QtCore.Qt.UserRole) if item else None
        return self.values[index] if index is not None else None

    def update_actions(self):
        value = self.selected()
        allowed = bool(value and self.controller.phase!="capture" and
                       self.targets[value.owner].resolve(value.identity))
        self.jump.setEnabled(allowed)
        self.pick.setEnabled(allowed)
        self.pick.setText(tr("定位网格元素") if value and value.indexed else tr("定位对象"))
        hint = ""
        if value and not allowed:
            hint = tr("当前对象、场景或采集状态不允许定位。请核实所选版本。")
        elif value:
            cache = scene.cache_for(self.targets[value.owner].name(""))
            attached = (cache and cmds.getAttr(cache+".enabled") and
                        cmds.getAttr(cache+".manifestPath") == self.relatives[value.owner])
            if not attached:
                hint = tr("此版本未在回放。跳帧只更改时间，不切换缓存。")
            elif cmds.getAttr(cache+".boundSubstepHash"):
                hint = tr("已挂载此版本。布料按记录的子步回放。")
            else:
                hint = tr("已挂载此版本。子帧指标来自求解过程，布料缓存只保存整帧。")
        self.hint.setText(hint)

    def act(self, jump):
        self.update_actions()
        if self.jump.isEnabled():
            value = self.selected()
            try:
                self.check_pair()
                target = self.targets[value.owner]
                if self.pair is not None:
                    self.pair.garments()
                if not jump and value.indexed:
                    snapshot = scene.validation_info(cmds.pyrValidate(cloth=target.name("")))
                    source = self.versions[value.owner]
                    if (snapshot["topologyHash"] != source["topologyHash"] or
                            snapshot["clothId"] != source["clothId"]):
                        raise RuntimeError(tr("网格拓扑已改变，请重新检查。"))
                    select_component(snapshot["result"],value)
                else:
                    target.act(value.identity, value.frame if jump else None)
            except layer_result.ERRORS as exc:
                self.hint.setText(str(exc))
