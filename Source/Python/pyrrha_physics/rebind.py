"""Show the effect of changing a single constraint's stored world positions."""
import json
import math

from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import paint, scene
from .appearance import gap, role
from .widgets import button, description, row
from .i18n import tr


def channel(panel):
    node = panel.node
    if not node or node==panel.cloth or not panel.isEnabled() or paint.current():
        raise RuntimeError(tr("请退出绘制并选中要检查的约束。"))
    if (cmds.ls(node,uuid=True) or [])!=[panel.channel_id]:
        raise RuntimeError(tr("约束已经变化，请重新选择。"))
    return node


def locate(panel):
    node = channel(panel)
    frame = cmds.getAttr(node+".bindFrame")
    if not math.isfinite(frame):
        raise RuntimeError(tr("绑定帧无效，请检查约束。"))
    cmds.currentTime(frame)
    panel.message(tr("已到第 {:g} 帧。请核对当前布面和缓存版本，再检查绑定。").format(frame))


def summary(data):
    if data["source"]=="input":
        return tr("输入动画 · 使用当前帧显示的输入布面")
    sample = data["sampleFrame"]
    if "blend" in data:
        sample = str(sample) + tr(" → {}（线性插值 {:.2%}）").format(
            data["nextFrame"], data["blend"])
    count = data["cacheSubsteps"]
    source = tr("缓存 {} · 采样帧 {} · {}").format(data["job"][:12],sample,
                tr("缓存 {} 子步").format(count) if count else tr("诊断缓存"))
    if count:
        source += tr(" · 场景 {} 子步").format(data["sceneSubsteps"])
        if count!=data["sceneSubsteps"]:
            source += tr("（不同）")
    return source


def message(data):
    if not data["editable"]:
        return tr("此约束只读。请检查引用、节点锁或绑定位置属性锁。")
    if not data["weighted"]["count"]:
        return tr("权重全为零。请先为需要约束的顶点设置权重。")
    if not data["changed"]:
        return tr("已存布点与当前布面一致，无需更新。")
    if not cmds.undoInfo(q=True,state=True):
        return tr("Maya 撤销已关闭。请开启撤销再更新。")
    return ""


def mm(value):
    if 0 < value < .0005:
        return "<0.001"
    return "{:.3f}".format(value)


def cells(data):
    for key,label in (("weighted",tr("有权重")),("full",tr("满权重")),("all",tr("整件布料")),
                      ("currentTargets",tr("当前目标")),("proposedTargets",tr("更新后目标"))):
        item = data[key]
        if item["count"]:
            yield label,str(item["count"]),mm(item["rmsMm"]),mm(item["maxMm"]),str(item["vertex"])
        else:
            yield label,"0","—","—","—"


def explanation(data):
    out = [tr("前三行比较保存的世界位置与当前布面。后两行比较有权重点的驱动目标与布面，未乘动画强度。"
           "整件布料按等权计算，其他行按顶点权重计算。")]
    if data["kind"] == "hold":
        out.append(tr("单向托举的后两行仅统计沿局部 +Y 需要补足的高度。"))
    if data["kind"]!="pin" and data["proposedTargets"].get("maxMm",0)>.001:
        out.append(tr("更新后目标仍有偏移。请检查绑定帧的控制器动画。若需重设目标偏移，请单独拾取目标。"))
    if data["weighted"].get("maxMm")==0 and data["changed"]:
        out.append(tr("本次只有零权重点会改变，将影响以后为这些点增加权重的结果。"))
    out.append(tr("更新将替换此约束的全部 {} 个布点。保留目标偏移矩阵、权重和动画，不替换缓存。"
               "褶皱和接触可能变化，请另算一版比较。").format(data["vertices"]))
    return "\n\n".join(out)


