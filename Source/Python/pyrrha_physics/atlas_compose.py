"""Choose explicit project poses, then review native results before publication."""
from ._qt import QtCore, QtWidgets

from . import atlas
from .i18n import tr
from .widgets import button, description, row


def table(columns, stretch=0):
    view = QtWidgets.QTableWidget(0, columns)
    view.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    view.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
    view.verticalHeader().hide()
    view.verticalHeader().setMinimumSectionSize(18)
    view.verticalHeader().setDefaultSectionSize(max(26, view.fontMetrics().height()+10))
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setWordWrap(False)
    view.setMinimumHeight(74)
    view.setTabKeyNavigation(False)
    head = view.horizontalHeader()
    head.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
    head.setSectionResizeMode(stretch, QtWidgets.QHeaderView.Stretch)
    head.setMinimumSectionSize(max(56, view.fontMetrics().horizontalAdvance("000000")+12))
    return view


def cell(view, i, k, value, tip="", editable=False):
    item = QtWidgets.QTableWidgetItem(str(value))
    if not editable:
        item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
    item.setTextAlignment(QtCore.Qt.AlignCenter)
    item.setSizeHint(QtCore.QSize(min(210, view.fontMetrics().horizontalAdvance(str(value))+20),
                                 view.fontMetrics().height()+8))
    item.setToolTip(tip or str(value))
    view.setItem(i, k, item)
    return item


def pose_info(p):
    return tr("批次  {}\n接收形状  {}\n原始形状  {}\n"
            "{}   {} × {}   RGB{}   扩边 {} px   绿通道{}\n"
            "覆盖 {:,}    非正 Z {:,}    超距 {:,}    扩边争用 {:,}\n"
            "快照  {}\n烘焙  {}").format(
        p.id, p.shape, p.nodes[0], p.uv, p.width, p.height, p.bits, p.padding,
        tr("翻转") if p.green else tr("原向"), p.covered, p.back, p.beyond, p.contested, p.snapshot, p.batch)


