"""Maya input events, review lifetime and raster checks for failure sections."""
from maya import cmds
from pyrrha_physics._qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
Point = QtCore.QPoint
PointF = QtCore.QPointF


def wait(window):
    from pyrrha_physics import section
    while window.job or section.Review.live:
        yield 30
    yield 120


def stroke(widget, kind, point, button, buttons):
    event = QtGui.QMouseEvent(kind, PointF(point), PointF(widget.mapToGlobal(point)), button, buttons,
                              Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, event)


def check_color(plot, point, color):
    image = plot.grab().toImage()
    target = QtGui.QColor(color)
    center = (point * image.devicePixelRatio()).toPoint()
    for y in range(center.y()-3, center.y()+4):
        for x in range(center.x()-3, center.x()+4):
            pixel = image.pixelColor(x,y)
            if max(abs(a-b) for a,b in zip(pixel.getRgb(), target.getRgb())) <= 5:
                return
    raise AssertionError((center, target.name(), image.pixelColor(center).name()))


def verify(window, mode):
    from pyrrha_physics.section_plot import CLOTH, TARGET, PROXY
    plot = window.plot
    data = plot.data
    assert data, (window.status.text(), window.status.toolTip())
    assert data["options"]["mode"] == mode and window.mode.currentData() == mode
    assert data["options"]["angleDegrees"] == window.angle.value()
    assert data["options"]["colliderId"] == window.owner.selected()["id"]
    d = data["distanceMm"]
    assert "{:.6f}".format(d) in window.status.text()
    a, b = plot.screen(0., -d/2), plot.screen(0., d/2)
    assert abs((a.y()-b.y())-d*plot.scale()) < 1.e-7
    assert abs(plot.screen(1., 0.).x()-a.x()-plot.scale()) < 1.e-7
    if (a-b).manhattanLength() > 14 * plot.unit():
        check_color(plot, a, TARGET if mode == "tracking" else CLOTH)
        check_color(plot, b, TARGET if mode == "target" else PROXY)
    if mode != "tracking":
        assert "三角面" in plot.identify(a)
        assert "三角面" in plot.identify(b)


def state():
    return (cmds.currentCtx(), cmds.undoInfo(query=True, undoName=True), len(cmds.ls()),
            cmds.ls(selection=True), cmds.currentTime(query=True), cmds.file(query=True, modified=True))


def exercise(root, log, owner, group):
    before = state()
    owner.inspect.click()
    window = owner.section_window
    assert window.isVisible() and window.job
    window.stop.click()
    yield from wait(window)
    assert "取消" in window.status.text() and not window.plot.data
    window.retry.click()
    yield from wait(window)
    verify(window, "target")
    assert window.grab().save(str(root/"section-target.png"))
    plot = window.plot
    p = plot.screen(0, -.5*plot.data["distanceMm"]).toPoint()
    stroke(plot, QtCore.QEvent.MouseMove, p, Qt.NoButton, Qt.NoButton)
    assert "三角面" in window.hover.text()
    wheel = QtGui.QWheelEvent(PointF(p),PointF(plot.mapToGlobal(p)),Point(),Point(0,120), Qt.NoButton,
                              Qt.NoModifier,Qt.NoScrollPhase,False)
    QtWidgets.QApplication.sendEvent(plot, wheel)
    assert plot.zoom > 1
    window.more.click()
    initial = PointF(plot.pan)
    stroke(plot, QtCore.QEvent.MouseButtonPress, p, Qt.LeftButton, Qt.LeftButton)
    stroke(plot, QtCore.QEvent.MouseMove, p+Point(8,18), Qt.NoButton, Qt.LeftButton)
    stroke(plot, QtCore.QEvent.MouseButtonRelease, p+Point(8,18), Qt.LeftButton, Qt.NoButton)
    assert plot.zoom > 2 and plot.pan != initial
    assert window.grab().save(str(root/"section-detail.png"))
    stroke(plot, QtCore.QEvent.MouseButtonDblClick, p, Qt.LeftButton, Qt.LeftButton)
    assert plot.zoom == 1 and plot.pan.isNull()
    window.context.click()
    assert not plot.others
    window.context.click()
    assert plot.others
    window.turn.click()
    yield from wait(window)
    verify(window, "target")
    assert window.grab().save(str(root/"section-turn.png"))
    owner.table.setCurrentItem(group.child(1))
    yield from wait(window)
    verify(window, "proxy")
    assert window.grab().save(str(root/"section-proxy.png"))
    # Multiple requests before the first process returns.
    window.radius.setValue(.25)
    window.angle.setValue(31)
    window.mode.setCurrentIndex(2)
    yield from wait(window)
    verify(window, "tracking")
    assert window.grab().save(str(root/"section-follow.png"))
    window.radius.setValue(12)
    other = 1-owner.report["failedIndex"]
    window.body.setCurrentIndex(other)
    window.body.activated[int].emit(other)
    assert window.index == other and window.body.currentData() == owner.selected()["id"]
    window.mode.setCurrentIndex(1)
    yield from wait(window)
    verify(window, "proxy")
    window.mode.setCurrentIndex(2)
    yield from wait(window)
    assert window.plot.data["distanceMm"] == 0
    assert window.grab().save(str(root/"section-static.png"))
    assert state() == before, (state(), before)
    window.retry.click()
    window.close()
    yield from wait(window)
    log("Verified section markers, zoom, pan, undo state, 90 degree rotation and all three focus modes")


def tracking(root, owner):
    owner.inspect.click()
    window = owner.section_window
    yield from wait(window)
    verify(window, "tracking")
    assert window.grab().save(str(root/"section-tracking.png"))
    window.turn.click()
    assert window.job
