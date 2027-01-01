"""Send mouse events to the real viewport of an isolated Maya GUI."""
from maya import cmds, OpenMaya as om, OpenMayaUI as ui
from pyrrha_physics._qt import QtCore, QtGui, QtWidgets, QAction, shiboken

from fixture import output
from physical import grid


def canvas():
    panel = "modelPanel4"
    camera = cmds.camera(name="brushCamera", orthographic=True)[0]
    cmds.setAttr(camera + ".translate", 10, 70, 10)
    cmds.setAttr(camera + ".rotateX", -90)
    cmds.setAttr(camera + ".orthographicWidth", 42)
    cmds.modelPanel(panel, edit=True, camera=camera)
    cmds.modelEditor(panel, edit=True, grid=False, headsUpDisplay=False, selectionHiliteDisplay=False,
                     displayAppearance="smoothShaded", manipulators=False, locators=False)
    cmds.setFocus(panel)
    view = ui.M3dView()
    ui.M3dView.getM3dViewFromModelPanel(panel, view)
    return view, shiboken.wrapInstance(int(view.widget()), QtWidgets.QWidget)


def event(widget, action, x, y):
    qt = QtCore.Qt
    kind, button, buttons = {
        "hover": (QtCore.QEvent.MouseMove, qt.NoButton, qt.NoButton),
        "down": (QtCore.QEvent.MouseButtonPress, qt.LeftButton, qt.LeftButton),
        "drag": (QtCore.QEvent.MouseMove, qt.NoButton, qt.LeftButton),
        "up": (QtCore.QEvent.MouseButtonRelease, qt.LeftButton, qt.NoButton)
    }[action]
    pt = QtCore.QPoint(x,y)
    mouse = QtGui.QMouseEvent(kind, QtCore.QPointF(pt), QtCore.QPointF(widget.mapToGlobal(pt)),
                              button, buttons, qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, mouse)


