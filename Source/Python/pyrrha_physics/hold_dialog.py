"""Create an editable pose copy and inspect one independent display preview."""
from maya import cmds, mel
from maya.api import OpenMaya as om
from PySide2 import QtCore, QtWidgets

from . import display_scan, shape_hold as hold, wrap_scene
from .display_dialog import DisplayDialog, current, short
from .i18n import tr
from .locate import handle, node_name, selected_vertices
from .probe_dialog import spin
from .widgets import button, combo, description, fields, row


class Approval(DisplayDialog):
    def __init__(self, parent, node):
        self.subject = handle(node)
        meta = hold.info(node)
        wrap_id = meta["upstream"].get("wrap")
        super().__init__(parent, hold.resolve(wrap_id) if wrap_id else None, hold.result(node))
        self.setWindowTitle(tr("复核停姿并确认输出"))
        self.steps.setEnabled(False)
        self.wrap_mode.setEnabled(False)
        self.self_check.setChecked(True)
        self.self_check.setEnabled(False)
        self.assign("reference", [hold.resolve(meta["reference"])])
        self.unchecked = QtWidgets.QCheckBox(tr("本次明确允许不查外部接触"))
        self.confirm = button(tr("确认此段修型可输出"), self.approve)
        self.layout().addLayout(row(self.unchecked, self.confirm))
        self.confirm.setEnabled(False)

    def reset(self, *_):
        super().reset()
        if hasattr(self, "confirm"):
            self.confirm.setEnabled(False)
            self.unchecked.setChecked(False)

    def inspect(self):
        super().inspect()
        if not self.report:
            return
        try:
            node = current(self.subject)
            self.report["hold"] = cmds.ls(node, uuid=True)[0]
            self.report["recipe"] = cmds.getAttr(node+".checksum")
            issue = next(hold.problems(self.report), None)
            if issue:
                self.status.setText("F{:g} · {}".format(*issue))
                self.scrub.setValue(int(issue[0]-self.first.value()))
            else:
                self.confirm.setEnabled(True)
        except Exception as exc:
            self.status.setText(str(exc))

    def approve(self):
        try:
            node = current(self.subject)
            count = hold.approve(node, self.report, self.unchecked.isChecked())
            self.confirm.setEnabled(False)
            self.status.setText(tr("已确认 {} 帧。请在输出页选择 {}。").format(count, node))
            self.parent().notify(self.status.text())
        except Exception as exc:
            self.status.setText(str(exc))


class Solo:
    """Use one currently unisolated panel. Never edit geometry or visibility keys."""
    def __init__(self):
        self.panel = self.group = None

    def clear(self, *_):
        try:
            if self.panel and self.panel in (cmds.getPanel(type="modelPanel") or []):
                active = cmds.isolateSelect(self.panel, q=True, viewObjects=True)
                if active and node_name(self.group) == active:
                    mel.eval("enableIsolateSelect {} false".format(self.panel))
        finally:
            self.panel = self.group = None

    def show(self, mesh):
        panel = self.panel
        self.clear()
        choices = [p for p in cmds.getPanel(visiblePanels=True) or []
                   if cmds.getPanel(typeOf=p) == "modelPanel" and not cmds.isolateSelect(p, q=True, state=True)]
        if not choices:
            raise RuntimeError(tr("请留出一个未隔离的模型视图。"))
        self.panel = panel if panel in choices else choices[0]
        if not self.panel.isidentifier():
            self.panel = None
            raise RuntimeError(tr("无法开启隔离显示。"))
        previous = om.MGlobal.getActiveSelectionList()
        try:
            om.MGlobal.setActiveSelectionList(om.MSelectionList().add(mesh))
            mel.eval("enableIsolateSelect {} true".format(self.panel))
            cmds.isolateSelect(self.panel, loadSelected=True)
            group = cmds.isolateSelect(self.panel, q=True, viewObjects=True)
            if not group:
                raise RuntimeError(tr("无法开启隔离显示。"))
            self.group = handle(group)
            cmds.isolateSelect(self.panel, update=True)
        except Exception:
            mel.eval("enableIsolateSelect {} false".format(self.panel))
            self.panel = self.group = None
            raise
        finally:
            om.MGlobal.setActiveSelectionList(previous)


