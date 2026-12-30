"""Read-only comparison of displayed Maya assets and published mesh samples."""
from maya import cmds
from PySide2 import QtCore, QtWidgets

from . import fidelity, wrap_scene
from .i18n import tr
from .locate import handle, node_name
from .widgets import button, description, row


def reason(item):
    title = {
        "vertices": tr("顶点数"),
        "polygons": tr("多边形结构"),
        "order": tr("面角点序"),
        "set": tr("UV 集"),
        "seam": tr("接缝"),
        "assignment": tr("面角分配"),
        "uv": tr("UV 坐标"),
        "active": tr("活动 UV 集"),
        "skin": tr("蒙皮输入或权重"),
        "locks": tr("法线锁定"),
        "normals": tr("法线分裂"),
        "edge": tr("硬边"),
        "material": tr("逐面材质"),
        "points": tr("点位"),
    }[item["kind"]]
    detail = [title]
    for key,pattern in [("uv","{}"),("face",tr("面 {}")),
                        ("corner",tr("面角 {}")),("vertex","vtx[{}]"),
                        ("edge","{}"),("count","× {}"),("error","Δ {:.7g}"),("mm","{:.6g} mm")]:
        if key in item:
            detail.append(pattern.format(item[key]))
    return "  ·  ".join(detail)


def summary(data):
    sets = ", ".join(("*" if name==data["active"] else "")+name+" ({:,})".format(info["count"])
                     for name,info in sorted(data["uv"].items()))
    labels = [data["name"], tr("{:,} 点 · {:,} 面 · {:,} 面角").format(
        data["vertices"],len(data["counts"]),len(data["corners"]))]
    if sets:
        labels.append("UV  "+sets)
    labels.append(tr("材质组 {} · 硬边 {:,}").format(
        len(set(data["materials"])-{None}),len(data["hard"])))
    if "skin" in data:
        labels.append(tr("蒙皮节点 {}").format(len(data["skin"])))
    return "\n".join(labels)


def mark(item):
    label = "bindInput " if item["role"]=="bindInput" else ""
    return label+"F{} · vtx[{}] · {:.7g} mm".format(item["frame"],item["vertex"],item["mm"])


def inspect_sequence(owner,path,frames=None):
    progress = QtWidgets.QProgressDialog(tr("逐帧回读点位和面角…"),tr("取消"),0,1,owner)
    progress.setWindowModality(QtCore.Qt.ApplicationModal)
    progress.setMinimumDuration(450)
    def step(done,total):
        progress.setMaximum(total)
        progress.setValue(done)
        if progress.wasCanceled():
            raise RuntimeError(tr("已取消回读。原序列保留。"))
    try:
        info = fidelity.readback(path,frames=frames,progress=step)
    finally:
        progress.close()
        progress.deleteLater()
    lines = [info["shape"], "F{} – {}  ·  {}  ·  UV {}".format(
        info["start"],info["end"],info["space"],info["uv"] or "—")]
    if info["bind"] is not None:
        lines.append("bindInput F{}".format(info["bind"]))
    lines += [tr("已核对 {:,} 个点样本，超差 {:,} 个。").format(info["points"],info["failures"]),
              "RMS {:.7g} mm".format(info["rmsMm"]),tr("最大误差  {}").format(mark(info["worst"]))]
    if info["first"]:
        lines.append(tr("首次超差  {}").format(mark(info["first"])))
    lines.append(tr("限值 0.01 mm。序列只携带一套 UV。请在场景中核对材质和蒙皮。"))
    return "\n".join(lines)


class FidelityDialog(QtWidgets.QDialog):
    def __init__(self,parent,wrap=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("显示资产核对"))
        self.baseline = None
        self.wrap = handle(wrap) if wrap else None
        box = QtWidgets.QVBoxLayout(self)
        box.addWidget(description(tr("选择一个网格记录原样，再选目标进行比较。可跨帧或重开场景。接缝按面角关系核对，允许 UV 重编号。")))
        self.skin = QtWidgets.QCheckBox(tr("核对原始蒙皮"))
        self.points = QtWidgets.QCheckBox(tr("核对世界点位"))
        box.addLayout(row(self.skin,self.points))
        self.base = button(tr("记录所选"), self.record)
        self.compare = button(tr("与记录比较"), self.check)
        box.addLayout(row(self.base,self.compare))
        self.direct = button(tr("当前回绑输入与输出"), self.pair)
        box.addWidget(self.direct)
        self.baseline_info = description()
        box.addWidget(self.baseline_info)
        self.result = QtWidgets.QPlainTextEdit()
        self.result.setReadOnly(True)
        box.addWidget(self.result,1)
        self.read_file = button(tr("回读序列文件…"), self.choose)
        box.addWidget(self.read_file)
        self.skin.toggled.connect(self.reset)
        self.points.toggled.connect(self.reset)
        self.reset()
        self.resize(490,450)

    def reset(self,*_):
        self.baseline = None
        self.compare.setEnabled(False)
        self.baseline_info.clear()
        self.result.clear()

    def capture(self,name):
        return fidelity.snapshot(name,self.skin.isChecked(),self.points.isChecked())

    def record(self):
        try:
            self.reset()
            self.baseline = self.capture(wrap_scene.selected_mesh())
            self.baseline_info.setText(summary(self.baseline))
            self.compare.setEnabled(True)
        except Exception as exc:
            self.result.setPlainText(str(exc))

    def show_result(self,source,target):
        differences = fidelity.differences(source,target)
        status = [reason(item) for item in differences] or [tr("核对项一致。")]
        self.result.setPlainText("\n\n".join([summary(target),"\n".join(status)]))

    def check(self):
        try:
            self.show_result(self.baseline,self.capture(wrap_scene.selected_mesh()))
        except Exception as exc:
            self.result.setPlainText(str(exc))

    def pair(self):
        try:
            self.reset()
            wrap = wrap_scene.selected() or node_name(self.wrap)
            self.baseline = self.capture(wrap_scene.source(wrap,"inMesh"))
            self.baseline_info.setText(summary(self.baseline))
            self.compare.setEnabled(True)
            self.show_result(self.baseline,self.capture(wrap_scene.display(wrap)))
        except Exception as exc:
            self.result.setPlainText(str(exc))

    def choose(self):
        name,_ = QtWidgets.QFileDialog.getOpenFileName(self,self.windowTitle(),
            cmds.workspace(query=True,rootDirectory=True),"sequence.json (sequence.json)")
        if name:
            self.verify(name)

    def verify(self,path,frames=None):
        try:
            self.reset()
            self.result.setPlainText(inspect_sequence(self,path,frames))
        except Exception as exc:
            self.result.setPlainText(str(exc))