def save(root, view, name):
    image = om.MImage()
    view.readColorBuffer(image, True)
    image.resize(900, int(900 * view.portHeight() / view.portWidth()), False)
    path = (root / (name + ".png")).as_posix()
    image.writeToFile(path, "png")
    frame = QtGui.QImage(path)
    return frame.pixelColor(frame.width()//2, frame.height()//2).red()


def experiment(root, log):
    cmds.file(new=True, force=True)
    yield 650
    transform = grid(21,21,spacing_cm=1)
    cloth = cmds.pyrCreateCloth()
    shape = output()
    cmds.select(shape + ".vtx[220]")
    left = cmds.pyrCreateConstraint(kind="grab")
    cmds.pyrSetWeights(node=left, allVertices=True, value=0.15)
    view, widget = canvas()
    cmds.select(transform)
    yield 650
    log("View {}x{} widget {} {}x{} dpr={} current {}".format(
        view.portWidth(), view.portHeight(), widget.objectName(), widget.width(), widget.height(),
        widget.devicePixelRatioF(),cmds.currentCtx()))
    base = save(root, view, "canvas-0")
    ctx = cmds.pyrPaintContext("pyrWeightContext")
    log("New context " + str(ctx))
    cmds.pyrPaintContext(ctx, edit=True, node=left, mode="replace", radiusCm=4,
                         opacity=1, hardness=0.5, value=1)
    cmds.setToolTo(ctx)
    yield 550
    log("Active " + cmds.currentCtx() + " owner " + cmds.pyrPaintContext(ctx, query=True, node=True))
    assert cmds.currentCtx() == ctx
    x, y = widget.width()//2, widget.height()//2
    event(widget, "hover", x, y)
    yield 350
    dark = save(root, view, "canvas-1")
    before = cmds.getAttr(left + ".weights")
    event(widget, "down", x, y)
    yield 180
    event(widget, "drag", x + widget.width()//10, y)
    yield 350
    light = save(root, view, "canvas-2")
    assert cmds.getAttr(left + ".weights") == before
    event(widget, "up", x + widget.width()//10, y)
    yield 450
    committed = save(root, view, "canvas-3")
    result = cmds.getAttr(left + ".weights")
    log("Centre {} affected {} max {} Undo {}".format(result[220],sum(a != b for a,b in zip(before,result)),
                                                      max(result),cmds.undoInfo(q=True,undoName=True)[:80]))
    assert result[220] == result[224] == 1 and result[0] == 0.15
    cmds.undo()
    yield 450
    assert cmds.getAttr(left + ".weights") == before
    undone = save(root, view, "canvas-undo")
    cmds.redo()
    yield 450
    assert cmds.getAttr(left + ".weights") == result
    cmds.setToolTo("selectSuperContext")
    yield 500
    restored = save(root, view, "canvas-4")
    log("Centre brightness initial / tool / drag / committed / undo / exit " +
        str((base,dark,light,committed,undone,restored)))
    assert base == restored and dark == undone and light == committed and light-dark > 60
    assert cmds.ls(sl=True) == [transform], cmds.ls(sl=True)
    log("Viewport stroke and undo passed")
    yield from palette_checks(root, log, transform, shape, cloth, left, view, widget)


def appearance(shape):
    return (sorted(cmds.listHistory(shape) or []),
            cmds.polyColorSet(shape, query=True, allColorSets=True),
            cmds.getAttr(shape + ".displayColors"),
            sorted(cmds.listConnections(shape, type="shadingEngine") or []),
            tuple(sorted(cmds.ls(dag=True, long=True))))


def palette_checks(root, log, transform, shape, cloth, left, view, widget):
    from pyrrha_physics import manager, menu, paint, scene, tasks
    left = cmds.rename(left, "Left_Grab")
    cmds.select(shape + ".vtx[0]")
    right = cmds.rename(cmds.pyrCreateConstraint(kind="grab"), "Right_Grab")
    for node, name in ((left, "leftWrist"), (right, "rightWrist")):
        ctrl = cmds.spaceLocator(name=name)[0]
        cmds.pyrPickTarget(constraint=node, target=ctrl)
        cmds.pyrSetWeights(node=node, allVertices=True, value=0)
    cmds.pyrSetWeights(node=cloth, allVertices=True, value=0)
    cmds.select(transform)
    baseline = appearance(shape)
    palettes = [item for item in cmds.menu(menu.MENU, query=True, itemArray=True)
                if cmds.menuItem(item, query=True, label=True) == "Paint Weights"]
    assert len(palettes) == 1
    parent = palettes[0]
    menu.paint_menu(parent)
    choices = cmds.menu(parent, query=True, itemArray=True)
    labels = [cmds.menuItem(item, query=True, label=True) for item in choices]
    log("Paint menu " + repr(labels))
    assert any(left in label and "leftWrist" in label for label in labels)
    assert any(right in label and "rightWrist" in label for label in labels)
    item = next(item for item, label in zip(choices,labels) if left in label)
    action = shiboken.wrapInstance(int(ui.MQtUtil.findMenuItem(item)), QAction)
    action.trigger()
    yield 700
    mgr = manager._view
    assert mgr and mgr.tabs.currentIndex() == mgr.CONSTRAINTS
    mgr.setFixedWidth(320)
    mgr.setFixedHeight(790)
    panel = mgr.constraints
    tools = panel.palette
    yield 450
    assert paint.current() == panel.node == left, (paint.current(), panel.node, panel.notice.text())
    assert tools.options.isVisible() and not panel.pick.isVisible()
    tools.radius.setValue(2.5)
    tools.hardness.setValue(0.6)
    yield 350
    mgr.grab().save(str(root / "20-brush.png"))
    x, y = widget.width()//2, widget.height()//2
    d = round(widget.width()/42*5)
    cmds.setFocus("modelPanel4")

    def click(at):
        event(widget, "down", at, y)
        event(widget, "up", at, y)

    def switch(node):
        index = panel.channels.findData(node)
        assert index >= 0
        panel.channels.setCurrentIndex(index)
        panel.channels.activated[int].emit(index)
        assert paint.current() == panel.node == node, (paint.current(), node, panel.notice.text())

    def maps():
        return (cmds.getAttr(left + ".weights"), cmds.getAttr(right + ".weights"),
                cmds.getAttr(cloth + ".followWeights"))

    click(x-d)
    yield 500
    a = maps()
    assert a[0][215] == 1 and a[0][225] == 0 and max(a[1]) == max(a[2]) == 0
    switch(right)
    yield 350
    click(x+d)
    yield 500
    b = maps()
    assert b[0] == a[0] and b[1][225] == 1 and b[1][215] == 0
    cmds.undo()
    yield 400
    assert maps() == a
    cmds.redo()
    yield 450
    assert maps() == b
    log("Two Grab channels and isolated undo OK")
    switch(cloth)
    yield 350
    event(widget, "down", x, y)
    yield 180
    tools.discard.click()
    event(widget, "up", x, y)
    yield 250
    assert maps() == b
    event(widget, "down", x, y)
    yield 180
    for key in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
        QtWidgets.QApplication.sendEvent(widget, QtGui.QKeyEvent(key, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))
    event(widget, "up", x, y)
    yield 350
    assert maps() == b, ("Esc", paint.current(), sum(maps()[2]))
    event(widget, "down", x, y)
    yield 120
    cmds.setToolTo("selectSuperContext")
    yield 380
    assert maps() == b and cmds.ls(sl=True) == [transform]
    log("Cancel button, Esc and tool change discard pending weights")
    cmds.select(shape + ".vtx[220:221]")
    tools.begin.click()
    yield 450
    tools.mask.setChecked(True)
    tools.mode.setCurrentIndex(tools.mode.findData("add"))
    tools.value.setValue(0.7)
    yield 420
    assert paint.current() == cloth, panel.notice.text()
    click(x)
    yield 450
    c = maps()
    assert c[:2] == b[:2] and c[2] == [0]*220 + [0.7]*2 + [0]*219, (sum(c[2]), c[2][220:222])
    tools.value.setValue(-0.2)
    click(x)
    yield 320
    assert all(abs(v-0.5)<1e-8 for v in maps()[2][220:222])
    tools.mode.setCurrentIndex(tools.mode.findData("smooth"))
    click(x)
    yield 400
    assert 0 < maps()[2][220] < 0.5 and sum(maps()[2]) < 1
    assert not tasks.instance().active
    log("Follow, selection mask, add, subtract and smooth OK")
    manager.close()
    yield 500
    mgr = manager.show()
    yield 550
    panel = mgr.constraints
    tools = panel.palette
    assert panel.node == paint.current() == cloth and tools.live and tools.mask.isChecked()
    tools.finish.click()
    yield 350
    assert not paint.current()
    assert appearance(shape) == baseline, (appearance(shape), baseline)
    assert len(cmds.ls(sl=True, flatten=True)) == 2
    log("Manager reopened without losing tool or selection. No appearance/history changes")
    stored = maps()
    cloth = cmds.rename(cloth, "Shirt")
    transform = cmds.rename(transform, "MyCloth")
    cmds.rename("leftWrist", "LeftHand")
    cmds.select(transform)
    yield 600
    menu.paint_node(right)
    yield 450
    assert paint.current() == right and "Shirt" in panel.map_label.text()
    scene_path = (root / "GUI Test" / "paint.ma").as_posix()
    cmds.file(rename=scene_path)
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.file(new=True, force=True)
    yield 600
    assert cmds.currentCtx() != paint.CONTEXT
    cmds.file(scene_path, open=True, force=True)
    yield 600
    assert maps() == stored
    assert scene.target_for(left) == "|LeftHand" and scene.target_for(right) == "|rightWrist"
    menu.paint_node(left)
    yield 500
    assert paint.current() == left
    cmds.delete(left)
    yield 650
    assert cmds.currentCtx() != paint.CONTEXT, cmds.currentCtx()
    assert cmds.getAttr(right + ".weights") == stored[1]
    manager.close()
    log("Renamed cloth/target, save, new, reopen and delete OK")
    yield from large_stroke(root, log)


def large_stroke(root, log):
    from statistics import median
    from time import perf_counter
    from pyrrha_physics import paint, tasks
    cmds.file(new=True, force=True)
    yield 400
    view, widget = canvas()
    if not cmds.contextInfo(paint.CONTEXT, exists=True):
        cmds.pyrPaintContext(paint.CONTEXT)
    transform = cmds.polyPlane(sx=399, sy=249, w=79.8, h=49.8, ch=False)[0]
    cmds.polyTriangulate(transform, constructionHistory=False)
    cmds.setAttr(transform + ".translate", 10, 30, 10)
    cmds.select(transform)
    cloth = cmds.pyrCreateCloth()
    assert int(cmds.pyrValidate()[1]) == 100000
    yield 600
    x, y = widget.width()//2, widget.height()//2
    step = widget.width()//100
    times = []
    t0 = perf_counter()
    cmds.pyrPaintContext(paint.CONTEXT, edit=True, node=cloth, mode="replace", radiusCm=2,
                         opacity=1, hardness=0.5, value=1)
    cmds.setToolTo(paint.CONTEXT)
    setup = (perf_counter()-t0)*1000
    yield 500
    t0 = perf_counter()
    event(widget, "down", x - 34*step, y)
    press = (perf_counter()-t0)*1000
    for i in range(-33,35):
        t0 = perf_counter()
        event(widget, "drag", x+i*step, y)
        times.append((perf_counter()-t0)*1000)
        yield 1
    assert not cmds.getAttr(cloth + ".followTopology")
    light = save(root, view, "canvas-100k")
    t0 = perf_counter()
    event(widget, "up", x + 34*step, y)
    release = (perf_counter()-t0)*1000
    yield 400
    values = cmds.getAttr(cloth + ".followWeights")
    assert len(values) == 100000 and max(values) == 1 and min(values) == 0
    assert not tasks.instance().active and light > 180
    t0 = perf_counter()
    cmds.undo()
    undo = (perf_counter()-t0)*1000
    assert not cmds.getAttr(cloth + ".followTopology")
    yield 400
    dark = save(root, view, "canvas-100k-undo")
    assert light-dark > 60
    log(("100k VP2 {}x{} {} drag events, {} affected. Setup {:.2f}, down {:.2f}, "
         "drag median {:.2f}, p95 {:.2f}, up {:.2f}, undo {:.2f} ms").format(
        view.portWidth(), view.portHeight(), len(times), sum(v > 0 for v in values), setup, press,
        median(times), sorted(times)[int(len(times)*0.95)], release, undo))
    # Capture must discard a pending stroke and receive the known previous map.
    cmds.playbackOptions(minTime=1, maxTime=3)
    event(widget, "down", x, y)
    yield 100
    tasks.instance().start(compare=True)
    assert not paint.current()
    tasks.instance().cancel()
    assert not cmds.getAttr(cloth + ".followTopology")
    log("Capture discarded the pending stroke")
    yield 350
    shape = output()
    parent = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
    cmds.setAttr(parent + ".visibility", False)
    try:
        paint.apply(cloth)
    except RuntimeError as exc:
        assert "Show the simulation output" in str(exc), exc
    else:
        raise AssertionError("Hidden mesh was paintable")
    cmds.setAttr(parent + ".visibility", True)
    cmds.select(parent)
    from maya import mel
    mel.eval("enableIsolateSelect modelPanel4 true")
    cmds.isolateSelect("modelPanel4", addSelected=True)
    group = cmds.isolateSelect("modelPanel4", query=True, viewObjects=True)
    assert group and cmds.sets(parent, isMember=group)
    cmds.pyrPaintContext(paint.CONTEXT, edit=True, node=cloth, mode="replace", radiusCm=2, value=1)
    cmds.setToolTo(paint.CONTEXT)
    yield 400
    event(widget, "down", x, y)
    yield 150
    assert save(root, view, "isolated") > 180 and paint.current() == cloth
    event(widget, "up", x, y)
    yield 400
    assert paint.current() == cloth and max(cmds.getAttr(cloth + ".followWeights")) == 1
    cmds.undo()
    mel.eval("enableIsolateSelect modelPanel4 false")
    yield 550
    event(widget, "down", x, y)
    yield 120
    assert paint.current() == cloth
    cmds.currentTime(2)
    event(widget, "up", x, y)
    yield 550
    assert not paint.current() and not cmds.getAttr(cloth + ".followTopology")
    log("Hidden mesh protection, isolate selection and changing time during a stroke OK")
