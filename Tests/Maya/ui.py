"""Event-driven acceptance in a dedicated Maya GUI launched by run_gui.ps1."""
import json
import os
from pathlib import Path
import sys
import time
import traceback

from maya import cmds, mel, OpenMayaUI
from pyrrha_physics._qt import QtCore, QtWidgets, QAction, shiboken

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import swatch, only, output, height

root = Path(os.environ["PYRRHA_GUI_OUTPUT"])
start_time = time.monotonic()


def log(event):
    with (root / "steps.log").open("a", encoding="utf-8") as file:
        file.write("{:6.2f}  {}\n".format(time.monotonic()-start_time, event))


def undo_state(label):
    name = cmds.undoInfo(q=True, undoName=True)
    log("{} enabled={} empty={} command={!r}".format(
        label, cmds.undoInfo(q=True, state=True), cmds.undoInfo(q=True, undoQueueEmpty=True), name))
    return name


def screenshot(widget, name):
    image = widget.grab()
    assert image.save(str(root / (name + ".png")))
    log("{} {}x{} dpr={}".format(name, image.width(), image.height(), image.devicePixelRatio()))


def trigger(label):
    from pyrrha_physics import menu
    for item in cmds.menu(menu.MENU, q=True, itemArray=True) or []:
        if cmds.menuItem(item, q=True, label=True) == label:
            full = "MayaWindow|" + menu.MENU + "|" + item.split("|")[-1]
            pointer = OpenMayaUI.MQtUtil.findMenuItem(full) or OpenMayaUI.MQtUtil.findMenuItem(item)
            assert pointer, full
            action = shiboken.wrapInstance(int(pointer), QAction)
            if label == "Physics Manager":
                assert cmds.menuItem(item, q=True, image=True) == menu.MANAGER_ICON
                # Maya resolves the icon when it first lays out the menu.
                owners = (action.associatedObjects() if hasattr(action, "associatedObjects")
                          else action.associatedWidgets())
                parent = next(w for w in owners if isinstance(w, QtWidgets.QMenu))
                parent.ensurePolished()
                parent.adjustSize()
                assert not action.icon().pixmap(16, 16).isNull()
            action.trigger()
            return
    raise AssertionError("No menu action: " + label)


def trigger_submenu(parent, label):
    from pyrrha_physics import menu
    for item in cmds.menu(menu.MENU, q=True, itemArray=True) or []:
        if cmds.menuItem(item, q=True, label=True) != parent:
            continue
        for child in cmds.menu(item, q=True, itemArray=True) or []:
            if cmds.menuItem(child, q=True, label=True) == label:
                pointer = OpenMayaUI.MQtUtil.findMenuItem(child)
                assert pointer, child
                shiboken.wrapInstance(int(pointer), QAction).trigger()
                return
    raise AssertionError("Missing submenu " + label)


def manager_button():
    items = cmds.shelfLayout("Custom", q=True, childArray=True) or []
    matches = [item for item in items if cmds.shelfButton(item, exists=True)
               and cmds.shelfButton(item, q=True, label=True) == "Pyrrha Physics"]
    assert len(matches) == 1, matches
    return matches[0]


def check_manager_command():
    from pyrrha_physics import manager
    assert manager._view is None
    cmds.pyrrha_physics_tools()
    yield 500
    view = manager._view
    assert view and view.isVisible()
    cmds.pyrrha_physics_tools()
    mel.eval("pyrrha_physics_tools;")
    yield 250
    assert manager._view is view and view.isVisible()
    manager.close()
    yield 300
    assert not cmds.workspaceControl(manager.CONTROL, exists=True)
    mel.eval("pyrrha_physics_tools;")
    yield 500
    assert manager._view is not view and manager._view.isVisible()
    manager.close()
    yield 300
    log("pyrrha_physics_tools opened, reused and reopened the Manager from Python and MEL")


