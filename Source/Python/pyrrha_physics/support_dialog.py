"""A one-frame snapshot of contact candidates and rigid equilibrium."""
from PySide2 import QtCore, QtWidgets

from . import scene, support
from .i18n import tr
from .widgets import button, description, row


class SupportDialog(QtWidgets.QDialog):
    def __init__(self, parent, controller, info):
        super().__init__(parent)
        self.controller = controller
        self.location = support.Location(info)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.resize(max(640,self.fontMetrics().horizontalAdvance("模")*46),self.fontMetrics().height()*22)
        layout = QtWidgets.QVBoxLayout(self)
        self.summary = description()
        self.detail = description()
        self.layers = description()
        self.note = description()
        self.table = QtWidgets.QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setAlternatingRowColors(True)
        self.table.setUniformRowHeights(True)
        self.table.setColumnCount(6)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        head = self.table.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(0,QtWidgets.QHeaderView.Stretch)
        for i in range(1,6):
            head.setSectionResizeMode(i,QtWidgets.QHeaderView.ResizeToContents)
        for widget in (self.summary,self.detail,self.table,self.note,self.layers):
            layout.addWidget(widget)
        self.closest = button("",lambda:self.select("faces"))
        self.band = button("",lambda:self.select("candidates"))
        self.bad = button("",lambda:self.select("unsupported"))
        self.nearest = button("",lambda:self.select("self"))
        layout.addLayout(row(self.closest,self.band))
        layout.addLayout(row(self.nearest,self.bad))
        self.hint = description()
        self.hint.hide()
        layout.addWidget(self.hint)
        self.reload = button("",self.recheck)
        self.done_button = button("",self.close)
        layout.addLayout(row(self.reload,self.done_button))
        self.translate()
        self.populate()
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.guard = QtCore.QTimer(self)
        self.guard.timeout.connect(self.update_actions)
        self.guard.start(400)

    def translate(self):
        self.setWindowTitle(tr("Pyrrha · {} · 初始承托").format(self.location.info["cloth"]))
        self.table.setHeaderLabels([tr("接触对象"),tr("间距 mm"),tr("半径和 mm"),tr("余量 mm"),
                                    tr("候选点"),tr("估计 Y 力 N")])
        self.note.setText(tr("候选点位于接触带内。估计值只平衡各片的合力和力矩，未计摩擦。实际接触力请在解算后查看。"))
        self.closest.setText(tr("选择双方最近面"))
        self.band.setText(tr("选择衣服候选点"))
        self.bad.setText(tr("选择承托不足的衣片"))
        self.nearest.setText(tr("选择衣服自身最近面"))
        self.reload.setText(tr("重新检查承托"))
        self.done_button.setText(tr("关闭"))
        self.labels()

    def labels(self):
        info = self.location.info
        self.summary.setText(tr("起始帧 {} · 固定点 {} · 软目标 {}\n{}").format(
            info["start"],info["pins"],info["drives"],support.summary(info)))
        self.detail.setVisible(info["clear"])
        check = info.get("self",{})
        self.layers.setVisible(bool(check))
        if check:
            text = tr("自碰撞 · {:.4g} mm 内有 {} 对不共享顶点的面").format(
                check["rangeMm"],check["pairs"])
            if check["pairs"]:
                text += tr(" · 最近余量 {:.5g} mm").format(check["marginMm"])
            self.layers.setText(text)
        if info["clear"]:
            text = tr("质量 {:.3f} g · 重力 Y {:.5f} N · 激活距离 {:.3f} mm").format(
                1000*info["massKg"],info["gravityForceY"],info["activationMm"])
            if info.get("fixedReactionY") is not None and info["pins"]:
                text += tr("\n固定点估计支反力 Y {:.5f} N").format(info["fixedReactionY"])
            self.detail.setText(text)

    def populate(self):
        self.table.clear()
        self.labels()
        info = self.location.info
        for index,body in sorted(enumerate(info["bodies"]),key=lambda pair:pair[1]["marginMm"]):
            text = [body["collider"]]
            text.extend("{:.6g}".format(body[k]) for k in ("gapMm","requiredMm","marginMm"))
            text.append(str(body.get("candidates","—")))
            text.append("{:.5f}".format(body["reactionY"]) if "reactionY" in body else "—")
            item = QtWidgets.QTreeWidgetItem(text)
            item.setData(0,QtCore.Qt.UserRole,index)
            item.setToolTip(0,body["source"])
            for col in range(1,len(text)):
                item.setTextAlignment(col,int(QtCore.Qt.AlignRight|QtCore.Qt.AlignVCenter))
            self.table.addTopLevelItem(item)
        first = self.table.topLevelItem(0)
        self.table.setVisible(bool(first))
        if first:
            self.table.setCurrentItem(first)
        self.update_actions()

    def index(self):
        item = self.table.currentItem()
        return item.data(0,QtCore.Qt.UserRole) if item else None

    def update_actions(self):
        idle = not self.controller.active
        valid = idle and self.location.current()
        info = self.location.info
        index = self.index()
        has_body = index is not None and index<len(info["bodies"])
        self.closest.setEnabled(valid and has_body)
        self.band.setEnabled(valid and has_body and bool(info["bodies"][index].get("candidates")))
        self.bad.setVisible(bool(info.get("unsupported")))
        self.bad.setEnabled(valid and bool(info.get("unsupported")))
        has_pair = bool(info.get("self",{}).get("pairs"))
        self.nearest.setVisible(has_pair)
        self.nearest.setEnabled(valid and has_pair)
        self.reload.setEnabled(idle)
        if not valid and idle:
            self.hint.setText(tr("场景或衣件已变更，请重新检查。"))
            self.hint.show()

    def select(self,kind):
        if self.controller.active:
            return
        try:
            self.location.select(kind,self.index())
            self.hint.hide()
        except (RuntimeError,ValueError,TypeError,IndexError) as exc:
            self.hint.setText(scene.guidance(str(exc)))
            self.hint.show()

    def recheck(self):
        if self.controller.active:
            return
        try:
            self.location = support.Location(support.inspect(scene.current()))
            self.hint.hide()
            self.translate()
            self.populate()
        except (RuntimeError,ValueError) as exc:
            self.hint.setText(scene.guidance(str(exc)))
            self.hint.show()
