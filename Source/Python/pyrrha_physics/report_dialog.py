"""Explicit per-version review. Reading a report never mounts or recomputes it."""
import csv
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import diagnostics, scene
from .locate import Targets
from .widgets import button, description, row
from .i18n import tr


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
    def __init__(self, parent, controller, relative, label):
        super().__init__(parent)
        cloth = scene.current()
        path = scene.project()/relative
        doc = scene.result_summary(path,cmds.ls(cloth,uuid=True)[0])
        self.controller = controller
        self.relative = relative
        self.targets = Targets(cloth,doc["fps"])
        self.topology = doc["topologyHash"]
        self.startup = doc["schemaVersion"]==8
        self.setWindowTitle(tr("Pyrrha · {} · {} 解算指标").format(cloth,label))
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.resize(max(570,self.fontMetrics().horizontalAdvance("模")*41),self.fontMetrics().height()*26)
        layout = QtWidgets.QVBoxLayout(self)
        self.note = description(tr("正在读取该版本的任务记录…"))
        layout.addWidget(self.note)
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
        self.reader = diagnostics.report(path,doc,self.values)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.timer.start(1)
        self.guard = QtCore.QTimer(self)
        self.guard.timeout.connect(self.update_actions)
        self.guard.start(400)
        self.update_actions()

    def closeEvent(self,event):
        self.timer.stop()
        self.guard.stop()
        self.reader.close()
        super().closeEvent(event)

    def advance(self):
        try:
            next(self.reader)
        except StopIteration:
            self.timer.stop()
            self.populate()
        except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError,csv.Error,AttributeError) as exc:
            self.timer.stop()
            self.note.setText(tr("指标文件缺失或不完整。请在任务目录检查对应记录。"))
            self.note.setToolTip(str(exc))

    def populate(self):
        self.note.setText(tr("按子步测量，余量已扣除双方厚度半径。软约束边缘可能出现较大偏差。")
                          if self.values else tr("此版本没有运动碰撞体或约束的子步记录。"))
        if self.startup:
            self.note.setText(tr("位移相对绑定帧。接触力取末次牛顿装配，非重力合力由动量变化估计。余量已扣除接触半径。"))
        groups = {}
        for index,value in enumerate(self.values):
            uid = value.identity
            if uid not in groups:
                kind = {"follow":tr("动画跟随"),"grab":tr("抓取"),"pin":tr("固定"),"attach":tr("附着"),"goal":tr("目标形状"),
                        "surface":tr("表面附着"),"collider":tr("碰撞"),"startup":tr("起步指标")}.get(value.kind,value.kind)
                title = "{} · {}".format(kind,self.targets.name(uid) or uid[:8])
                group = QtWidgets.QTreeWidgetItem([title])
                group.setToolTip(0,uid)
                self.table.addTopLevelItem(group)
                group.setExpanded(True)
                groups[uid] = group
            item = QtWidgets.QTreeWidgetItem([value.label,value.value,diagnostics.short_number(value.frame)])
            for col in (1,2):
                item.setText(col,"  " + item.text(col) + "  ")
                item.setTextAlignment(col,int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter))
            item.setData(0,QtCore.Qt.UserRole,index)
            groups[uid].addChild(item)
        if groups:
            self.table.setCurrentItem(next(iter(groups.values())).child(0))

    def selected(self):
        item = self.table.currentItem()
        index = item.data(0,QtCore.Qt.UserRole) if item else None
        return self.values[index] if index is not None else None

    def update_actions(self):
        value = self.selected()
        allowed = bool(value and self.controller.phase!="capture" and
                       self.targets.resolve(value.identity))
        self.jump.setEnabled(allowed)
        self.pick.setEnabled(allowed)
        self.pick.setText(tr("定位网格元素") if value and value.indexed else tr("定位对象"))
        hint = ""
        if value and not allowed:
            hint = tr("当前对象、场景或采集状态不允许定位。请核实所选版本。")
        elif value:
            cache = scene.cache_for(scene.current())
            attached = (cache and cmds.getAttr(cache+".enabled") and
                        cmds.getAttr(cache+".manifestPath") == self.relative)
            hint = (tr("已挂载此版本。子帧指标来自求解过程，布料缓存只保存整帧。") if attached else
                    tr("此版本未在回放。跳帧只更改时间，不切换缓存。"))
        self.hint.setText(hint)

    def act(self, jump):
        self.update_actions()
        if self.jump.isEnabled():
            value = self.selected()
            try:
                if not jump and value.indexed:
                    snapshot = scene.validate()
                    if snapshot["topologyHash"]!=self.topology:
                        raise RuntimeError(tr("网格拓扑已改变，请重新检查。"))
                    select_component(snapshot["result"],value)
                else:
                    self.targets.act(value.identity, value.frame if jump else None)
            except (RuntimeError,ValueError) as exc:
                self.hint.setText(str(exc))
