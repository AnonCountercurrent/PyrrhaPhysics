"""Installed diagnostics on a real mounted pair, including stale parent and cache."""
import json
from maya import cmds
from inspection_fixture import languages, run, state, tick
from grip_test import mount, prepare, solve


def plot_samples():
    from pyrrha_physics.grip_plot import GripPlot

    # The collider was sampled less often than the cloth. Do not connect
    # isolated observations, including those on either side of a missing pose.
    plot = GripPlot()
    report = dict(start=-2, substeps=2, timeline=[
        dict(step=i, strength=1., **({"contact": {"gapMm": i-2.}} if not i%2 else {}))
        for i in range(5)])
    plot.resize(525, 310)
    plot.display(report, 2)
    plot.grab()
    traces = plot.traces
    assert not traces[0].path.isEmpty() and not traces[1].markers
    assert traces[2].path.isEmpty()
    assert [p is not None for p in traces[2].points] == [True, False, True, False, True]
    assert traces[2].points[2].y() == traces[2].y(0.)
    plot.display(report, 3)
    plot.grab()
    assert plot.traces is traces and plot.traces[2].points[plot.index] is None
    plot.resize(835, 310)
    plot.grab()
    assert plot.traces[0].points[-1].x() > traces[0].points[-1].x()
    single = dict(report, timeline=report["timeline"][:1])
    plot.display(single, 0)
    plot.grab()
    assert len(plot.traces[0].points) == 1 and plot.traces[0].path.isEmpty()
    assert plot.traces[0].points[0].x() == plot.width()/2
    # Long windows should not rasterize again when only the cursor moves.
    from pyrrha_physics._qt import QtGui
    dense = dict(start=0, substeps=1, timeline=[
        dict(step=i, strength=1., errorMm=float(i%7)) for i in range(4096)])
    plot.display(dense, 0)
    first = plot.grab().toImage()
    layer = plot.layer
    assert layer is not None
    plot.display(dense, 4095)
    assert first != plot.grab().toImage() and plot.layer is layer
    assert len(plot.traces[1].points) == 4096 and not plot.traces[2].markers
    palette = plot.palette()
    dark = palette.base().color().lightness() < 130
    palette.setColor(QtGui.QPalette.Base, QtGui.QColor("white" if dark else "black"))
    plot.setPalette(palette)
    plot.grab()
    assert plot.layer is not None and plot.layer is not layer
    before = plot.layer
    plot.resize(460, 310)
    plot.grab()
    assert plot.layer is not before
    plot.display(report, 0)
    plot.grab()
    assert plot.layer is None and len(plot.traces[0].points) == 5
    plot.display(None, 0)
    assert plot.traces is None and plot.layer is None
    plot.close()


def test(project):
    from pyrrha_physics import grip, scene
    from pyrrha_physics._qt import QtCore, QtWidgets
    from pyrrha_physics.grip_diagnostics import GripDiagnostics
    from pyrrha_physics.review_process import ReadOnlyReview

    plot_samples()
    nodes, grab, _, tip = prepare()
    args, live = grip.inspect(grab, 203, 29, 46)
    cmds.pyrGripStudy(grab, json.dumps(dict(args, apply=live["patch"]["token"])))
    shot = solve(nodes)
    mount(shot, nodes)
    cache = scene.cache_for(nodes[0])
    uid = cmds.ls(tip, uuid=True)[0]
    panel = QtWidgets.QWidget()
    panel.node, panel.cloth = grab, nodes[0]
    panel.channel_id = cmds.ls(grab, uuid=True)[0]
    parent = grip.GripDialog(panel)
    parent.first.setValue(29)
    parent.last.setValue(46)
    parent.vertex.setValue(203)
    before = state()
    dlg = GripDiagnostics(parent)
    dlg.show()
    tick(lambda: dlg.job is None)
    assert dlg.report, dlg.notice.toolTip()
    dlg.collider.setCurrentIndex(dlg.collider.findData(uid))
    tick(lambda: dlg.job is None)
    summary = dlg.report
    assert summary["vertex"] == 203 and summary["jobId"] == shot.jobs[0]
    assert summary["surfaceSamples"] == 18 and summary["pointCount"] == live["patch"]["vertices"] > 1
    sample = dlg.sample.value()
    def check():
        assert dlg.report is summary and dlg.job is None and dlg.sample.value() == sample
        assert dlg.collider.currentData() == uid and dlg.vertex.value() == 203 and dlg.band.value() == .5
        assert dlg.first.value() == 29 and dlg.last.value() == 46 and state() == before
    languages(dlg, check)
    dlg.table.sortByColumn(0, QtCore.Qt.DescendingOrder)
    chosen = next(p for p in dlg.table.rows.records if p["vertex"] != 203)
    dlg.table.selectRow(dlg.table.rows.records.index(chosen))
    tick(lambda: dlg.job is None)
    assert dlg.point == chosen and dlg.report["points"] is summary["points"]
    dlg.show_vertex()
    assert cmds.ls(sl=True)[0].endswith(".vtx[{}]".format(chosen["vertex"]))
    dlg.focus.restore()
    assert state() == before
    dlg.show_vertex()
    cmds.select(grab)
    dlg.focus.restore()
    assert cmds.ls(sl=True) == [grab]
    dlg.refresh()
    dlg.cancel()
    tick(lambda: not ReadOnlyReview.live)
    assert dlg.job is None and dlg.report is None
    dlg.first.setValue(31)
    dlg.first.setValue(29)
    dlg.last.setValue(42)
    dlg.last.setValue(46)
    tick(lambda: not ReadOnlyReview.live)
    assert dlg.report["request"]["last"] == 46 and dlg.report["request"]["first"] == 29
    dlg.show_vertex()
    panel.node = nodes[0]
    dlg._check()
    assert not dlg.report and not dlg.go.isEnabled() and cmds.ls(sl=True) == [grab]
    dlg.close()
    panel.node = grab
    dlg = GripDiagnostics(parent)
    dlg.show()
    tick(lambda: dlg.job is None)
    assert dlg.report
    dlg.show_vertex()
    cmds.setAttr(cache+".enabled", False)
    dlg._check()
    assert not dlg.report and not dlg.go.isEnabled() and cmds.ls(sl=True) == [grab]
    dlg.close()
    parent.close()
    panel.close()
    tick(lambda: not ReadOnlyReview.live)


if __name__ == "__main__":
    run(test)
