"""Settling report for the mounted output, with opt-in frame and vertex navigation."""
from maya import cmds
from PySide2 import QtCore, QtGui, QtWidgets

from .i18n import tr
from . import motion
from .motion_run import Review
from .widgets import button, description, row


def integer(first,last,value):
    box = QtWidgets.QSpinBox()
    box.setRange(first,last)
    box.setValue(value)
    box.setKeyboardTracking(False)
    return box


def distance(value):
    box = QtWidgets.QDoubleSpinBox()
    box.setDecimals(4)
    box.setRange(.0001,1.e6)
    box.setSingleStep(.05)
    box.setValue(value)
    box.setKeyboardTracking(False)
    return box


def span(a,b):
    return str(a) if a==b else "{} – {}".format(a,b)


def values(part):
    tail = part["tail"]
    rows = []
    def field(name,text,action=None,detail=""):
        rows.append((name,text,action,detail))
    def event(name,move):
        if move:
            detail = tr("第 {frame} 帧 · 顶点 {vertex} · {mm:.6g} mm · {mmPerSecond:.6g} mm/s").format(**move)
            field(name,tr("{:.4g} mm  ·  帧 {}").format(move["mm"],move["frame"]),
                  (move["frame"],move["vertex"]),detail)
        else:
            field(name,tr("无"))
    def frame(name,t):
        field(name,str(t) if t is not None else tr("无"),(t,None) if t is not None else None)
    field(tr("末窗"),(tr("连续两窗通过") if part["twoWindows"] else tr("通过")) if tail["passed"] else tr("超限"))
    field(tr("末窗单步 P95 上界"),"{:.4g} mm".format(tail["stepP95Mm"]))
    field(tr("对应平均速率"),"{:.4g} mm/s".format(tail["stepP95MmPerSecond"]))
    field(tr("首尾漂移 P95"),"{:.4g} mm".format(tail["driftP95Mm"]))
    event(tr("末窗峰值"),tail["peak"])
    field(tr("合格窗口"),"{} / {}".format(part["passed"],part["windows"]))
    frame(tr("首次通过帧"),part["firstPass"])
    frame(tr("通过后首次失效"),part["firstReturn"])
    event(tr("最后单点超限"),part["lastOverPeak"])
    event(tr("全段单步峰值"),part["worst"])
    drift = part["fromFirst"]
    field(tr("参考帧"),str(drift["reference"]))
    field(tr("相对首帧 · 最大 P95"),tr("{:.4g} mm  ·  帧 {}").format(drift["maxP95Mm"],drift["p95Frame"]),
          (drift["p95Frame"],None),tr("相对缓存首帧的位移 P95 在第 {} 帧达到最大值。").format(drift["p95Frame"]))
    field(tr("相对首帧 · 末帧 P95"),"{:.4g} mm".format(drift["endP95Mm"]),(tail["end"],None),
          tr("所选区间末帧相对缓存首帧的位移。"))
    for what,key in ((tr("相对首帧 · 峰值"),"peak"),(tr("最大下移"),"drop"),(tr("最大上移"),"rise")):
        change = drift[key]
        if change is None:
            field(what,tr("无"))
        else:
            field(what,tr("{:.4g} mm  ·  帧 {}").format(change["mm"],change["frame"]),
                  (change["frame"],change["vertex"]),
                  tr("第 {frame} 帧 · 顶点 {vertex} · {mm:.6g} mm").format(**change))
    return rows


class MotionTable(QtWidgets.QTreeWidget):
    def keyPressEvent(self,event):
        item = self.currentItem()
        if item and event.key() in (QtCore.Qt.Key_Left,QtCore.Qt.Key_Right):
            step = 1 if event.key()==QtCore.Qt.Key_Right else -1
            last = 1 if self.isColumnHidden(2) else 2
            self.setCurrentItem(item,max(1,min(last,self.currentColumn()+step)))
            event.accept()
            return
        super().keyPressEvent(event)


