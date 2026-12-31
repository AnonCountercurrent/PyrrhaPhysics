"""Review a specific pair of Maya shape identities before removing a wrap."""
from maya import cmds
from PySide2 import QtWidgets

from .locate import handle, node_name
from .widgets import ButtonRow, button, description
from .i18n import tr


def guidance(error):
    detail = str(error)
    for phrase, action in (("Different material", tr("结果材质与原网格不一致。请先保存并统一两边的材质分配。")),
                           ("vertex edits", tr("结果上有顶点偏移。请先保存这部分修改。")),
                           ("custom attribute", tr("请先保留并移走结果上的自定义属性。")),
                           ("external connection", tr("请先处理下列外部连接，解除不会代为删除。")),
                           ("expected mesh output", tr("请先保存并移走结果上的下游变形或历史。")),
                           ("Unlock", tr("请先核对并解锁相关属性。"))):
        if phrase in detail:
            return action+"\n"+detail
    return tr("无法解除。请核对原网格、结果及连接。\n")+detail


def selection():
    return tuple(cmds.ls(selection=True,long=True) or [])


class ConfirmRemoval(QtWidgets.QWidget):
    def __init__(self,commit,cancel):
        super().__init__()
        self.snapshot = None
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        title = description("解除回绑并恢复原网格")
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        box.addWidget(title)
        self.paths = description()
        self.paths.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Preferred)
        box.addWidget(self.paths)
        box.addWidget(description("保留原网格、蒙皮、动画和材质。驱动衣件与缓存保持不变。"))
        box.addWidget(description("移除所列结果形状、回绑节点及其权重和显示设置。可用 Maya 撤销。"))
        self.notes = description()
        self.notes.setStyleSheet("color: #ffbd82")
        box.addWidget(self.notes)
        self.cancel = button("返回",cancel)
        self.confirm = button("确认解除",commit)
        box.addLayout(ButtonRow(self.cancel,self.confirm))
        self.hide()

    def review(self,node):
        info = cmds.pyrUnbindWrap(node=node,checkOnly=True)
        self.snapshot = (info,[handle(n) for n in [node]+info[:2]],selection())
        self.paths.setText(tr("恢复 {}\n移除 {}\n节点 {}").format(
            info[0].replace("|","\u200b|"),info[1].replace("|","\u200b|"),node))
        self.paths.setToolTip("\n".join(info[:2]))
        notes = []
        if info[2]=="legacy":
            notes.append(tr("早期场景未记录结果 ID。请核实上方形状路径。"))
        if info[3:]:
            notes.append(tr("将断开并保留动画曲线 ") + "、".join(p.split(".")[0] for p in info[3:]))
        self.notes.setText("\n".join(notes))
        self.notes.setVisible(bool(notes))

    def apply(self,node):
        if not self.snapshot:
            raise RuntimeError(tr("请重新选择回绑并检查。"))
        info,refs,previous = self.snapshot
        self.snapshot = None
        if (selection()!=previous or [node_name(ref) for ref in refs]!=[node]+info[:2] or
                cmds.pyrUnbindWrap(node=node,checkOnly=True)!=info):
            raise RuntimeError(tr("对象或选择已变化，请重新核对。"))
        return cmds.pyrUnbindWrap(node=node,resultShape=info[1])