def check_manager_icon(view):
    from pyrrha_physics import manager
    # PySide6 can expose different Python wrappers for the same Maya window.
    main_pointer = int(OpenMayaUI.MQtUtil.mainWindow())
    main = view.window()
    original = main.windowIcon().cacheKey()
    assert shiboken.getCppPointer(view.window())[0] == main_pointer
    assert view.emblem.isVisible()
    assert view.emblem.pixmap().hasAlphaChannel()
    assert view.emblem.geometry().right() < view.heading.x()
    cmds.workspaceControl(manager.CONTROL, edit=True, floating=True)
    yield 400
    host = view.window()
    assert shiboken.getCppPointer(host)[0] != main_pointer
    assert host.windowTitle() == manager.TITLE
    assert host.windowIcon().cacheKey() == view.emblem.icon.cacheKey()
    # Request a size beyond the shelf PNG's native 128 px. Qt must render the SVG.
    for side in (16, 32, 257):
        icon = host.windowIcon().pixmap(side, side)
        assert icon.width() == icon.height() == round(side * icon.devicePixelRatioF())
        image = icon.toImage()
        assert image.pixelColor(icon.width() - 1, 0).alpha() == 0
        assert image.pixelColor(icon.width() * 5 // 8, icon.height() * 3 // 8).alpha() > 0
    log("Transparent SVG rendered at 16, 32 and 257 px on the floating Manager")
    assert view.isVisible() and not view.emblem.isVisible()
    assert main.windowIcon().cacheKey() == original
    other = cmds.workspaceControl("PyrrhaTestPeer", label="Peer", retain=False)
    cmds.workspaceControl(other, edit=True, dockToControl=(manager.CONTROL, "right"))
    yield 400
    assert view.emblem.isVisible() and view.window().windowIcon().cacheKey() != view.emblem.icon.cacheKey()
    cmds.deleteUI(other)
    yield 400
    assert not view.emblem.isVisible() and view.window().windowIcon().cacheKey() == view.emblem.icon.cacheKey()
    cmds.workspaceControl(manager.CONTROL, edit=True, dockToMainWindow=("right", True))
    yield 400
    assert shiboken.getCppPointer(view.window())[0] == main_pointer
    assert view.emblem.isVisible()
    assert main.windowIcon().cacheKey() == original
    log("Manager emblem follows dock and float without changing Maya's icon")


def steps():
    import pyrrha_physics
    sys.excepthook = lambda *error: log("UI error " + "".join(traceback.format_exception(*error)))
    log("Maya " + cmds.about(version=True))
    year = os.environ["PYRRHA_GUI_MAYA_VERSION"]
    assert cmds.about(version=True).startswith(year)
    assert Path(pyrrha_physics.__file__).resolve().parents[2] == (
        Path(os.environ["PYRRHA_GUI_STAGE"]) / "PyrrhaPhysics").resolve()
    assert not cmds.file(q=True, sceneName=True)
    project = root / "GUI Test"
    project.mkdir()
    (project / "workspace.mel").write_text('//Maya Project Definition\n\nworkspace -bw "default";\n')
    cmds.workspace(project.as_posix(), openWorkspace=True)
    from maya.api import OpenMaya as om
    def message(text, kind, unused):
        if kind in (om.MCommandMessage.kError, om.MCommandMessage.kWarning):
            log("Maya message: " + text.strip()[:500])
    callback = om.MCommandMessage.addCommandOutputCallback(message)
    scale = float(mel.eval("mayaDpiSetting -q -realScaleValue"))
    log("Maya real UI scale {}".format(scale))
    requested = os.environ["PYRRHA_GUI_SCALE"]
    if requested == "auto":
        assert mel.eval("mayaDpiSetting -q -mode") == 0
    else:
        assert abs(scale - float(requested)) < 0.02
    log("MEL: " + mel.eval("whatIs pyrrhaCreateMenu"))
    pyrrha_physics.load_plugin()
    log("immediate menu=" + str(cmds.menu("pyrrhaPhysicsMenu", exists=True)))
    from pyrrha_physics import manager, menu, tasks
    yield 500
    log("module loaded")
    assert cmds.menu(menu.MENU, exists=True)
    from pyrrha_physics import i18n
    if os.environ.get("PYRRHA_GUI_SUITE") == "Languages":
        from languages_ui import checks
        yield from checks(root, log, screenshot)
        return
    # Existing acceptance checks assert the original Chinese messages.
    i18n.set_language("zh")
    if os.environ.get("PYRRHA_GUI_SUITE") == "Appearance":
        from appearance_ui import checks
        yield from checks(root, log, screenshot, scale)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Turnaround":
        from turnaround_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Studio":
        from studio_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Resolution":
        from resolution_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Cuff":
        from cuff_preview import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "SleeveCompare":
        from sleeve_comparison_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "SleeveMotion":
        from sleeve_replay_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "SleeveShade":
        from sleeve_shading import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "SleeveSolve":
        from sleeve_preview import simulation
        yield from simulation(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Sleeve":
        from sleeve_preview import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Shading":
        from shading import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Lighting":
        from lighting import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "MotionSeam":
        from motion_seam_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "MotionFilter":
        from motion_filter_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") in ("MotionShade", "MotionFrames", "MotionNode", "MotionNumber"):
        from motion_view_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Mapped":
        from mapped_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Maps":
        from map_ui import checks
        yield from checks(root,log,trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Clip":
        from clip_ui import checks
        yield from checks(root,log,trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "PoseFit":
        from fit_ui import checks
        yield from checks(root,log,trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Atlas":
        from atlas_ui import checks
        yield from checks(root,log,trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Bake":
        from bake_ui import checks
        yield from checks(root,log,trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Output":
        from output_ui import checks
        yield from checks(root,log,trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Unbind":
        from wrap_remove_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "WrapPaint":
        from wrap_paint_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Wrap":
        from wrap_ui import checks
        yield from checks(root, log, trigger)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Environment":
        from environment_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "ContactView":
        from review_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") in ("SagFree","SagStudy"):
        from sag_free_ui import checks
        yield from checks(root,log,os.environ["PYRRHA_GUI_SUITE"]=="SagStudy")
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Motion":
        from motion_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Gap":
        from gap_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "PressureLift":
        from lift_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Failure":
        from failure_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Report":
        from report_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Hem":
        from hem_preview import preview
        yield from preview(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "BrushScale":
        from paint_ui import large_stroke
        yield from large_stroke(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Paint":
        from paint_ui import experiment
        yield from experiment(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "ConstraintDisplay":
        from constraint_display_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "NativePaint":
        from native_paint import experiment
        yield from experiment(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Tunic":
        from tunic_ui import checks
        yield from checks(root, log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "CompareSamples":
        from compare_sample_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") in ("CacheCompare", "StageCheck"):
        from compare_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "PairFailure":
        from layer_failure_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "LayerStart":
        from layer_start_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Layers":
        from layer_ui import checks
        yield from checks(root, log, screenshot)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Rebind":
        from rebind_ui import checks
        yield from checks(root,log)
        return
    if os.environ.get("PYRRHA_GUI_SUITE") == "Constraints":
        yield from constraint_steps(project)
        return
    yield from check_manager_command()
    from importlib import import_module
    QTest = import_module(QtCore.__package__ + ".QtTest").QTest
    shelves = mel.eval("$tmp = $gShelfTopLevel")
    active = cmds.shelfTabLayout(shelves, q=True, selectTab=True)
    button = manager_button()
    assert cmds.shelfButton(button, q=True, image1=True) == "pyrrhaPhysics.png"
    assert not cmds.shelfButton(button, q=True, imageOverlayLabel=True)
    cmds.shelfButton(button, edit=True, imageOverlayLabel="Pyrrha")
    menu.install_manager_button()
    assert cmds.shelfButton(button, q=True, imageOverlayLabel=True) == "Pyrrha"
    cmds.shelfButton(button, edit=True, image1="pyrrhaPhysics.svg")
    menu.install()
    yield 500
    assert cmds.shelfTabLayout(shelves, q=True, selectTab=True) == active
    assert manager_button() == button
    assert cmds.shelfButton(button, q=True, image1=True) == "pyrrhaPhysics.png"
    assert cmds.shelfButton(button, q=True, imageOverlayLabel=True) == "Pyrrha"
    cmds.shelfButton(button, edit=True, imageOverlayLabel="Cloth")
    menu.install_manager_button()
    assert cmds.shelfButton(button, q=True, imageOverlayLabel=True) == "Cloth"
    cmds.shelfButton(button, edit=True, imageOverlayLabel="")
    menu.install_manager_button()
    assert not cmds.shelfButton(button, q=True, imageOverlayLabel=True)
    log("Shelf Icon Label preserved on reinstall and legacy icon upgrade")
    cmds.shelfTabLayout(shelves, edit=True, selectTab="Custom")
    yield 350
    layout = OpenMayaUI.MQtUtil.findLayout(shelves)
    screenshot(shiboken.wrapInstance(int(layout), QtWidgets.QWidget), "00-custom-shelf")
    pointer = OpenMayaUI.MQtUtil.findControl(button)
    assert pointer and manager._view is None
    QTest.mouseClick(shiboken.wrapInstance(int(pointer), QtWidgets.QWidget), QtCore.Qt.LeftButton)
    yield 700
    view = manager._view
    assert view and view.isVisible()
    yield from check_manager_icon(view)
    cmds.shelfTabLayout(shelves, edit=True, selectTab=active)
    transform, source = swatch()
    trigger("Create Cloth")
    cloth = only("pyrCloth")
    solver = only("pyrSolver")
    trigger("Physics Manager")
    yield 700
    assert manager._view is view
    screenshot(view, "01-setup")
    for role in ("Cloth", "Material", "Cache", "Solver"):
        view.edit_item(view.tree_items[role], 0)
        yield 350
        assert cmds.ls(sl=True) == [view.nodes[role]]
        log("AE " + role)
    log("playback frame before=" + str(cmds.getAttr(solver + ".endFrame")))
    for value in (9, 11, 7):
        command = "Set solver end {}".format(value)
        cmds.undoInfo(openChunk=True, chunkName=command)
        try:
            cmds.setAttr(solver + ".endFrame", value)
        finally:
            cmds.undoInfo(closeChunk=True)
        assert undo_state("attribute edit") == command
        yield 550
        assert view.end.value() == value
        assert undo_state("after refresh") == command
        cmds.undo()
        yield 550
        assert cmds.getAttr(solver + ".endFrame") == 3 and view.end.value() == 3
        cmds.redo()
        yield 550
        assert cmds.getAttr(solver + ".endFrame") == value and view.end.value() == value
        assert undo_state("after redo") == command
        cmds.undo()
        yield 550
        assert cmds.getAttr(solver + ".endFrame") == 3 and view.end.value() == 3
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.end.setValue(4)
    view.end.editingFinished.emit()
    assert cmds.getAttr(solver + ".endFrame") == 4
    assert undo_state("after manager edit") == "Pyrrha frame range"
    cmds.undo()
    yield 900
    log("Undo result: node={} view={} undo={}".format(cmds.getAttr(solver + ".endFrame"), view.end.value(), cmds.undoInfo(q=True, undoName=True)))
    assert view.end.value() == 3
    view.check_button.click()
    screenshot(view, "02-simulation")
    assert "3 帧" in view.check_label.text()
    controller = tasks.instance()
    view.run_button.click()
    assert controller.active
    screenshot(view, "03-progress")
    view.cancel.click()
    assert controller.phase == "cancelled"
    view.run_button.click()
    assert controller.active
    manager.close()
    yield 150
    trigger("Physics Manager")
    yield 350
    view = manager._view
    assert view.controller is controller
    while controller.active:
        yield 50
    assert controller.phase == "complete", controller.message
    log("job complete across close/reopen")
    assert not cmds.getAttr(only("pyrCache") + ".enabled")
    view.tabs.setCurrentIndex(view.CACHE)
    yield 300
    panel = view.versions
    assert panel.items.count() == 1 and panel.mount.isEnabled(), panel.info.text()
    panel.mount.click()
    yield 500
    result = output()
    for frame, expected in ((3, 32), (1, 10), (2, 24), (2, 24)):
        assert abs(height(result, frame) - expected) < 0.0001
    panel.source.click()
    log("toggle input: enabled={} status={} y={}".format(cmds.getAttr(only("pyrCache")+".enabled"), cmds.getAttr(only("pyrCache")+".outStatus"), height(result, 2)))
    assert abs(height(result, 2) - 23) < 0.0001
    panel.cache.click()
    assert abs(height(result, 2) - 24) < 0.0001
    panel.check.click()
    while controller.active:
        yield 40
    yield 450
    assert "已核对" in panel.items.item(0).text(), panel.items.item(0).text()
    screenshot(view, "04-cache")
    cmds.setKeyframe(transform + ".translateY", time=2, value=40)
    yield 650
    assert "待核对" in panel.items.item(0).text(), panel.items.item(0).text()
    panel.check.click()
    while controller.active:
        yield 40
    yield 450
    assert "已过期" in panel.items.item(0).text(), panel.items.item(0).text()
    screenshot(view, "05-stale")
    assert abs(height(result, 2) - 24) < 0.0001
    log("version comparison OK")
    view.setFixedWidth(255)
    view.setFixedHeight(630)
    view.tabs.setCurrentIndex(view.SIMULATION)
    yield 550
    screenshot(view, "06-narrow")
    assert view.run_button.isVisible() and view.run_button.width() > 80
    view.run_button.click()
    assert view.cancel.isVisible() and view.cancel.isEnabled()
    screenshot(view, "07-narrow-cancel")
    view.cancel.click()
    manager.close()
    path = (project / "interactive.ma").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    assert abs(height(output(), 2) - 24) < 0.0001
    assert len(list((project / "cache/pyrrha").glob("*/job.json"))) == 1
    log("interactive scene reload OK")
    if os.environ.get("PYRRHA_GUI_PHYSICS") == "1":
        yield from physical_steps(project)
        yield from constraint_steps(project)
    yield from garment_steps()
    yield 250


def garment_steps():
    from garments import add_second
    from pyrrha_physics import manager, scene
    first, source = swatch()
    trigger("Create Cloth")
    a = only("pyrCloth")
    trigger("Physics Manager")
    yield 450
    view = manager._view
    second, b = add_second()
    yield 650
    assert view.cloth_box.isVisible() and view.nodes["Cloth"] == b
    assert view.cloth_box.count() == 2
    assert cmds.ls(sl=True) == [second]
    index = view.cloth_box.findData(a)
    assert index >= 0
    view.cloth_box.setCurrentIndex(index)
    view.cloth_box.activated[int].emit(index)
    yield 500
    assert scene.current() == a and view.nodes["Cache"] == scene.cache_for(a)
    assert cmds.ls(sl=True) == [second]
    cmds.select(first)
    yield 400
    cmds.select(second)
    yield 550
    assert scene.current() == b and view.nodes["Cache"] == scene.cache_for(b)
    screenshot(view, "14-two-garments")
    log("Cloth combo and selection target the correct caches")
    view.tabs.setCurrentIndex(view.MATERIALS)
    view.setFixedWidth(300)
    view.setFixedHeight(725)
    yield 600
    panel = view.materials
    material = scene.material_for(a)
    panel.list.setCurrentText(material)
    assert panel.apply.isEnabled()
    panel.apply.click()
    yield 450
    assert scene.material_for(b) == material and "2 件" in panel.usage.text(), panel.notice.text()
    rate = panel.flow["bendPlasticity"]
    for text, expected in (("nan", 0), ("-1", 0), ("6", 6)):
        rate.setText(text)
        rate.setModified(True)
        rate.editingFinished.emit()
        assert cmds.getAttr(material + ".bendPlasticity") == expected
        assert float(rate.text()) == expected
    screenshot(view, "15-shared")
    panel.separate.click()
    yield 480
    assert scene.material_for(b) != material and "1 件" in panel.usage.text()
    assert cmds.getAttr(scene.material_for(b) + ".bendPlasticity") == 6
    cmds.undo()
    yield 550
    assert scene.material_for(b) == material and "2 件" in panel.usage.text()
    cmds.redo()
    yield 550
    panel.preset.setCurrentIndex(1)
    panel.create.click()
    yield 500
    custom = scene.material_for(b)
    assert custom != material and cmds.getAttr(custom + ".arealDensity") == 95
    assert float(panel.flow["bendPlasticity"].text()) == 0
    panel.edit.click()
    yield 500
    assert cmds.ls(sl=True) == [custom]
    assert "95" in panel.info.text()
    screenshot(view, "16-isolated")
    log("Shared and independent material assignment, undo, redo and preset OK")
    manager.close()
    yield 300


def physical_steps(project):
    from physical import prepare
    from pyrrha_physics import manager, tasks
    prepare(bind=False)
    trigger("Physics Manager")
    yield 600
    view = manager._view
    controller = tasks.instance()
    while controller.probe.process.state() != QtCore.QProcess.NotRunning:
        yield 100
    assert controller.probe.device, controller.probe.issue
    log("GPU " + controller.probe.device)
    cloth = only("pyrCloth")
    fixed = view.constraints.fixed
    view.tabs.setCurrentIndex(view.CONSTRAINTS)
    assert not fixed.apply.isEnabled() and "绑定静止帧" in fixed.notice.text()
    view.tabs.setCurrentIndex(view.SETUP)
    assert view.bind.isVisible() and view.bind.isEnabled() and view.bind.text() == "绑定静止帧"
    # prepare() left two vertices selected. Binding must ignore them.
    view.bind.click()
    yield 500
    assert view.tabs.currentIndex() == view.SETUP
    assert "静止帧 1" in view.rest_help.text() and cmds.getAttr(cloth + ".noFixed")
    assert "第 1 帧" in view.status.text()
    assert not view.validate() and "固定顶点" in view.check_label.text(), view.check_label.text()
    view.tabs.setCurrentIndex(view.CONSTRAINTS)
    assert fixed.apply.isEnabled() and not fixed.clear.isEnabled() and not fixed.select.isEnabled()
    fixed.apply.click()
    assert "2 个" in fixed.heading.text() and fixed.clear.isEnabled() and fixed.select.isEnabled()
    assert view.status.text() == "已固定 2 个顶点。"
    assert cmds.getAttr(cloth + ".fixedVertices") == [0, 16]
    assert view.tabs.currentIndex() == view.CONSTRAINTS
    cmds.select(clear=True)
    fixed.apply.click()
    assert "部分顶点" in fixed.notice.text() and cmds.getAttr(cloth + ".fixedVertices") == [0, 16]
    fixed.select.click()
    assert sorted(cmds.ls(sl=True, flatten=True)) == ["panel.vtx[0]", "panel.vtx[16]"]
    cmds.select(output() + ".vtx[1]")
    fixed.apply.click()
    assert cmds.getAttr(cloth + ".fixedVertices") == [1]
    cmds.undo()
    yield 550
    assert "2 个" in fixed.heading.text()
    fixed.clear.click()
    assert cmds.getAttr(cloth + ".noFixed") and "0 个" in fixed.heading.text()
    assert view.status.text() == "已清除固定顶点。"
    cmds.undo()
    yield 550
    assert "2 个" in fixed.heading.text()
    cmds.redo()
    yield 550
    assert "0 个" in fixed.heading.text()
    cmds.undo()
    yield 550
    view.tabs.setCurrentIndex(view.SETUP)
    view.bind.click()
    assert view.tabs.currentIndex() == view.SETUP and cmds.getAttr(cloth + ".fixedVertices") == [0, 16]
    log("Setup bound only the rest frame. Constraints set, selected, replaced and cleared vertices with undo/redo.")
    view.tabs.setCurrentIndex(view.SIMULATION)
    assert view.mode.currentIndex() == 1 and view.run_button.text() == "解算"
    assert view.substeps.value() == 4
    view.substeps.setValue(5)
    view.substeps.editingFinished.emit()
    assert cmds.getAttr(only("pyrSolver") + ".substeps") == 5
    cmds.undo()
    yield 550
    assert view.substeps.value() == 4
    view.check_button.click()
    assert "357 点" in view.check_label.text()
    view.setFixedWidth(300)
    view.setFixedHeight(700)
    yield 350
    screenshot(view, "08-physics")
    view.run_button.click()
    assert controller.active and controller.physics
    while controller.phase == "capture":
        yield 40
    screenshot(view, "09-solving")
    while controller.active:
        yield 50
    assert controller.phase == "complete", controller.message
    assert not cmds.getAttr(only("pyrCache") + ".enabled")
    view.tabs.setCurrentIndex(view.CACHE)
    yield 350
    panel = view.versions
    assert panel.items.count() == 1 and "解算" in panel.items.item(0).text()
    panel.mount.click()
    yield 400
    end = height(output(), 10, 348)
    assert end < 29.0 and abs(height(output(), 10, 16) - 30) < 1e-4
    panel.check.click()
    while controller.active:
        yield 40
    yield 500
    assert "已核对" in panel.items.item(0).text()
    screenshot(view, "10-physics-cache")
    panel.source.click()
    assert abs(height(output(), 10, 348) - 30) < 1e-4
    panel.cache.click()
    assert abs(height(output(), 10, 348) - end) < 1e-4
    log("Physical playback verified. Free point height {:.6f} cm".format(end))
    cmds.file(rename=(project / "physical.ma").as_posix())
    cmds.file(save=True, type="mayaAscii", force=True)
    from contact import make_tray
    view.tabs.setCurrentIndex(0)
    tray = make_tray()
    view.add_collider.click()
    yield 550
    assert len(cmds.ls(type="pyrCollider")) == 1
    assert view.nodes["碰撞 1"] == only("pyrCollider")
    screenshot(view, "11-collider")
    view.edit_item(view.tree_items["碰撞 1"], 0)
    yield 600
    assert cmds.ls(sl=True) == [only("pyrCollider")]
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.end.setValue(17)
    view.end.editingFinished.emit()
    view.check_button.click()
    assert "1 个碰撞体" in view.check_label.text()
    yield 250
    screenshot(view, "12-contact-check")
    view.run_button.click()
    assert controller.active
    while controller.active:
        yield 75
    assert controller.phase == "complete", controller.message
    assert abs(height(output(), 10, 348) - end) < 1e-4
    view.tabs.setCurrentIndex(view.CACHE)
    yield 400
    panel.items.setCurrentRow(0)
    panel.mount.click()
    yield 550
    high = height(output(), 12, 348)
    assert 27.6 < high < 27.7
    panel.check.click()
    while controller.active:
        yield 50
    yield 400
    assert "已核对" in panel.items.item(0).text()
    screenshot(view, "13-contact-cache")
    log("Contact height {:.6f} cm".format(high))
    cmds.file(rename=(project / "contact.ma").as_posix())
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.setAttr(tray + ".translateX", 1)
    yield 600
    assert "待核对" in panel.items.item(0).text()
    manager.close()
    yield 350


def constraint_steps(project):
    from physical import grid
    from pyrrha_physics import manager, scene, tasks
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=1, maxTime=8)
    cmds.currentTime(1)
    left = cmds.spaceLocator(name="leftWrist")[0]
    right = cmds.spaceLocator(name="rightWrist")[0]
    grid(width=7, depth=7)
    trigger("Create Cloth")
    cloth = only("pyrCloth")
    shape = output()
    trigger("Physics Manager")
    yield 650
    view = manager._view
    view.setFixedWidth(320)
    view.setFixedHeight(830)
    task = tasks.instance()
    while task.probe.process.state() != QtCore.QProcess.NotRunning:
        yield 100
    assert task.probe.device
    cmds.select(clear=True)
    view.tabs.setCurrentIndex(view.SETUP)
    view.bind.click()
    yield 400
    panel = view.constraints
    assert view.tabs.currentIndex() == view.SETUP
    view.tabs.setCurrentIndex(view.CONSTRAINTS)
    assert panel.node == cloth and cmds.getAttr(cloth + ".noFixed")
    cmds.select(shape + ".vtx[0:6]")
    panel.selected.click()
    assert panel.mute.isHidden()
    panel.strength.setValue(1)
    assert cmds.getAttr(cloth + ".followWeights") == [1]*7 + [0]*42
    assert cmds.getAttr(cloth + ".followStrength") == 1
    cmds.select(shape + ".vtx[42:43]")
    trigger_submenu("Create Constraint", "Grab")
    yield 500
    a = only("pyrConstraint")
    assert panel.node == a and panel.pick.isVisible()
    assert not view.validate() and "使用当前选择" in view.check_label.text()
    screenshot(view, "17-pick-target")
    cmds.select(left)
    yield 550
    assert panel.node == a, panel.node
    panel.pick.click()
    yield 500
    assert cmds.ls(sl=True) == [a] and scene.target_for(a) == "|leftWrist"
    cmds.undo()
    yield 500
    assert not scene.target_for(a)
    cmds.redo()
    yield 500
    panel.locate.click()
    assert cmds.ls(sl=True) == [left]
    panel.editor.click()
    yield 500
    assert cmds.ls(sl=True) == [a]
    panel.key.click()
    cmds.currentTime(4)
    yield 450
    panel.strength.setValue(0.75)
    yield 450
    assert cmds.keyframe(a + ".strength", q=True, keyframeCount=True) == 2
    assert abs(cmds.getAttr(a + ".strength", time=4) - 0.75) < 1e-6
    assert panel.mute.isVisible() and not panel.mute.isChecked()
    curve = cmds.keyframe(a + ".strength", q=True, valueChange=True)
    panel.mute.click()
    yield 450
    assert cmds.getAttr(a + ".muteStrength") and panel.mute.isChecked()
    assert not panel.key.isEnabled() and not panel.strength.isEnabled()
    assert panel.node == a and panel.strength.value() == 0.75
    assert cmds.keyframe(a + ".strength", q=True, valueChange=True) == curve
    cmds.undo()
    yield 450
    assert not panel.mute.isChecked() and panel.key.isEnabled() and panel.strength.isEnabled()
    cmds.redo()
    yield 450
    assert panel.mute.isChecked()
    panel.mute.click()
    yield 450
    assert not cmds.getAttr(a + ".muteStrength") and panel.strength.value() == 0.75
    assert cmds.keyframe(a + ".strength", q=True, valueChange=True) == curve
    cmds.select(shape + ".vtx[47:48]")
    panel.kind.setCurrentIndex(panel.kind.findData("attach"))
    panel.create.click()
    yield 400
    b = panel.node
    assert b != a and b in scene.constraints(cloth), b
    cmds.select(right)
    yield 500
    panel.pick.click()
    yield 450
    assert scene.target_for(b) == "|rightWrist"
    panel.weight.setValue(0.4)
    cmds.select(shape + ".vtx[47]")
    panel.selected.click()
    assert cmds.getAttr(b + ".weights")[-2:] == [0.4, 1.0]
    cmds.undo()
    yield 400
    assert cmds.getAttr(b + ".weights")[-2:] == [1.0, 1.0]
    cmds.redo()
    a = cmds.rename(a, "Left_Grab")
    left = cmds.rename(left, "L_hand")
    cmds.select(a)
    yield 600
    assert panel.node == a and left in panel.binding.text(), panel.binding.text()
    assert "Left_Grab" in panel.map_label.text()
    screenshot(view, "18-grab")
    cmds.currentTime(1)
    yield 450
    assert panel.strength.value() == 0
    view.tabs.setCurrentIndex(view.SIMULATION)
    assert view.validate(), view.check_label.text()
    view.run_button.click()
    assert task.active
    while task.active:
        yield 55
    assert task.phase == "complete", task.message
    view.tabs.setCurrentIndex(view.CACHE)
    yield 350
    view.versions.items.setCurrentRow(0)
    view.versions.mount.click()
    yield 450
    assert cmds.getAttr(only("pyrCache") + ".outStatus") == "cache"
    view.versions.check.click()
    while task.active:
        yield 45
    yield 500
    assert "已核对" in view.versions.items.item(0).text()
    screenshot(view, "19-grab-cache")
    cmds.setAttr(right + ".translateX", 0.3)
    yield 550
    assert "待核对" in view.versions.items.item(0).text()
    cmds.undo()
    path = (project / "grab.ma").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    cmds.select(b)
    yield 600
    view.tabs.setCurrentIndex(view.CONSTRAINTS)
    yield 450
    assert panel.node == b and "rightWrist" in panel.binding.text()
    assert cmds.getAttr(b + ".weights")[-2:] == [0.4, 1]
    assert scene.target_for(a) == "|L_hand"
    log("Follow, Grab and Attach UI, targets, keying, weights, solve and reopen OK")
    target = grid(width=7, depth=7, name="ControlShape")
    cmds.select(output() + ".vtx[1:5]")
    panel.kind.setCurrentIndex(panel.kind.findData("goal"))
    panel.create.click()
    yield 450
    goal = panel.node
    assert cmds.getAttr(goal + ".constraintType", asString=True) == "Goal"
    assert panel.pick.isVisible() and panel.inspect_bind.isHidden()
    cmds.select(target)
    yield 400
    panel.pick.click()
    yield 450
    assert scene.target_for(goal) == "|ControlShape"
    panel.strength.setValue(0.35)
    panel.key.click()
    assert cmds.keyframe(goal + ".strength", q=True, keyframeCount=True) == 1
    assert view.validate(), view.check_label.text()
    screenshot(view, "20-goal")
    log("Goal creation, target and keying OK")
    different = grid(width=3, depth=4, name="DeformingSurface")
    cmds.select(output() + ".vtx[6:10]")
    panel.kind.setCurrentIndex(panel.kind.findData("surface"))
    panel.create.click()
    yield 450
    attached = panel.node
    assert cmds.getAttr(attached + ".constraintType", asString=True) == "Surface"
    assert panel.pick.isVisible() and panel.surface.isVisible() and panel.inspect_bind.isHidden()
    cmds.select(different)
    yield 400
    panel.pick.click()
    yield 450
    assert scene.target_for(attached) == "|DeformingSurface"
    for edit, attr, value in ((panel.radius, "slideRadiusMm", 8), (panel.offset, "surfaceOffsetMm", -0.5)):
        edit.setText(str(value))
        edit.setModified(True)
        edit.editingFinished.emit()
        assert cmds.getAttr(attached + "." + attr) == value
    assert view.validate(), view.check_label.text()
    screenshot(view, "21-surface")
    cmds.select(goal)
    yield 450
    assert panel.surface.isHidden()
    log("Surface attachment, signed offset and slide radius OK")
    cmds.select(output() + ".vtx[0:6]")
    trigger_submenu("Create Constraint", "Stitch…")
    yield 300
    stitches = panel.stitches
    assert stitches.isVisible() and panel.vertices.isHidden()
    stitches.remember.click()
    assert stitches.join.isEnabled(), stitches.notice.text()
    cmds.select(output() + ".vtx[42:45]")
    stitches.join.click()
    assert not cmds.ls(type="pyrStitch") and "7" in stitches.notice.text()
    cmds.select(output() + ".vtx[42:48]")
    stitches.join.click()
    yield 400
    seam = only("pyrStitch")
    assert stitches.node == seam and not stitches.join.isEnabled()
    assert stitches.editor.isVisible() and "7" in stitches.summary.text()
    assert "缝线 1" in view.nodes
    for field, value in (("zipFrames", -8), ("holdFrames", 10), ("gapMm", 1.5), ("stiffness", 60)):
        stitches.values[field].setValue(value)
        assert cmds.getAttr(seam + "." + field) == value
    stitches.reverse.click()
    assert cmds.getAttr(seam + ".reverseB")
    cmds.undo()
    yield 500
    assert not stitches.reverse.isChecked()
    stitches.enabled.click()
    assert not cmds.getAttr(seam + ".enabled")
    stitches.enabled.click()
    stitches.select("B")
    yield 300
    assert len(cmds.ls(selection=True, flatten=True)) == 7
    screenshot(view, "22-stitch")
    stitches.remove()
    assert not cmds.ls(type="pyrStitch")
    cmds.undo()
    yield 550
    assert stitches.node == seam
    panel.vertex_mode.click()
    assert panel.vertices.isVisible() and stitches.isHidden()
    log("Stitch menu, pairing, mismatch, reversal, editing, undo and delete OK")
    cmds.file(new=True, force=True)
    cmds.playbackOptions(minTime=1, maxTime=40)
    cmds.currentTime(1)
    garments, shapes = [], []
    for count, name, y in ((7, "Front", 30), (7, "Other", 36), (4, "Back", 32)):
        grid(count, 5, name, y, 12./(count-1))
        part = cmds.pyrCreateCloth()
        cmds.pyrBindRest(cloth=part, noFixed=True)
        garments.append(part)
        shapes.append(scene.validation_info(cmds.pyrValidate(cloth=part))["result"])
    cmds.select(shapes[0] + ".vtx[0:6]")
    view.refresh(force=True)
    panel.stitch_mode.click()
    stitches.remember.click()
    cmds.select(shapes[-1] + ".vtx[0:3]")
    yield 450
    stitches.by_length.setChecked(True)
    from section_ui import state as inspection_state
    before_pairs = inspection_state()
    stitches.preview.click()
    yield 160
    preview = stitches.dialog
    assert preview and preview.isVisible(), stitches.notice.text()
    while preview.task:
        yield 40
    pairs = preview.report
    assert pairs and len(pairs["lines"]) == 7 and before_pairs == inspection_state(), preview.notice.toolTip()
    preview.landmark.setChecked(True)
    preview.points["a"].setValue(1)
    preview.points["b"].setValue(2)
    preview.run.click()
    while preview.task:
        yield 40
    assert preview.report and preview.report["trial"] and not stitches.join.isEnabled(), preview.notice.toolTip()
    assert not cmds.ls(type="pyrStitch") and before_pairs == inspection_state()
    screenshot(preview, "23-trial")
    preview.restore.click()
    assert preview.report is pairs and stitches.join.isEnabled()
    preview.close()
    yield 160
    assert before_pairs == inspection_state()
    log("Previewed a landmark and restored the original pairing before creation")
    stitches.join.click()
    yield 400
    seam = only("pyrStitch")
    assert cmds.getAttr(seam + ".boundArcA")[-1] == 1000000000
    stitches.values["zipFrames"].setValue(16)
    stitches.values["holdFrames"].setValue(6)
    yield 420
    assert "25" in stitches.timing.text() and "31" in stitches.timing.text()
    assert view.tabs.currentWidget().horizontalScrollBar().maximum() == 0
    screenshot(view, "23-length")
    cmds.select(garments[0])
    view.refresh(force=True)
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.mode.setCurrentIndex(1)
    yield 400
    view.run_button.click()
    yield 450
    dialog = view.layer_dialog
    assert dialog and dialog.names() == (garments[0], garments[-1])
    dialog.check.click()
    yield 400
    assert dialog.start.isEnabled(), (dialog.info.text(), dialog.status.text())
    cmds.setAttr(seam + ".delayFrames", 3)
    yield 650
    assert not dialog.start.isEnabled()
    dialog.close()
    log("Unequal sides, joint peer choice and invalidation after stitch edit OK")
    manager.close()
    yield 350


def advance():
    try:
        if time.monotonic() - start_time > 260:
            raise TimeoutError("GUI acceptance timed out")
        delay = next(routine)
    except StopIteration:
        finish(True, "")
    except Exception:
        finish(False, traceback.format_exc())
    else:
        QtCore.QTimer.singleShot(delay, advance)


def finish(ok, detail):
    log("PASS" if ok else detail)
    view = getattr(sys.modules.get("pyrrha_physics.manager"), "_view", None)
    if not ok and view and shiboken.isValid(view):
        screenshot(view, "failure")
    (root / "result.json").write_text(json.dumps(dict(ok=ok, detail=detail, pid=os.getpid())), encoding="utf-8")
    QtCore.QTimer.singleShot(250, lambda: cmds.quit(force=True))


if os.environ.get("PYRRHA_GUI_TEST") == "isolated" and root.is_dir():
    routine = steps()
    from maya import utils
    utils.executeDeferred(lambda: QtCore.QTimer.singleShot(650, advance))