class Compose(QtWidgets.QWidget):
    def __init__(self, owner):
        super().__init__()
        self.host = owner
        self.items = []
        self.catalog = self.visible = ()
        self.approved = None
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("筛选批次、接收形状、帧号或 UV")
        self.recent = button("上次烘焙", self.last_bake)
        self.recent.setToolTip("按当前 Maya 会话中最近一次成功烘焙的编号筛选")
        self.pool = table(8)
        self.name = QtWidgets.QLineEdit()
        self.add = button("加入图层", self.insert)
        self.layers = table(7, 1)
        self._headers()
        self.up = button("上移", lambda: self.move(-1))
        self.down = button("下移", lambda: self.move(1))
        self.remove = button("移除", self.drop)
        self.allow = QtWidgets.QCheckBox("已确认不同节点对应同一衣件")
        self.allow.setToolTip("仍须通过布局、UV、材质对应和每帧原图核验。")
        self.info = description()
        self.info.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.info.setMinimumWidth(350)
        self.check = button("检查图层", self.inspect)
        self.publish = button("确认发布", self.confirm)
        self.details = button("检查明细", self.show_report)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(row(self.search, self.recent))
        layout.addWidget(self.pool, 3)
        layout.addLayout(row(self.name, self.add))
        layout.addWidget(self.layers, 2)
        order = row(self.allow, self.up, self.down, self.remove)
        order.setStretch(0, 1)
        layout.addLayout(order)
        layout.addWidget(self.info)
        layout.addLayout(row(self.check, self.details, self.publish))
        self.search.textChanged.connect(self.filter)
        self.name.textChanged.connect(self.controls)
        self.pool.itemSelectionChanged.connect(self.controls)
        self.layers.itemSelectionChanged.connect(self.controls)
        self.layers.itemChanged.connect(self.rename)
        self.allow.toggled.connect(self.changed)
        self.changed()

    def _headers(self):
        self.pool.setHorizontalHeaderLabels([tr("批次"), tr("接收形状"), tr("帧号"), "UV", tr("尺寸 / 位深"),
                                             tr("覆盖"), tr("非正 Z"), tr("超距")])
        self.layers.setHorizontalHeaderLabels([tr("用途"), tr("姿势名 · 双击编辑"), tr("批次"), tr("帧号"),
                                               tr("非正 Z"), tr("近反向"), tr("翻面")])

    def translate_controls(self):
        self._headers()
        # Rebuilding a table would throw away the editor, selection and review.
        # Even changing a tooltip can emit itemChanged on an editable name.
        for view, poses in ((self.pool, self.visible), (self.layers, [p for p, _ in self.items])):
            blocked = view.blockSignals(True)
            try:
                for i, pose in enumerate(poses):
                    tip = pose_info(pose)
                    for column in range(view.columnCount()):
                        view.item(i, column).setToolTip(tip)
                    if view is self.layers:
                        view.item(i, 0).setText(self._role(i))
            finally:
                view.blockSignals(blocked)
        self._hint()

    def reset(self):
        self.items = []
        self.search.clear()
        self.name.clear()
        self.allow.setChecked(False)
        self.load(())
        self.changed()

    def load(self, candidates):
        self.catalog = candidates
        self.filter()
        if any(p not in candidates for p, _ in self.items):
            self.changed()
        self.controls()

    def filter(self, *_):
        key = self.search.text().strip().casefold()
        self.visible = [p for p in self.catalog if key in
                        " ".join((p.id, p.shape, str(p.frame), p.uv)).casefold()]
        view = self.pool
        view.blockSignals(True)
        view.setRowCount(0)
        view.setRowCount(len(self.visible))
        for i, p in enumerate(self.visible):
            tip = pose_info(p)
            for col, value in enumerate((p.id[:10], p.shape[:8], p.frame, p.uv,
                                         "{}×{} / {}".format(p.width, p.height, p.bits),
                                         p.covered, p.back, p.beyond)):
                cell(view, i, col, value, tip)
        view.blockSignals(False)
        self.controls()

    def last_bake(self):
        path = self.host.controller.bake.output
        if path:
            self.search.setText(path.parent.name)
            if not self.visible:
                self.host.scan()

    def insert(self):
        i = self.pool.currentRow()
        if i < 0:
            return
        p = self.visible[i]
        label = self.name.text().strip()
        if p.bits != 16 or p.contested:
            self.host.notice_key("需要 RGB16 贴图，请先处理扩边争用。")
            return
        if any(p == chosen or label == name for chosen, name in self.items):
            self.host.notice_key("姿势名和来源帧均不能重复。")
            return
        self.allow.setChecked(False)
        self.items.append((p, label))
        self.name.clear()
        self.changed()
        self.layers.selectRow(len(self.items)-1)

    def move(self, step):
        i = self.layers.currentRow()
        if i >= 0 and 0 <= i+step < len(self.items):
            self.items.insert(i+step, self.items.pop(i))
            self.changed()
            self.layers.selectRow(i+step)

    def drop(self):
        i = self.layers.currentRow()
        if i >= 0:
            self.allow.setChecked(False)
            self.items.pop(i)
            self.changed()
            if self.items:
                self.layers.selectRow(min(i, len(self.items)-1))

    def rename(self, item):
        if item.column() == 1:
            i = item.row()
            self.items[i] = self.items[i][0], item.text()
            self.changed()

    def distinct(self):
        return len({p.nodes for p, _ in self.items}) > 1

    def changed(self, *_):
        self.approved = None
        self.render()
        self.host.notice("")
        self.controls()

    def _role(self, index):
        return tr("图层 {}").format(index) if index else tr("中立")

    def _hint(self):
        self.name.setPlaceholderText(tr("输入姿势名") if self.items else tr("先为中立姿势命名"))
        if any(p not in self.catalog for p, _ in self.items):
            text = tr("所选批次已变或缺失，请移除后重新选择。")
        elif self.matches():
            report = self.host.job.report
            text = tr("实测覆盖 {:,}  ·  扩边 {:,}  ·  包体 {:.2f} MiB  ·  {}").format(
                report["covered"], report["padded"], report["archiveBytes"]/(1 << 20),
                tr("跨节点") if report["distinctNodes"] else tr("同一组节点"))
        elif self.distinct():
            text = tr("来源节点不同，请核实绑定、衣件、接收形状与区域，再确认对应关系。")
        else:
            text = tr("首行为中立层，按全图组装。悬停查看来源和摘要。")
        self.info.setText(text)

    def render(self, report=None):
        view = self.layers
        selected = view.currentRow()
        view.blockSignals(True)
        view.setRowCount(0)
        view.setRowCount(len(self.items))
        for i, (p, label) in enumerate(self.items):
            risk = report["poses"][i]["rotation"] if report else None
            pole = risk["nearAntipode"] if risk else "—"
            side = risk["sideChanged"] if risk else "—"
            for k, value in enumerate((self._role(i), label, p.id[:10], p.frame,
                                       p.back, pole, side)):
                cell(view, i, k, value, pose_info(p), k == 1)
        if 0 <= selected < len(self.items):
            view.selectRow(selected)
        view.blockSignals(False)
        self._hint()

    def selection(self):
        return atlas.Selection(self.items, allow_distinct_nodes=self.allow.isChecked())

    def inspect(self):
        self.approved = None
        self.host.submit(lambda: self.host.controller.inspect_atlas(self.selection()))

    def matches(self):
        job = self.host.job
        return bool(self.approved and self.approved == job.review and job.ready() and
                    job.request.poses == tuple(self.items) and
                    job.request.allow_distinct_nodes == self.allow.isChecked())

    def confirm(self):
        if self.matches():
            self.host.submit(lambda: self.host.controller.publish_atlas(self.approved))

    def reviewed(self):
        job = self.host.job
        self.approved = job.review
        if not self.matches() or job.request.regions != ("All",):
            self.approved = None
            self.controls()
            return
        self.render(job.report)
        self.controls()

    def show_report(self):
        if self.matches():
            self.host.show_details(tr("图层来源与风险"), self.host.job.report)

    def controls(self, *_):
        busy = self.host.controller.active
        n, i = len(self.items), self.layers.currentRow()
        self.up.setEnabled(0 < i < n)
        self.down.setEnabled(0 <= i < n-1)
        self.remove.setEnabled(0 <= i < n)
        self.add.setEnabled(n < 65 and self.pool.currentRow() >= 0 and bool(self.name.text().strip()))
        output = self.host.controller.bake.output
        self.recent.setEnabled(bool(output and self.host.key and self.host.key[0] in output.parents))
        self.check.setEnabled(not busy and n > 1 and all(p in self.catalog for p, _ in self.items)
                              and (not self.distinct() or self.allow.isChecked()))
        ready = not busy and self.matches()
        self.publish.setEnabled(ready)
        self.details.setEnabled(ready)
