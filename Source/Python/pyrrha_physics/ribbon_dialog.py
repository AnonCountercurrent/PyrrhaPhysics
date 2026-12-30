"""Preview rest-length segments, inspect occlusion and author ordinary Maya constraints."""
from maya import cmds
from PySide2 import QtCore, QtGui, QtWidgets

from . import ribbon, scene
from .appearance import role
from .i18n import tr
from .locate import handle, node_name, selected_vertices
from .probe_dialog import spin
from .widgets import button, combo, description, fields, row


class StripView(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(58)
        self.setMaximumHeight(78)
        self.strip = self.plan = None

    def display(self,strip,plan):
        self.strip,self.plan = strip,plan
        self.update()

    def paintEvent(self,event):
        p = QtGui.QPainter(self)
        try:
            rect = self.rect().adjusted(7,6,-7,-24)
            p.fillRect(rect,QtGui.QColor("#292d31"))
            if not self.strip or not self.plan:
                return
            arc = self.strip.arc
            def x(s):
                return rect.left()+rect.width()*s
            for i,channel in enumerate(self.plan["channels"]):
                color = QtGui.QColor("#479b97" if i%2 else "#438eb9")
                for region in channel["regions"]:
                    a,b = region["lo"],region["hi"]
                    bar = QtCore.QRectF(x(a),rect.top(),max(1.,x(b)-x(a)-1),rect.height())
                    p.fillRect(bar,color)
                    if channel["keys"] and bar.width()>48:
                        p.setPen(QtGui.QColor("#ffffff"))
                        p.drawText(bar,QtCore.Qt.AlignCenter,"F{}".format(channel["keys"][-1][0]))
            occupied = set(self.plan["overlap"])
            blocked = {hit["vertex"] for hit in (self.plan["exposure"] or {}).get("hits",[])}
            for i,vertices in enumerate(self.strip.rows):
                a = 0 if i==0 else .5*(arc[i-1]+arc[i])
                b = 1 if i==len(arc)-1 else .5*(arc[i]+arc[i+1])
                for data,color,y in [(occupied,"#efb553",rect.bottom()-4),(blocked,"#ff7663",rect.top()),
                                     (self.strip.fixed,"#b8bed0",rect.top()+6)]:
                    if data and not data.isdisjoint(vertices):
                        p.fillRect(QtCore.QRectF(x(a),y,max(1.,x(b)-x(a)),4),QtGui.QColor(color))
            p.setPen(self.palette().text().color())
            p.drawText(6,self.height()-5,"0%")
            text = "{:.2f} mm  ·  100%".format(self.strip.mm[-1])
            p.drawText(self.width()-self.fontMetrics().horizontalAdvance(text)-6,self.height()-5,text)
        finally:
            p.end()


def preview_text(plan):
    lines = [tr("F{:g} · {} 条新通道 · {:,} 点 · 已有权重重叠 {:,} 点 · 过渡共享 {:,} 点").format(
        plan["frame"],len(plan["channels"]),plan["points"],len(plan["overlap"]),len(plan["mixed"]))]
    check = plan["exposure"]
    if check:
        if check["hits"]:
            hit = min(check["hits"],key=lambda h:h["mm"])
            lines.append(tr("遮挡 {} 点 · vtx[{}] → {}.f[{}] · {:.3f} mm").format(
                len(check["hits"]),hit["vertex"],hit["mesh"],hit["face"],hit["mm"]))
        else:
            lines.append(tr("法向射线未遇遮挡 · {:.2f} mm · 检查了 {} 个网格").format(
                check["reachMm"],len(check["surfaces"])))
    for i,channel in enumerate(plan["channels"]):
        for r in channel["regions"]:
            frames = "  ".join("F{}={:g}".format(t,w) for t,w in channel["keys"]) or "1"
            lines.append(tr("{} · 第 {}–{} 排 · {:.2f}–{:.2f} mm · {}").format(
                i+1,r["first"],r["last"],r["beginMm"],r["endMm"],frames))
    return "\n".join(lines)


class RibbonDialog(QtWidgets.QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.panel = parent
        self.ref = handle(parent.cloth)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("长带分段释放"))
        self.strip = self.target = self.plan = None
        self.meta = scene.validation_info(cmds.pyrValidate(cloth=parent.cloth))
        start,end = self.meta["start"],self.meta["end"]
        now = max(start,min(end,round(cmds.currentTime(query=True))))
        form = QtWidgets.QVBoxLayout(self)
        form.addWidget(description(tr("从窄端选一整排模拟点。按静止中线弧长设置范围，固定点自动排除。每条曲线生成一个独立的 Maya 约束。")))
        self.source = description()
        self.reverse = button(tr("调换两端"),self.swap)
        self.pick_edge = button(tr("读取所选端排"),lambda:self.edge(False))
        self.use_fixed = button(tr("从固定排开始"),lambda:self.edge(True))
        form.addLayout(row(self.pick_edge,self.use_fixed,self.reverse))
        form.addWidget(self.source)
        self.name = QtWidgets.QLineEdit()
        self.name.setReadOnly(True)
        self.pick_target = button(tr("使用所选控制器"),self.pick)
        self.kind = combo()
        self.kind.addItem("Attach","attach")
        self.kind.addItem("Grab","grab")
        form.addLayout(row(self.kind,self.name,self.pick_target))
        self.low,self.high = spin(0.,100.,0.,4),spin(0.,100.,100.,4)
        self.groups = spin(1,256,4)
        self.inward = QtWidgets.QCheckBox(tr("从末端开始松开"))
        self.inward.setChecked(True)
        self.blend = spin(0.,1.e6,0.,2)
        self.weight = spin(0.,1.,1.,3)
        self.weight.setSingleStep(.1)
        self.pickup = QtWidgets.QCheckBox(tr("渐入 / 全力帧"))
        self.on,self.peak = spin(start,end,now),spin(start,end,now+4)
        self.release = QtWidgets.QCheckBox(tr("首段 / 末段开始松开帧"))
        self.release.setChecked(True)
        self.first,self.last = spin(start,end,now+12),spin(start,end,now+24)
        self.fade = spin(1,max(1,end-start),min(5,max(1,end-start)))
        self.reach = spin(.1,10000.,35.,2)
        self.back = QtWidgets.QCheckBox(tr("反向"))
        form.addLayout(fields(self,
            (tr("弧长起止 %"),row(self.low,self.high)),
            (tr("段数"),row(self.groups,self.inward)),
            (tr("过渡宽度 mm / 带边权重"),row(self.blend,self.weight)),
            (self.pickup,row(self.on,self.peak)),(self.release,row(self.first,self.last)),
            (tr("松开用时（帧）"),self.fade),
            (tr("抓取法向探测 mm"),row(self.reach,self.back))))
        self.view = StripView()
        form.addWidget(self.view)
        form.addWidget(description(tr("条内显示松开完成帧。橙色为已有权重覆盖，红色为遮挡。射线只查本帧条带和启用的碰撞体。")))
        self.report = QtWidgets.QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumHeight(78)
        form.addWidget(self.report,1)
        self.check = button(tr("预览分段"),self.preview)
        self.select_all = button(tr("选范围"),lambda:self.select_points(False))
        self.select_issue = button(tr("选遮挡点"),lambda:self.select_points(True))
        self.build = role(button(tr("创建通道"),self.write),"primary")
        form.addLayout(row(self.check,self.select_all,self.select_issue,self.build))
        self.existing = combo()
        self.existing.setMinimumContentsLength(14)
        self.edit = button(tr("重设所选通道的松手"),self.retime)
        form.addLayout(row(self.existing,button(tr("刷新通道"),self.reload),self.edit))
        form.addWidget(description(tr("重设只使用首段开始帧和松开用时，保留拾取时刻与权重。")))
        self.kind.currentIndexChanged.connect(self.mode)
        for widget in self.findChildren(QtWidgets.QAbstractSpinBox):
            widget.valueChanged.connect(self.expire)
        for widget in self.findChildren(QtWidgets.QCheckBox):
            widget.toggled.connect(self.expire)
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.expire()
        self.reload()
        self.resize(600,735)

    def current(self):
        cloth = node_name(self.ref)
        if not cloth or self.panel.cloth!=cloth:
            raise ValueError(tr("对象已更换，请重新选择。"))
        return cloth

    def expire(self,*_):
        self.plan = None
        self.view.display(None,None)
        self.report.clear()
        self.build.setEnabled(False)
        self.select_all.setEnabled(False)
        self.select_issue.setEnabled(False)
        self.reverse.setEnabled(bool(self.strip))
        for control in (self.on,self.peak):
            control.setEnabled(self.pickup.isChecked())
        self.first.setEnabled(self.release.isChecked())
        self.last.setEnabled(self.release.isChecked() and self.groups.value()>1)
        self.inward.setEnabled(self.groups.value()>1)
        self.fade.setEnabled(self.release.isChecked())
        self.reach.setEnabled(self.kind.currentData()=="grab")
        self.back.setEnabled(self.reach.isEnabled())
        self.edit.setEnabled(self.release.isChecked() and bool(self.existing.count()))

    def mode(self,*_):
        self.pickup.setChecked(self.kind.currentData()=="grab")
        self.expire()

    def set_strip(self,edge):
        self.strip = ribbon.Strip(self.current(),edge)
        self.source.setText(tr("{} 排 × {} 点 · {:.2f} mm · F{} · vtx[{}] → vtx[{}]").format(
            len(self.strip.rows),len(edge),self.strip.mm[-1],self.strip.rest,
            self.strip.rows[0][0],self.strip.rows[-1][0]))
        self.expire()

    def edge(self,fixed):
        self.strip = None
        self.source.clear()
        self.expire()
        try:
            info = scene.validation_info(cmds.pyrValidate(cloth=self.current()))
            edge = (cmds.getAttr(self.current()+".fixedVertices") or []) if fixed else selected_vertices(
                info["result"],info["vertices"],tr("请在模拟输出上选一整排端点。"))
            self.set_strip(edge)
        except Exception as exc:
            self.report.setPlainText(str(exc))

    def swap(self):
        try:
            self.set_strip(self.strip.rows[-1])
        except Exception as exc:
            self.expire()
            self.report.setPlainText(str(exc))

    def pick(self):
        self.expire()
        self.target = None
        self.name.clear()
        try:
            items = cmds.ls(sl=True,long=True) or []
            name = ribbon.target_name(items[0] if len(items)==1 else None)
            self.target = handle(name)
            self.name.setText(name)
        except Exception as exc:
            self.report.setPlainText(str(exc))

    def preview(self):
        self.expire()
        try:
            if self.strip is None:
                raise ValueError(tr("请在模拟输出上选一整排端点。"))
            self.set_strip(self.strip.rows[0])
            self.reload()
            groups = self.groups.value()
            pickup = (self.on.value(),self.peak.value()) if self.pickup.isChecked() else None
            last = self.last.value() if groups>1 else self.first.value()
            release = (self.first.value(),last,self.fade.value()) if self.release.isChecked() else None
            ranges = ribbon.schedule(self.low.value()/100.,self.high.value()/100.,groups,release,pickup,
                                     self.inward.isChecked())
            probe = (self.reach.value(),-1 if self.back.isChecked() else 1) if self.reach.isEnabled() else None
            p = ribbon.preview(self.strip,node_name(self.target),ranges,self.kind.currentData(),
                               self.blend.value(),self.weight.value(),probe)
            self.plan = p
            self.report.setPlainText(preview_text(p))
            self.view.display(self.strip,p)
            self.select_all.setEnabled(True)
            blocked = bool(p["exposure"] and p["exposure"]["hits"])
            self.select_issue.setEnabled(blocked)
            self.build.setEnabled(not blocked)
        except Exception as exc:
            self.report.setPlainText(str(exc))

    def select_points(self,blocked):
        try:
            current = ribbon.Strip(self.current(),self.plan["edge"])
            if current.fingerprint!=self.plan["stripKey"] or self.plan["frame"]!=cmds.currentTime(q=True):
                raise ValueError(tr("检查结果已变化，请重新检查。"))
            vertices = ([hit["vertex"] for hit in self.plan["exposure"]["hits"]] if blocked else
                        sorted({v for ch in self.plan["channels"] for v in ch["vertices"]}))
            cmds.select(["{}.vtx[{}]".format(current.meta["result"],v) for v in vertices],replace=True)
        except Exception as exc:
            self.expire()
            self.report.setPlainText(str(exc))

    def reload(self):
        selected = self.existing.currentData()
        self.existing.clear()
        try:
            for name in scene.constraints(self.current()):
                if cmds.attributeQuery("pyrrhaBand",node=name,exists=True):
                    self.existing.addItem(name,cmds.ls(name,uuid=True)[0])
            if selected and self.existing.findData(selected)>=0:
                self.existing.setCurrentIndex(self.existing.findData(selected))
            self.edit.setEnabled(self.release.isChecked() and bool(self.existing.count()))
        except Exception as exc:
            self.report.setPlainText(str(exc))

    def write(self):
        try:
            self.current()
            nodes = ribbon.apply(self.plan)
            self.expire()
            self.panel.refresh_manager(force=True)
            self.reload()
            self.report.setPlainText(tr("已创建 {} 条通道，可整组撤销。").format(len(nodes))+"\n"+"\n".join(nodes))
        except Exception as exc:
            self.expire()
            self.report.setPlainText(str(exc))

    def retime(self):
        self.expire()
        try:
            name = self.existing.currentText()
            if name not in scene.constraints(self.current()) or cmds.ls(name,uuid=True)!=[self.existing.currentData()]:
                raise ValueError(tr("约束已经变化，请重新选择。"))
            start = self.first.value()
            ribbon.retime(name,start,start+self.fade.value())
            self.report.setPlainText(tr("已修改 {} · F{}–{}。").format(
                name,start,start+self.fade.value()))
            self.panel.refresh_manager(force=True)
        except Exception as exc:
            self.report.setPlainText(str(exc))