class HoldDialog(QtWidgets.QDialog):
    def __init__(self, parent, source):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("停姿修型"))
        self.solo = Solo()
        self.destroyed.connect(self.solo.clear)
        self.node = self.approval = None
        self.refs, self.names = {}, {}
        form = QtWidgets.QVBoxLayout(self)
        form.addWidget(description(tr("在独立副本上修整。先选来源和参考体，再取当前帧雕刻或指定同拓扑目标。")))
        rows = []
        for key, title in (("source", tr("来源网格")),
                           ("ref", tr("刚性参考体")),
                           ("guide", tr("取形目标"))):
            edit = self.names[key] = QtWidgets.QLineEdit()
            edit.setReadOnly(True)
            self.refs[key] = None
            rows.append((title, row(edit, button(tr("取选择"), lambda checked=False, k=key:self.pick(k)))))
        if source:
            self.put("source", source)
        form.addLayout(fields(self,*rows))
        self.copy = button(tr("复制当前帧供雕刻"), self.make_copy)
        form.addWidget(self.copy)
        self.mode = combo()
        self.mode.addItem(tr("混向目标姿势"), "shape")
        self.mode.addItem(tr("叠加雕刻差量"), "delta")
        frame = int(cmds.currentTime(q=True))
        self.capture = spin(-1000000,1000000,frame)
        self.keep = spin(-1000000,1000000,frame-8)
        self.full = spin(-1000000,1000000,frame)
        form.addLayout(fields(self, ( tr("方式"),self.mode), ( tr("取形帧"),self.capture),
                              ( tr("最后保留 / 完全生效"), row(self.keep,self.full))))
        self.whole = QtWidgets.QCheckBox(tr("使用全部点。取消勾选时仅用来源或目标上的所选顶点。"))
        self.create = button(tr("新建修型预览"), self.make_preview)
        form.addWidget(self.whole)
        form.addWidget(self.create)
        self.active = combo()
        self.active.activated[int].connect(self.choose)
        self.reload = button(tr("刷新预览列表"), lambda:self.populate())
        form.addLayout(row(self.active, self.reload))
        self.original = button(tr("看原版"),lambda:self.view("source"))
        self.guide = button(tr("看取形"),lambda:self.view("guide"))
        self.preview = button(tr("看修型"),lambda:self.view("result"))
        self.all = button(tr("退出隔离"), self.solo.clear)
        form.addLayout(row(self.original, self.guide, self.preview, self.all))
        self.toggle = button(tr("启用或停用修型"),self.enable)
        self.review = button(tr("逐帧复核与确认…"), self.open_review)
        form.addLayout(row(self.toggle,self.review))
        self.notice = description()
        form.addWidget(self.notice)
        form.addWidget(description(tr("仅改变显示。需要接触响应时，请用独立目标重新解算。")))
        for btn in self.findChildren(QtWidgets.QPushButton):
            btn.setAutoDefault(False)
        self.populate()
        self.resize(max(560, self.fontMetrics().height()*35), self.sizeHint().height())

    def put(self, kind, name):
        self.refs[kind] = handle(name) if name else None
        self.names[kind].setText(short(name) if name else "")
        self.names[kind].setToolTip(name or "")

    def pick(self, kind):
        try:
            if kind == "ref":
                targets = cmds.ls(sl=True, long=True, type="transform") or []
                if len(targets)!=1:
                    raise ValueError(tr("请选择一个参考变换。"))
                chosen = targets[0]
            else:
                chosen = wrap_scene.selected_mesh()
                if not chosen:
                    raise ValueError(tr("请指定含单个显示形状的网格。"))
            self.put(kind, chosen)
            self.notify("")
        except Exception as exc:
            self.notify(str(exc))

    def notify(self, text):
        self.notice.setText(text)

    def populate(self, select=None):
        previous = select or node_name(self.node)
        self.active.clear()
        self.active.addItem(tr("选择已有修型…"), None)
        for name in sorted(cmds.ls(type="pyrShapeHold") or []):
            self.active.addItem(name, name)
        self.active.setCurrentIndex(max(0, self.active.findData(previous)))
        self.choose()

    def choose(self, *_):
        name = self.active.currentData()
        self.node = handle(name) if name and cmds.objExists(name) else None
        for item in (self.toggle, self.review, self.preview):
            item.setEnabled(bool(self.node))
        if not self.node:
            self.notify("")
            return
        try:
            entry = hold.info(name)
            self.put("source", hold.resolve(entry["source"]))
            self.put("ref", hold.resolve(entry["reference"]))
            guides = cmds.ls(entry["guide"], long=True) or []
            self.put("guide", guides[0] if len(guides)==1 else None)
            self.mode.setCurrentIndex(self.mode.findData(entry["mode"]))
            self.capture.setValue(entry["pick"])
            self.keep.setValue(entry["keep"])
            self.full.setValue(entry["full"])
            self.describe(name)
        except Exception as exc:
            self.notify(str(exc))

    def describe(self, name):
        state = cmds.getAttr(name+".outStatus")
        if state in ("hold","off"):
            self.notify(tr("{} · 遮罩 {} 点 · 当前混入 {:.1f}%").format(
                tr("启用") if state=="hold" else tr("停用"), hold.info(name)["active"], 100*cmds.getAttr(name+".outMix")))
        else:
            self.notify(state)

    def make_copy(self):
        try:
            time = cmds.currentTime(q=True)
            if int(time)!=time:
                raise ValueError(tr("请指定整数帧。"))
            self.put("guide", hold.sculpt(current(self.refs["source"]), current(self.refs["ref"])))
            self.capture.setValue(int(time))
            self.notify(tr("已创建可雕刻副本。编辑后选点并新建预览。"))
        except Exception as exc:
            self.notify(str(exc))

    def make_preview(self):
        try:
            source, guide, ref = (current(self.refs[k]) for k in ("source","guide","ref"))
            count = cmds.polyEvaluate(source, vertex=True)
            weights = [1.] * count
            if not self.whole.isChecked():
                message = tr("请在来源或目标上选择要修型的顶点。")
                try:
                    ids = selected_vertices(source, count, message)
                except ValueError:
                    ids = selected_vertices(guide, count, message)
                weights = [0.] * count
                for i in ids:
                    weights[i] = 1.
            name = hold.create(source, guide, ref, self.capture.value(), self.keep.value(),
                               self.full.value(), weights, self.mode.currentData())
            self.populate(name)
        except Exception as exc:
            self.notify(str(exc))

    def view(self, kind):
        try:
            mesh = hold.result(current(self.node)) if kind=="result" else current(self.refs[kind])
            self.solo.show(mesh)
            if self.node:
                self.describe(current(self.node))
        except Exception as exc:
            self.notify(str(exc))

    def enable(self):
        try:
            name = current(self.node)
            cmds.setAttr(name+".enabled", not cmds.getAttr(name+".enabled"))
            self.describe(name)
        except Exception as exc:
            self.notify(str(exc))

    def open_review(self):
        try:
            if self.approval:
                self.approval.raise_()
                return
            self.approval = Approval(self, current(self.node))
            self.approval.destroyed.connect(self.closed)
            self.approval.show()
        except Exception as exc:
            self.notify(str(exc))

    def closed(self):
        self.approval = None

    def closeEvent(self, event):
        self.solo.clear()
        super().closeEvent(event)
