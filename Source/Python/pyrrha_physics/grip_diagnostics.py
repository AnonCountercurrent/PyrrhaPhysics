"""Mounted brush diagnosis. No apply command and no Maya time navigation."""
from maya import cmds
from maya.api import OpenMaya as om

from . import grip_readout as text, grip_review, grip_contact
from ._qt import QtCore, QtWidgets, shiboken
from .grip_plot import GripPlot, frame
from .i18n import tr, StatusText
from .inspection import InspectionDialog, ReportTable
from .locate import node_name
from .probe_dialog import spin
from .review_process import ERRORS
from .support import add_components
from .widgets import button, combo, description, fields, row


class GripDiagnostics(InspectionDialog):
    def __init__(self, parent):
        node = parent.current()
        source = grip_review.Source(node)
        super().__init__(parent)
        self.source = source
        self.report = self.point = self.job = None
        self.setWindowTitle("抓取诊断…")
        self.header = description()
        self.body.addWidget(self.header)
        self.first = spin(source.start, source.end, parent.first.value())
        self.last = spin(source.start, source.end, parent.last.value())
        self.vertex = spin(0, source.count-1, parent.vertex.value())
        self.collider = combo()
        self.collider.addItem("无", "")
        self.band = spin(0., 1.e6, .5, 3)
        self.body.addLayout(fields(self, ("检查帧段", row(self.first, self.last)),
                                   ("碰撞体 / 表面", self.collider), ("观察带宽 · mm", self.band)))
        self.stats = description()
        self.body.addWidget(self.stats)
        self.filter = combo()
        self.filter.addItem("全部点", "")
        self.filter.addItem("目标偏差", "error")
        for key, label in text.STATUS.items():
            self.filter.addItem(label, key)
        self.body.addLayout(fields(self, ("抓点号", row(self.vertex, self.filter))))
        self.table = ReportTable(5)
        self.body.addWidget(self.table)
        self.plot = GripPlot()
        self.body.addWidget(self.plot)
        self.sample = spin(1, 1, 1)
        self.clock = description()
        self.body.addLayout(fields(self, ("样本", row(self.sample, self.clock))))
        self.detail = description()
        self.body.addWidget(self.detail)
        self.go = button("重新检查", self.refresh)
        self.stop = button("取消检查", self.cancel)
        self.locate = button("临时定位", self.show_vertex)
        self.prepare(self.go, self.stop, self.locate)
        for uid in source.bodies:
            label, _ = grip_contact.collider_label(uid)
            self.collider.addItem(label+" · "+uid[:8], uid)
        if len(source.bodies) == 1:
            self.collider.setCurrentIndex(1)
        self.collider.setEnabled(bool(source.bodies))
        self.table.picked.connect(self._select)
        self.filter.currentIndexChanged.connect(self._table)
        self.plot.picked.connect(lambda i: self.sample.setValue(i+1))
        self.sample.valueChanged.connect(self._sample)
        self.vertex.valueChanged.connect(self._choose)
        for control in (self.first, self.last, self.band):
            control.valueChanged.connect(self.refresh)
        self.collider.currentIndexChanged.connect(self.refresh)
        self.finished.connect(self._abandon)
        self.watch.timeout.connect(self._check)
        self.watch.start()
        self.translate_controls()
        self.refresh()

    def _abandon(self, *_):
        if self.job is not None:
            task, self.job = self.job, None
            task.cancel()
        self.focus.restore()

    def _reset(self, keep=False):
        self._abandon()
        self.stop.setEnabled(False)
        self.locate.setEnabled(False)
        self.plot.display(None, 0)
        self.sample.setEnabled(False)
        for label in (self.stats, self.detail, self.clock):
            label.clear()
        self.point = None
        if not keep:
            self.report = None
            self._table()

    def _expired(self, exc=""):
        self._reset()
        self.watch.stop()
        self.go.setEnabled(False)
        self.inform(StatusText("检查结果已变化，请重新检查。"), exc)

    def _check(self):
        try:
            if not self.source.current() or self.parent().current() != node_name(self.source.channel):
                self._expired()
            elif self.point is not None:
                self._clock()
        except ERRORS as exc:
            self._expired(exc)

    def cancel(self):
        self._reset()
        self.inform(StatusText("已取消检查。"))

    def refresh(self, *_):
        self._submit(False)

    def _select(self, point):
        if point["vertex"] != self.vertex.value():
            self.vertex.setValue(point["vertex"])

    def _choose(self, vertex):
        if self.report and any(p["vertex"] == vertex for p in self.report["points"]):
            self._submit(True)
        else:
            self.refresh()

    def _submit(self, detail):
        self._reset(detail)
        if not self.go.isEnabled():
            return
        try:
            if self.parent().current() != node_name(self.source.channel):
                return self._expired()
            self.band.setEnabled(bool(self.collider.currentData()))
            self.request = self.source.query(self.vertex.value(), self.first.value(), self.last.value(),
                                             self.collider.currentData(), self.band.value(), detail)
            task = grip_review.Review(self.source, self.request)
            self.job = task
            task.finished.connect(self._done)
            self.destroyed.connect(task.cancel)
            self.inform(StatusText("正在校验全部缓存帧…"))
            self.stop.setEnabled(True)
            task.start()
        except ERRORS as exc:
            self._reset()
            self.inform(str(exc))

    def _done(self, error, report):
        if self.sender() is not self.job or not shiboken.isValid(self):
            return
        self.job = None
        self.stop.setEnabled(False)
        try:
            if not report:
                self._reset()
                if "Too many grip points" in error:
                    self.inform(StatusText("请将笔刷缩小到 32768 个点以内。"), error)
                else:
                    self.inform(StatusText("无法完成检查，请核对缓存文件和版本。"), error)
                return
            if self.parent().current() != node_name(self.source.channel):
                return self._expired()
            if self.request["detailOnly"]:
                prior = self.report
                if (not prior or any(prior[k] != report[k] for k in
                        ("jobId", "inputHash", "surface", "pointCount", "substeps", "stride"))
                        or report["points"][0] not in prior["points"]):
                    return self._expired()
                for old, new in zip(prior["timeline"], report["timeline"]):
                    if "nearCount" in old:
                        new["nearCount"] = old["nearCount"]
                report["points"] = prior["points"]
            self.report = report
            self.point = next(p for p in report["points"] if p["vertex"] == report["vertex"])
            self.inform(StatusText("原笔刷中没有这个点。") if self.request["vertex"] != report["vertex"] else "")
            self.vertex.blockSignals(True)
            self.vertex.setValue(report["vertex"])
            self.vertex.blockSignals(False)
            peak = self.point["full"] or self.point["active"]
            self.sample.setEnabled(True)
            self.locate.setEnabled(True)
            self.sample.blockSignals(True)
            self.sample.setMaximum(len(report["timeline"]))
            index = next((i for i, row in enumerate(report["timeline"])
                          if peak and row["step"] == peak["step"]), 0)
            self.sample.setValue(index+1)
            self.sample.blockSignals(False)
            self.translate_controls()
        except ERRORS as exc:
            self._expired(exc)

    def _table(self, *_):
        code = self.filter.currentData()
        def matches(p):
            if not code:
                return True
            if code == "error":
                return p["active"] and p["active"]["mm"] > 0
            if code == "ambiguous":
                return p["ambiguous"] > 0
            return p["reasons"].get(code, 0) > 0
        records = self.report["points"] if self.report else ()
        self.table.update_rows(text.columns(self.report), filter(matches, records), self.point)

    def _clock(self):
        i = self.sample.value()-1
        recorded = frame(self.report, self.report["timeline"][i]["step"])
        self.clock.setText("F{:.12g}   ·   {}  F{:.12g}".format(recorded, tr("当前"), cmds.currentTime(q=True)))

    def _sample(self, *_):
        if self.point is not None:
            i = self.sample.value()-1
            self.plot.display(self.report, i)
            self._clock()
            self.detail.setText(text.detail(self.report, self.point, self.report["timeline"][i]))

    def translate_controls(self):
        s = self.source
        self.header.setText("{}   ·   {}   ·   {}\n{}".format(
            node_name(s.owner), node_name(s.channel), tr("布点采样 · 每帧 {} 次").format(s.rate),
            tr("挂载版本 {} · 使用该版本的目标与权重").format(s.job[:12])))
        self._table()
        if self.point is not None:
            self.stats.setText(text.summary(self.report, self.point))
            self._sample()

    def show_vertex(self):
        if self.point is None:
            return
        try:
            if self.parent().current() != node_name(self.source.channel):
                return self._expired()
            shape = self.source.verify()
            chosen = om.MSelectionList()
            add_components(chosen, shape, [self.point["vertex"]], om.MFn.kMeshVertComponent)
            self.focus.show(chosen)
            self._clock()
        except ERRORS as exc:
            self._expired(exc)
