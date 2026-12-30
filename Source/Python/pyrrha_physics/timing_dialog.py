"""Inspect one finished version. The optional logs are independent of cache playback."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import layer_result, layer_scene, scene, timing
from .i18n import tr
from .subframes import frame_at
from .locate import Targets
from .widgets import button, description, row


def duration(value):
    return "{:.3f} s".format(value) if value >= 1.0 else "{:.2f} ms".format(value*1000)


class TimingDialog(QtWidgets.QDialog):
    def __init__(self, parent, controller, relative, label):
        path = scene.project()/relative
        cloth = scene.current()
        doc, joint = scene.summary_entry(path, layer_scene.uid(cloth))
        data, host = timing.read(path, doc, joint)
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("Pyrrha · {} · {} 任务耗时").format(cloth, label))
        self.resize(max(590, self.fontMetrics().horizontalAdvance("M")*46), self.fontMetrics().height()*40)
        self.relative = relative
        self.controller = controller
        self.targets = Targets(cloth, doc["fps"])
        self.doc, self.joint, self.data = doc, joint, data
        self.step_time = frame_at(doc["startFrame"], data["slowestStep"], data["substeps"])
        seconds = data["seconds"]
        layout = QtWidgets.QVBoxLayout(self)
        title = []
        if host:
            title.append(tr("提交到完成 {}").format(duration(host["total"])))
        title.append("Worker " + duration(seconds["worker"]))
        title.append(tr("每帧推进 P95 {}").format(duration(seconds["frameP95"])))
        layout.addWidget(description("   ·   ".join(title)))
        sub = tr("{} 帧 · {} 子步 · {} 点 · {} 个三角面").format(
            data["frames"], data["substeps"], data["vertices"], data["triangles"])
        sub += " · " + tr("{} 个碰撞体，共 {} 个碰撞三角面").format(
            data["colliders"], data["colliderTriangles"])
        method = "MAS" if data["preconditioner"] == "mas" else tr("对角预条件")
        prediction = tr("速度预测开") if data["velocityPrediction"] else tr("速度预测关")
        method += " · " + prediction + " · " + tr("速度容差 {}").format(data["velocityTolerance"])
        layout.addWidget(description("\n".join((data["device"], sub, method))))
        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels([tr("阶段或指标"), tr("值"), tr("帧")])
        self.table.setAlternatingRowColors(True)
        self.table.setUniformRowHeights(True)
        header = self.table.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(self.fontMetrics().horizontalAdvance("00000000"))
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for i in (1, 2):
            header.setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeToContents)
        layout.addWidget(self.table, 1)

        def entry(parent, title, value="", frame=None):
            item = QtWidgets.QTreeWidgetItem(parent, [title, value, "" if frame is None
                                                      else ("  F{:.6f}".format(frame).rstrip("0").rstrip(".") + "  ")])
            item.setToolTip(0, title)
            item.setTextAlignment(1, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            item.setTextAlignment(2, QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter)
            return item

        def timings(parent, rows, values=seconds):
            for key, title in rows:
                if key in values:
                    entry(parent, title, duration(values[key]))

        slow = entry(self.table, tr("最慢区间"))
        entry(slow, tr("整帧推进"), duration(seconds["framePeak"]), data["slowestFrame"])
        entry(slow, tr("单个子步推进"), duration(seconds["stepPeak"]), self.step_time)
        self.peak = None
        if "peakNewtonStep" in data:
            self.peak_time = frame_at(doc["startFrame"], data["peakNewtonStep"], data["substeps"])
            entry(slow, tr("牛顿迭代峰值 / 上限"),
                  "{} / {}".format(data["peakNewtonIterations"],data["maximumIterations"]), self.peak_time)
            self.peak = button(tr("到迭代最多的子步"), lambda:self.jump(self.peak_time))
        if host:
            maya = entry(self.table, "Maya", duration(host["total"]))
            timings(maya, [
                ("prepare", tr("准备与起始检查")),
                ("capture", tr("输入采集")),
                ("verify", tr("第二遍核对")),
                ("launch", tr("启动进程")),
                ("process", tr("等待进程退出")),
                ("accept", tr("接收与核验"))], host)
        worker = entry(self.table, "Worker", duration(seconds["worker"]))
        timings(worker, [
            ("input", tr("读取与校验输入")),
            ("backend", tr("后端检测")),
            ("solve", tr("求解与输出")),
            ("publish", tr("复核与发布"))])
        detail = entry(self.table, tr("求解明细"), duration(seconds["solve"]))
        timings(detail, [
            ("preflight", tr("起始检查")),
            ("setup", tr("构建与初始化")),
            ("worldInit", tr("其中的场景初始化")),
            ("advance", tr("推进合计")),
            ("submit", tr("其中的推进调用")),
            ("sync", tr("其中的同步")),
            ("retrieve", tr("其中的取回")),
            ("readback", tr("整理回读数据")),
            ("contact", tr("碰撞核验")),
            ("drive", tr("驱动测量")),
            ("pin", tr("固定点与统计")),
            ("output", tr("输出回调")),
            ("wait", tr("等待前一步核验"))])
        if joint:
            layers = entry(self.table, tr("联合输出明细"))
            timings(layers, [
                ("layerPrepare", tr("拆分与几何更新")),
                ("layerDistance", tr("层间测距")),
                ("layerProbe", tr("入口截面")),
                ("layerWrite", tr("写入两件缓存"))])
            entry(layers, tr("已检查样本"), str(data["layerSamples"]))
        counts = entry(self.table, tr("迭代与核验"))
        for key, title in (("newton", tr("牛顿迭代")),
                           ("linearIterations", tr("线性迭代")),
                           ("lineSearchTrials", tr("线搜索试次")),
                           ("overlapSteps", tr("并行核验子步")),
                           ("peakActiveChannels", tr("同时生效的驱动峰值"))):
            entry(counts, title, "{:,}".format(data[key]))
        self.table.expandAll()
        self.note = description(tr("明细可能并行或相互包含，不能直接相加。帧号表示推进结束时刻。跳帧只改变时间，不挂载版本。"))
        layout.addWidget(self.note)
        self.frame = button(tr("到最慢帧"), lambda: self.jump(data["slowestFrame"]))
        self.step = button(tr("到最慢子步"), lambda: self.jump(self.step_time))
        layout.addLayout(row(self.frame, self.step, self.peak) if self.peak else row(self.frame, self.step))

    def jump(self, value):
        try:
            if self.controller.active or not self.targets.current():
                raise ValueError()
            doc, joint = scene.summary_entry(scene.project()/self.relative, self.doc["clothId"])
            if doc != self.doc or joint != self.joint:
                raise ValueError()
            cmds.currentTime(value)
        except layer_result.ERRORS:
            self.note.setText(tr("场景、版本或帧率已改变，或任务仍在运行。请重新打开耗时记录。"))
