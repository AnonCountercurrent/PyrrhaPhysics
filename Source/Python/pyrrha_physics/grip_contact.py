"""Compare painted grip support to a recorded surface at a stored frame."""
import json
from pathlib import Path

from maya import cmds
from maya.api import OpenMaya as om
from PySide2 import QtCore, QtWidgets

from . import review, scene
from .appearance import role, section
from .i18n import tr
from .probe_dialog import spin
from .support import add_components
from .widgets import button, combo, description, fields, row


ERRORS = (OSError, RuntimeError, ValueError, TypeError, KeyError, IndexError, OverflowError)


def recording(cloth):
    cache = scene.cache_for(cloth)
    if not cache or not cmds.getAttr(cache+".enabled"):
        raise ValueError("No mounted version")
    path = Path(cmds.getAttr(cache+".manifestPath") or "")
    if (len(path.parts) != 4 or path.parts[:2] != ("cache","pyrrha")
            or path.name != "result.json" or ".." in path.parts):
        raise ValueError("Unexpected cache path")
    root = scene.project()
    if (root/path).resolve(strict=True) != root.resolve(strict=True)/path:
        raise ValueError("Redirected grip recording")
    doc = scene.result_summary(root/path,cmds.ls(cloth,uuid=True)[0])
    if "contactSurfaces" not in doc or not doc["physics"].get("colliders"):
        raise ValueError("Missing contact recording")
    return doc


def inspect(node, vertex, job, frame, body, limit, side=0, preserve=False, cached=False):
    contact = dict(jobId=job,frame=frame,body=body,limitMm=limit,side=side,preserve=preserve)
    options = dict(vertex=vertex,cached=cached,contact=contact)
    data = read(node,options)
    return options,data


def read(node,options):
    result = json.loads(cmds.pyrGripStudy(node,json.dumps(options,allow_nan=False)))
    if (result["nodeId"] != cmds.ls(node,uuid=True)[0] or result["vertex"] != options["vertex"]
            or result["contact"]["jobId"] != options["contact"]["jobId"]):
        raise ValueError(tr("检查结果已变化，请重新检查。"))
    return result


def select(node,options,preview,cloth,part):
    current = read(node,options)
    if current["contact"]["token"] != preview["contact"]["token"]:
        raise ValueError(tr("检查结果已变化，请重新检查。"))
    snapshot = scene.validation_info(cmds.pyrValidate(cloth=cloth))
    if current["clothId"] != snapshot["clothId"] or current["topologyHash"] != snapshot["topologyHash"]:
        raise ValueError(tr("网格拓扑已改变，请重新检查。"))
    selection = om.MSelectionList()
    add_components(selection,snapshot["result"],current["contact"][part],om.MFn.kMeshVertComponent)
    om.MGlobal.selectCommand(selection,om.MGlobal.kReplaceList)


def apply(node,options,preview):
    if not cmds.undoInfo(q=True,state=True):
        raise ValueError(tr("Maya 撤销已关闭。请开启撤销再更新。"))
    if not preview["contact"]["canApply"] or options["cached"]:
        raise ValueError(tr("检查结果已变化，请重新检查。"))
    request = dict(options,apply=preview["contact"]["token"])
    cmds.pyrGripStudy(node,json.dumps(request,allow_nan=False))


def caption(data, cached):
    part = data["contact"]
    center = part["center"]
    names = {1:tr("正面"), -1:tr("反面"), 0:tr("方向不明")}
    n = len(part["accepted"])
    back, unknown, front = part["counts"]
    lines = [
        tr("F{} · 两侧半径合计 {:.3f} mm · 绑定帧 {:g}").format(
            part["frame"],part["radiiMm"],data["bindFrame"]),
        tr("点 {} 净距 · 动画 {:.3f} mm（{}） · 实算 {:.3f} mm（{}）").format(
            data["vertex"],center["targetMm"],names[center["targetSide"]],
            center["proxyMm"],names[center["proxySide"]]),
        tr("实算最近点 {} · {:.3f} mm，最远点 {} · {:.3f} mm").format(
            part["nearestVertex"],part["nearestMm"],part["farthestVertex"],part["farthestMm"]),
        tr("距离内 · 正面 {} · 反面 {} · 方向不明 {}").format(front,back,unknown),
        tr("符合 {} / {} 点 · 原总权重 {:.4f} · 保留 {:.4f}（{:.1f}%）").format(
            n,n+len(part["excluded"]),part["weight"],part["retained"],100*part["retained"]/part["weight"])]
    if not part["includesCenter"]:
        lines.append(tr("当前范围不含中心点，不能替换。"))
    elif "sum" not in part:
        lines.append(tr("每点最多为 1，剩余点不足以保留总权重。"))
    else:
        lines.append(tr("筛选后总权重 {:.4f} · 折算静止面积 {:.3f} mm²").format(
            part["sum"],part["areaMm2"]))
    if cached:
        lines.append(tr("版本权重只读。"))
    elif not part["excluded"]:
        lines.append(tr("全部受控点都符合，无需替换。"))
    return "\n".join(lines)


