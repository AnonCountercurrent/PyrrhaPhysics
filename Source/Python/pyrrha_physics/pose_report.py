"""Read-only summaries and per-frame measurements of an inspected pose set."""
import os

from PySide2 import QtCore, QtWidgets

from .diagnostics import single_line
from .widgets import button, description, row
from .i18n import tr


def hint(reason):
    raw = single_line(reason)
    message = raw.lower()
    for keys, text in (
            (("overlapping receiver uv",), tr("请拆开重叠的 UV，再检查目标。")),
            (("uv",), tr("请检查所选 UV 的面角、退化和范围，使用单块 0–1 UV。")),
            (("singular", "basis", "tangent", "normal"), tr("请检查硬边、切线和退化面。")),
            (("checksum", "snapshot changed", "review mismatch"), tr("快照或缓存发生变化，请重新采集。")),
            (("receiver grid", "source triangle", "receiver vertex", "receiver triangle",
              "material triangle", "anchor", "material point"),
             tr("请确认高模来自低模的线性细分，再检查绑定帧和细分分母。")),
            (("cache", "frame rate"), tr("请检查缓存版本、回放状态和场景帧率。")),
            (("contact", "wrap"), tr("请到回绑页检查目标、接触间隔和修正上限。")),
            (("insufficient space",), tr("磁盘空间不足，请缩小尺寸或减少帧数。")),
            (("scene changed", "input edited"), tr("采集期间场景已改变，请重新检查。"))):
        if any(key in message for key in keys):
            return text + ("\n" + raw if raw else "")
    return raw


def label(name):
    names = name.split("|")
    return names[-2] if len(names) > 2 else names[-1]


def summary(report):
    info = report["capture"]
    m = report["mapping"]
    data = [entry["stats"] for entry in report["samples"]]
    total = sum(s["covered"] for s in data)
    back = sum(s["nonPositiveZ"] for s in data)
    far = sum(s["beyondThreshold"] for s in data)
    tex = info["texture"]
    lines = [
        tr("{} 帧 · {} · 细分分母 {}").format(len(data), info["receiver"]["uvSet"], m["denominator"]),
        tr("{:,} → {:,} 面 · 每帧覆盖 {:,} 像素").format(m["cells"], info["receiver"]["triangles"], m["covered"]),
        tr("Z ≤ 0 占 {:.3%} · 超 {:g} mm 占 {:.2%}").format(back/total, tex["deviationMm"], far/total)]
    if m["missedIslands"] or m["missedReceiver"] or m["missedSource"] or m["contestedPadding"]:
        lines.append(tr("有漏采或扩边争用，请查看明细。"))
    if back:
        lines.append(tr("请保留 RGB 三通道，避免仅从 XY 重建正 Z。"))
    if far:
        lines.append(tr("形状偏差最大 {:.2f} mm，法线图无法修正轮廓。").format(
            max(s["maxDistanceMm"] for s in data)))
    return "\n".join(lines)


def detail(report, target, source):
    info = report["capture"]
    dst, tex, m = info["receiver"], info["texture"], report["mapping"]
    kind = {"mesh": tr("独立低模"), "wrapInput": tr("原始蒙皮"), "wrapOutput": tr("回绑输出")}[dst["kind"]]
    return "\n".join((
        tr("高模  {}    {:,} 点    {} 面").format(source, info["source"]["vertices"], m["cells"]),
        tr("{}  {}    {:,} 点    {} 面").format(kind, target, dst["vertices"], dst["triangles"]),
        tr("物理版本  ") + info["source"]["jobId"],
        tr("{}    {} × {}    RGB{}    绿通道{}    扩边 {} px").format(
            dst["uvSet"], tex["width"], tex["height"], tex["bits"],
            tr("反向") if tex["invertGreen"] else tr("正向"), tex["padding"]),
        tr("材料对应    分母 {}    {:,} 锚点    最大误差 {:.6g} mm").format(
            m["denominator"], m["anchors"], m["maxErrorMm"]),
        tr("UV    {} 岛    {} 条缝    {} 个镜像面    覆盖 {:,} px").format(
            m["islands"], m["seams"], m["mirrored"], m["covered"]),
        tr("无像素中心    高模 {} 面    低模 {} 面    整岛 {}").format(
            m["missedSource"], m["missedReceiver"], m["missedIslands"]),
        tr("扩边    {:,} px    跨岛争用 {:,} px").format(m["padded"], m["contestedPadding"]),
        tr("接触间隔来自所选帧的回绑检查。") if dst["kind"] == "wrapOutput" else
        tr("接收面未检查接触间隔。几何偏差指同一材料位置在高低模间的距离。")))