class MotionDialog(QtWidgets.QDialog):
    def __init__(self,parent,source,label):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("Pyrrha · 缓存停稳检查"))
        self.source,self.versions = source,parent
        self.job,self.report = None,None
        self.stale = False
        layout = QtWidgets.QVBoxLayout(self)
        title = tr("{}   ·   {}   ·   {:,} 点   ·   帧 {}   ·   {:g} fps").format(
            motion.node_name(source.owner),label or source.job[:8],source.count,
            span(source.start,source.end),source.fps)
        self.summary = description(title)
        self.summary.setToolTip(source.relative)
        self.summary.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.summary)
        layout.addWidget(description(tr("选择动作到位后的保持段。仅测量缓存运动，输入一致性与接触需另行核对。")))

        self.form = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(self.form)
        grid.setContentsMargins(0,2,0,2)
        self.first,self.last = [integer(source.start,source.end,t) for t in (source.start,source.end)]
        self.width_box = integer(1,source.end-source.start,min(12,source.end-source.start))
        self.thresholds = [distance(d) for d in (.2,1.,1.)]
        self.selection = QtWidgets.QCheckBox(tr("同时检查所选输出顶点"))
        self.selection.setToolTip(tr("启动检查时读取选区。仍然检查整个缓存。"))
        for i,(field,box) in enumerate(zip(
                (tr("起始帧"),tr("结束帧"),tr("窗口长度（帧间隔）"),tr("单步 P95 上限 (mm)"),tr("单点上限 (mm)"),tr("漂移 P95 上限 (mm)")),
                [self.first,self.last,self.width_box]+self.thresholds)):
            r,c = 2*(i//3),i%3
            grid.addWidget(QtWidgets.QLabel(field),r,c)
            grid.addWidget(box,r+1,c)
            box.valueChanged.connect(self.edited)
        self.selection.toggled.connect(self.edited)
        grid.addWidget(self.selection,4,0,1,3)
        layout.addWidget(self.form)
        self.run = button(tr("开始检查"),self.start)
        self.stop = button(tr("取消检查"),self.stop_review)
        self.stop.hide()
        layout.addLayout(row(self.run,self.stop))
        self.note = description()
        layout.addWidget(self.note)

        self.table = MotionTable()
        self.table.setHeaderLabels([tr("指标"),tr("全衣"),tr("选区")])
        self.table.setColumnHidden(2,True)
        self.table.setRootIsDecorated(False)
        self.table.setAlternatingRowColors(True)
        self.table.setUniformRowHeights(True)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectItems)
        head = self.table.header()
        head.setStretchLastSection(False)
        for col in range(3):
            head.setSectionResizeMode(col,QtWidgets.QHeaderView.Stretch)
        self.table.selectionModel().currentChanged.connect(self.actions)
        self.table.itemClicked.connect(self.actions)
        self.table.itemDoubleClicked.connect(self.locate)
        layout.addWidget(self.table,1)
        self.band = QtWidgets.QComboBox()
        self.band.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.band.setMinimumContentsLength(14)
        self.band.activated[int].connect(self.band_action)
        self.jump = button(tr("定位"),self.locate)
        layout.addLayout(row(self.band,self.jump))
        self.detail = description()
        layout.addWidget(self.detail)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.guard)
        self.timer.start(500)
        self.edited()
        metrics = self.fontMetrics()
        size = QtWidgets.QApplication.desktop().availableGeometry(parent).size()
        self.resize(min(max(540,metrics.horizontalAdvance("模")*37),int(size.width()*.94)),
                    min(max(575,metrics.height()*37),int(size.height()*.91)))

    def edited(self,*_):
        self.report = None
        self.table.clear()
        self.table.setColumnHidden(2,not self.selection.isChecked())
        self.table.setHeaderLabels([tr("指标"),tr("全衣"),tr("选区")])
        self.band.clear()
        self.band.setEnabled(False)
        self.target = None
        self.jump.setText(tr("定位"))
        self.jump.setEnabled(False)
        self.detail.setText(tr("选中带帧号的数据可以定位。检查本身不改变时间和选择。"))
        width = self.width_box.value()
        self.note.setText(tr("每窗含 {} 帧，跨度 {:.4g} 秒。").format(width+1,width/self.source.fps))
        self.guard()

    def guard(self):
        if self.stale:
            return
        panel = self.versions
        known = (panel.fingerprint and panel.checked_backend==panel.backends.get(self.source.relative)
                 and panel.fingerprint!=self.source.input_hash)
        if known or not self.source.current():
            self.stale = True
            self.run.setEnabled(False)
            self.form.setEnabled(False)
            self.band.setEnabled(False)
            self.jump.setEnabled(False)
            self.timer.stop()
            self.stop_review()
            self.note.setText(tr("当前输入已变更，请重新核对或求解。") if known else tr(motion.STALE))
            return
        self.run.setEnabled(not self.job and not panel.controller.active)
        self.jump.setEnabled(bool(self.report and self.target and not panel.controller.active
                                  and not cmds.play(query=True,state=True)))

    def start(self):
        self.guard()
        if not self.run.isEnabled():
            return
        self.edited()
        try:
            req = self.source.request(self.first.value(),self.last.value(),self.width_box.value(),
                                      [field.value() for field in self.thresholds],self.selection.isChecked())
            self.job = Review(self.source,req)
            self.job.progress.connect(self.progress)
            self.job.finished.connect(self.complete)
            self.destroyed.connect(self.job.cancel)
            self.form.setEnabled(False)
            self.run.setEnabled(False)
            self.stop.setEnabled(True)
            self.stop.show()
            self.note.setText(tr("正在启动停稳检查…"))
            self.job.start()
        except motion.ERRORS as exc:
            self.complete(tr("无法开始检查。")+str(exc),None)

    def progress(self,message):
        if not self.stale and self.job and not self.job.stopping:
            self.note.setText(message)

    def stop_review(self,*_):
        if self.job:
            self.job.cancel()
            self.stop.setEnabled(False)
            if not self.stale:
                self.note.setText(tr("正在取消…"))

    def done(self,result):
        self.timer.stop()
        self.stop_review()
        super().done(result)

    def complete(self,error,result):
        self.stop.hide()
        self.job = None
        self.guard()
        if self.stale:
            return
        self.form.setEnabled(True)
        if error or not result:
            self.note.setText(error or tr("未取得完整报告。"))
            return
        self.report = result
        self.note.setText(tr("末窗为第 {} 帧。下方区间按窗口结束帧统计。").format(
            span(result["endFrame"]-result["intervals"],result["endFrame"])))
        sides = [(tr("全衣"),result["whole"])]
        if result["selection"]:
            sides.append((tr("选区"),result["selection"]))
        self.table.setHeaderLabels([tr("指标")]+[tr("{} · {:,} 点").format(k,v["vertices"]) for k,v in sides])
        self.band.addItem(tr("查看合格的结束帧区间"))
        for col,(label,part) in enumerate(sides,1):
            for index,(name,text,target,detail) in enumerate(values(part)):
                if col==1:
                    row_item = QtWidgets.QTreeWidgetItem([name])
                    row_item.setSizeHint(0,QtCore.QSize(0,round(self.fontMetrics().height()*1.45)))
                    self.table.addTopLevelItem(row_item)
                item = self.table.topLevelItem(index)
                item.setText(col,text)
                item.setTextAlignment(col,int(QtCore.Qt.AlignRight|QtCore.Qt.AlignVCenter))
                item.setToolTip(col,detail or text)
                if target:
                    item.setData(col,QtCore.Qt.UserRole,target)
                    item.setForeground(col,QtGui.QColor("#9fd4ff"))
                if index==0:
                    color = "#9cdda3" if part["tail"]["passed"] else "#ffbf81"
                    item.setForeground(col,QtGui.QColor(color))
            total = part["runs"]
            for first,last in reversed(part["passingEnds"]):
                self.band.addItem("{} · {}{}".format(label,span(first,last),
                                    tr("（最近 64 段）") if total>64 else ""),(last,None))
        self.band.setEnabled(self.band.count()>1)
        self.table.setCurrentItem(self.table.topLevelItem(9),1)
        self.table.scrollToTop()
        self.actions()

    def prepare(self,target,text):
        self.target = target
        self.jump.setText((tr("跳帧并选点") if target[1] is not None else tr("定位帧")) if target else tr("定位"))
        self.detail.setText(text)
        self.guard()

    def band_action(self,index):
        target = self.band.itemData(index)
        if target:
            self.table.setCurrentItem(None)
            self.band.setCurrentIndex(index)
            self.prepare(target,tr("定位到该段最后一个合格的窗口结束帧 {}。").format(target[0]))
        else:
            self.actions()

    def actions(self,*_):
        if not self.report:
            return
        item,col = self.table.currentItem(),self.table.currentColumn()
        if not item or col<1:
            self.prepare(None,tr("请选择标有帧号的数值或合格区间。"))
            return
        self.band.setCurrentIndex(0)
        target = item.data(col,QtCore.Qt.UserRole)
        detail = item.toolTip(col) if target else tr("请选择标有帧号的数值或合格区间。")
        if target and target[1] is None and detail==item.text(col):
            detail = tr("定位到窗口结束帧 {}。").format(target[0])
        self.prepare(target,detail)

    def locate(self,*_):
        self.guard()
        if self.jump.isEnabled():
            try:
                self.source.locate(*self.target)
            except motion.ERRORS as exc:
                self.detail.setText(str(exc))