class BindingDialog(QtWidgets.QDialog):
    def __init__(self, panel, node, data):
        super().__init__(panel)
        self.setWindowTitle(tr("Pyrrha · 检查绑定位置"))
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.panel, self.node, self.data = panel,node,data
        self.scene = cmds.file(q=True,sn=True)
        self.project = scene.project()
        layout = QtWidgets.QVBoxLayout(self)
        header = description(tr("{} · 绑定帧 {:g}").format(node,data["bindFrame"]))
        role(header, "section")
        header.setToolTip(node)
        layout.addWidget(header)
        self.source = description(summary(data))
        self.source.setToolTip(data.get("job",""))
        layout.addWidget(self.source)
        self.table = table = QtWidgets.QTableWidget(5,5)
        layout.addWidget(table)
        table.setHorizontalHeaderLabels([tr("范围"),tr("点数"),"RMS (mm)",tr("最大 (mm)"),tr("峰值点号")])
        table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.verticalHeader().hide()
        table.setAlternatingRowColors(True)
        for i,values in enumerate(cells(data)):
            for j,value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(value)
                if j:
                    item.setTextAlignment(QtCore.Qt.AlignVCenter|QtCore.Qt.AlignRight)
                table.setItem(i,j,item)
        table.ensurePolished()
        table.resizeColumnsToContents()
        table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        table.horizontalHeader().setMinimumSectionSize(max(76,self.fontMetrics().horizontalAdvance(tr("更新后目标"))+14))
        # All five rows are single lines. Reserve their space even when the warning expands.
        line = table.fontMetrics().height() + 2 * gap(table)
        table.verticalHeader().setMinimumSectionSize(line)
        table.verticalHeader().setDefaultSectionSize(line)
        extra = table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
        table.setFixedHeight(extra + table.verticalHeader().length())
        info = QtWidgets.QScrollArea()
        info.setFrameShape(QtWidgets.QFrame.NoFrame)
        info.setWidgetResizable(True)
        info.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        copy = description(explanation(data))
        copy.setAlignment(QtCore.Qt.AlignLeft|QtCore.Qt.AlignTop)
        info.setWidget(copy)
        info.setMinimumHeight(self.fontMetrics().height()*4)
        layout.addWidget(info,1)
        warning = message(data)
        self.status = description(warning)
        self.status.setVisible(bool(warning))
        layout.addWidget(self.status)
        self.cancel = button(tr("关闭"),self.reject)
        self.apply = button(tr("确认更新布点"),self.confirm)
        self.apply.setEnabled(not warning)
        self.apply.setAutoDefault(False)
        self.cancel.setDefault(True)
        layout.addLayout(row(self.cancel,self.apply))
        available = QtWidgets.QApplication.desktop().availableGeometry(self)
        width = max(555,self.fontMetrics().horizontalAdvance("M")*36,table.horizontalHeader().length()+60)
        self.resize(min(width,int(.95*available.width())),
                    min(self.fontMetrics().height()*21+114,int(.88*available.height())))

    def confirm(self):
        self.apply.setEnabled(False)
        try:
            if (channel(self.panel)!=self.node or self.data["constraint"]!=self.panel.channel_id or
                    self.scene!=cmds.file(q=True,sn=True) or self.project!=scene.project()):
                raise RuntimeError(tr("场景、工程或约束已有变化。"))
            reason = message(self.data)
            if reason:
                raise RuntimeError(reason)
            cmds.pyrRebindConstraint(constraint=self.node,confirm=self.data["token"])
        except RuntimeError as exc:
            self.status.setText(tr("未更新。请关闭窗口并重新检查。\n")+scene.guidance(str(exc)))
            self.status.show()
            return
        self.panel.message(tr("已更新 {} 的绑定布点，可撤销。旧缓存保留，请另算一版。").format(self.node))
        self.accept()


def inspect(panel):
    node = channel(panel)
    frame = cmds.getAttr(node+".bindFrame")
    if not abs(frame-cmds.currentTime(q=True))<1.e-7:
        raise RuntimeError(tr("请先点「到绑定帧」回到第 {:g} 帧，核对显示布面。").format(frame))
    data = json.loads(cmds.pyrRebindConstraint(constraint=node))
    window = BindingDialog(panel,node,data)
    window.setWindowModality(QtCore.Qt.ApplicationModal)
    window.show()
    panel.preview = window