def collider_label(identity):
    name = review.collider_for(identity)
    if name is None:
        return review.recorded_label(identity),None
    shapes = cmds.listConnections(name+".inMesh",source=True,destination=False,shapes=True) or []
    if len(shapes)==1:
        parents = cmds.listRelatives(shapes[0],parent=True,fullPath=True) or []
        if len(parents)==1:
            return parents[0].split("|")[-1]+" · "+name,parents[0]
    return name,None


class ContactDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        node = parent.current()
        doc = recording(parent.panel.cloth)
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.host = parent
        self.cloth = parent.panel.cloth
        self.job = doc["jobId"]
        self.setWindowTitle(tr("抓取净距 · {}").format(node))
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(section(tr("挂载版本 {} · 整帧姿态").format(self.job[:12])))
        self.vertex = spin(0,doc["vertexCount"]-1,parent.vertex.value())
        self.frame = spin(doc["startFrame"],doc["endFrame"],round(cmds.getAttr(node+".bindFrame")))
        self.body = combo()
        self.body.addItem(tr("选择碰撞体"),None)
        target = scene.target_for(node)
        for body in doc["physics"]["colliders"]:
            label,transform = collider_label(body["id"])
            self.body.addItem(label,body["id"])
            self.body.setItemData(self.body.count()-1,body["id"],QtCore.Qt.ToolTipRole)
            if target and target == transform:
                self.body.setCurrentIndex(self.body.count()-1)
        if self.body.count()==2:
            self.body.setCurrentIndex(1)
        self.source = combo()
        self.source.addItem(tr("当前绘制与固定点"),False)
        uid = cmds.ls(node,uuid=True)[0]
        if any(d["id"]==uid and d["kind"] in ("grab","attach") for d in doc["physics"].get("drives",[])):
            self.source.addItem(tr("版本绘制与固定点（只读）"),True)
        self.side = combo()
        self.side.addItem(tr("两面及方向不明"),0)
        self.side.addItem(tr("仅正面"),1)
        self.side.addItem(tr("仅反面"),-1)
        self.limit = spin(0.,1.e6,2.,3)
        layout.addLayout(fields(self,
            (tr("抓点号"),self.vertex),
            (tr("测量帧"),self.frame),
            (tr("录制碰撞体"),self.body),
            (tr("权重来源"),self.source),
            (tr("实算净距上限 · mm"),self.limit),
            (tr("布面朝向"),self.side)))
        self.keep = QtWidgets.QCheckBox(tr("按比例补足原总权重，每点上限 1"))
        layout.addWidget(self.keep)
        layout.addWidget(description(tr("净距扣除记录中的布料半厚与代理半径。正面沿布面顶点法线。按实算代理筛选，排除固定点。靠近不能证明夹紧。")))
        self.check = button(tr("测量并预览"),self.measure)
        layout.addWidget(self.check)
        self.details = description()
        layout.addWidget(self.details)
        self.inside = button(tr("选择符合的点"),lambda:self.pick("accepted"))
        self.outside = button(tr("选择排除的点"),lambda:self.pick("excluded"))
        layout.addLayout(row(self.inside,self.outside))
        self.status = role(description(),"note")
        layout.addWidget(self.status)
        self.commit = button(tr("仅保留符合的抓取权重"),self.commit_patch)
        layout.addLayout(row(button(tr("关闭"),self.close),self.commit))
        for widget in (self.vertex,self.frame,self.limit):
            widget.valueChanged.connect(self.expire)
        for widget in (self.source,self.body,self.side):
            widget.currentIndexChanged.connect(self.expire)
        self.keep.toggled.connect(self.expire)
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.expire()
        self.resize(max(550,self.fontMetrics().height()*35),self.sizeHint().height())

    def expire(self,*_):
        self.preview = None
        self.details.clear()
        self.status.clear()
        self.status.setToolTip("")
        for button in (self.inside,self.outside,self.commit):
            button.setEnabled(False)

    def failed(self,exc):
        self.expire()
        self.status.setText(tr("请核对挂载版本、碰撞记录和非固定抓点，再重新测量。"))
        self.status.setToolTip(str(exc))

    def measure(self):
        self.expire()
        if not self.body.currentData():
            self.status.setText(tr("请先选择录制的碰撞体。"))
            return
        try:
            self.options,data = inspect(self.host.current(),self.vertex.value(),self.job,self.frame.value(),
                                        self.body.currentData(),self.limit.value(),self.side.currentData(),
                                        self.keep.isChecked(),self.source.currentData())
            self.preview = data
            self.details.setText(caption(data,self.source.currentData()))
            result = data["contact"]
            self.inside.setEnabled(bool(result["accepted"]))
            self.outside.setEnabled(bool(result["excluded"]))
            self.commit.setEnabled(result["canApply"])
            self.layout().activate()
            self.resize(self.width(), max(self.height(),self.layout().totalHeightForWidth(self.width())))
        except ERRORS as exc:
            self.failed(exc)

    def pick(self,part):
        if self.preview:
            try:
                select(self.host.current(),self.options,self.preview,self.cloth,part)
            except ERRORS as exc:
                self.failed(exc)

    def commit_patch(self):
        if self.preview:
            try:
                apply(self.host.current(),self.options,self.preview)
                self.host.expire()
                self.expire()
                self.status.setText(tr("权重已更新，可撤销。请重新检查并解算。"))
            except ERRORS as exc:
                self.failed(exc)