class Frames(QtCore.QAbstractTableModel):
    def __init__(self, report, parent):
        super().__init__(parent)
        self.samples = report["samples"]
        threshold = report["capture"]["texture"]["deviationMm"]
        self.headers = [tr("帧"), tr("Z ≤ 0 像素"), tr("超 {:g} mm 像素").format(threshold), tr("平均偏差 mm"),
                        tr("最大偏差 mm"), tr("间隔下界 mm"), tr("最大修正 mm"), tr("法线反向像素")]

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.samples)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, index, orientation, role):
        if role == QtCore.Qt.DisplayRole and orientation == QtCore.Qt.Horizontal:
            return self.headers[index]

    def data(self, index, role):
        if role == QtCore.Qt.TextAlignmentRole:
            return int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        if role != QtCore.Qt.DisplayRole or not index.isValid():
            return None
        entry = self.samples[index.row()]
        stat, contact = entry["stats"], entry["contact"]
        values = (str(entry["frame"]), "{:,}".format(stat["nonPositiveZ"]),
                  "{:,}".format(stat["beyondThreshold"]), "{:.4f}".format(stat["meanDistanceMm"]),
                  "{:.4f}".format(stat["maxDistanceMm"]),
                  "{:.4f}".format(contact["lowerMm"]) if contact else tr("未检查"),
                  "{:.4f}".format(contact["maxMm"]) if contact else "—",
                  "{:,}".format(stat["opposedNormals"]))
        return values[index.column()]


class Details(QtWidgets.QDialog):
    def __init__(self, parent, report, target, source, folder):
        super().__init__(parent)
        self.setWindowTitle(tr("姿势烘焙 · 逐帧复核"))
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.folder = folder
        self.table = QtWidgets.QTableView()
        self.model = Frames(report, self.table)
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.table.resizeColumnsToContents()
        self.table.selectRow(0)
        self.note = description(tr("选择一帧可查看该帧文件。") if folder else tr("检查报告 · 尚未生成贴图"))
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(description(detail(report, target, source)))
        layout.addWidget(self.table, 1)
        layout.addWidget(self.note)
        if folder:
            layout.addLayout(row(button(tr("打开帧目录"), lambda: self.locate(False)),
                                 button(tr("复制法线路径"), lambda: self.locate(True))))
        layout.addWidget(button(tr("关闭"), self.close))
        screen = QtWidgets.QApplication.desktop().availableGeometry(parent)
        width = max(860, self.table.horizontalHeader().length()+70)
        height = max(570, self.fontMetrics().lineSpacing()*26)
        self.resize(min(width, int(.94*screen.width())), min(height, int(.9*screen.height())))

    def locate(self, copy):
        index = self.table.currentIndex()
        if not index.isValid():
            self.note.setText(tr("请先选择一帧。"))
            return
        frame = self.model.samples[index.row()]["frame"]
        path = self.folder / ("frame-{}".format(frame)) / "normal.png"
        try:
            if not path.is_file():
                raise OSError(tr("贴图已移走。"))
            if copy:
                QtWidgets.QApplication.clipboard().setText(str(path))
                self.note.setText(tr("已复制第 {} 帧的法线路径。").format(frame))
            else:
                os.startfile(str(path.parent))
        except OSError as exc:
            self.note.setText(str(exc))
