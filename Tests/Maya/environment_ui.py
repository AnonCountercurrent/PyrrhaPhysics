"""Exercise static controls, version comparison and recorded versus live settings."""
from maya import cmds
from fixture import only
from physical import grid, prepare
from contact import make_tray


def edit(widget, text):
    assert widget.isEnabled()
    widget.setText(text)
    widget.setModified(True)
    widget.editingFinished.emit()


def choose(panel, node):
    index = panel.items.findData(cmds.ls(node, uuid=True)[0])
    assert index >= 0
    panel.items.setCurrentIndex(index)
    panel.items.activated[int].emit(index)
    assert panel.node == node


def checks(root, log):
    from pyrrha_physics import manager, scene, tasks, review
    prepare(end=8)
    solver, cloth = only("pyrSolver"), only("pyrCloth")
    view = manager.show()
    view.setFixedSize(320, 850)
    view.tabs.setCurrentIndex(view.SETUP)
    task = tasks.instance()
    # Let Maya finish the deferred startup tool change.
    yield 3400
    assert task.probe.device, task.probe.issue
    assert not view.collisions.isVisible()
    tray = make_tray()
    view.add_collider.click()
    panel = view.collisions
    a = only("pyrCollider")
    assert panel.isVisible() and panel.node == a
    assert panel.active.isChecked()
    grid(3, 3, name="prop", height_cm=-30)
    view.add_collider.click()
    b = panel.node
    assert b and a != b
    yield 520
    panel.active.click()
    assert not cmds.getAttr(b+".enabled")
    assert not panel.friction.isEnabled() and not panel.radius.isEnabled()
    cmds.undo()
    assert not cmds.undoInfo(query=True, redoQueueEmpty=True)
    yield 550
    assert not cmds.undoInfo(query=True, redoQueueEmpty=True)
    assert panel.active.isChecked()
    cmds.redo()
    yield 550
    assert not panel.active.isChecked()
    assert "1 / 2" in panel.count.text()
    choose(panel, a)
    edit(panel.friction, "-0.6")
    assert panel.note.isVisible() and float(panel.friction.text()) == 0.35
    edit(panel.friction, "0.58")
    edit(panel.radius, "0.75")
    assert cmds.getAttr(a+".radiusMm") == 0.75
    assert cmds.getAttr(a+".friction") == 0.58
    assert cmds.getAttr(b+".friction") == 0.35
    cmds.setAttr(a+".friction", lock=True)
    edit(panel.friction, "0.49")
    assert panel.note.isVisible() and float(panel.friction.text()) == 0.58
    cmds.setAttr(a+".friction", lock=False)
    a = cmds.rename(a, "movingTray")
    yield 500
    assert panel.node == a
    panel.locate.click()
    shape = cmds.listRelatives(tray, shapes=True)[0]
    assert shape in cmds.ls(selection=True, dag=True, shapes=True)
    assert view.grab().save(str(root/"28-colliders.png"))
    assert view.tabs.currentWidget().horizontalScrollBar().maximum() == 0
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.mode.setCurrentIndex(1)
    forces = view.forces
    assert forces.contact.isChecked() and float(forces.gravity.text()) == -9.81
    assert forces.method.currentData() == 0
    forces.method.setCurrentIndex(1)
    forces.method.activated[int].emit(1)
    assert cmds.getAttr(solver+".femPreconditioner") == 1
    cmds.undo()
    yield 490
    assert forces.method.currentData() == 0
    cmds.redo()
    yield 490
    assert forces.method.currentData() == 1
    edit(forces.gravity, "NaN")
    assert forces.note.isVisible() and cmds.getAttr(solver+".gravityY") == -9.81
    edit(forces.gravity, "-4.905")
    forces.contact.click()
    assert not cmds.getAttr(cloth+".selfContact") and forces.help.isVisible()
    cmds.undo()
    yield 500
    assert forces.contact.isChecked() and not forces.help.isVisible()
    cmds.redo()
    yield 500
    assert not forces.contact.isChecked() and forces.help.isVisible()
    view.check_button.click()
    assert "MAS" in view.check_label.text()
    assert "1 / 2" in view.check_label.text() and "-4.905" in view.check_label.text(), view.check_label.text()
    yield 280
    assert view.grab().save(str(root/"28-forces.png"))
    assert view.tabs.currentWidget().horizontalScrollBar().maximum() == 0
    log("Editing, disabled model, selection, lock, rename and undo OK")
    view.run_button.click()
    assert task.phase == "capture" and not panel.isEnabled() and not forces.isEnabled()
    assert list(task.colliders.values()) == [a]
    while task.active:
        yield 75
    assert task.phase == "complete", task.message
    assert forces.isEnabled() and panel.isEnabled()
    view.tabs.setCurrentIndex(view.CACHE)
    versions = view.versions
    versions.items.setCurrentRow(0)
    versions.mount.click()
    yield 470
    assert cmds.getAttr(only("pyrCache") + ".outStatus") == "cache"

    def compare(expected):
        versions.check.click()
        assert task.phase == "capture"
        while task.active:
            yield 65
        yield 410
        assert task.phase == "checked", task.message
        assert expected in versions.items.item(0).text(), versions.items.item(0).text()

    yield from compare("已核对")
    assert "MAS" in versions.items.item(0).text()
    cmds.setAttr(solver+".femPreconditioner",0)
    yield 460
    yield from compare("已过期")
    assert "MAS" in versions.items.item(0).text()
    cmds.setAttr(solver+".femPreconditioner",1)
    yield 460
    yield from compare("已核对")
    cmds.setAttr(b+".friction", 0.01)
    yield 420
    yield from compare("已核对")
    cmds.setAttr(a+".friction", 0.02)
    yield 420
    yield from compare("已过期")
    versions.review.switch.click()
    yield 480
    assert review.active() and "0.58" in versions.review.detail.text(), versions.review.detail.text()
    assert versions.review.body.count() == 1
    assert cmds.getAttr(a+".friction") == 0.02
    manager.close()
    yield 500
    view = manager.show()
    view.setFixedSize(320, 850)
    view.tabs.setCurrentIndex(view.SETUP)
    panel = view.collisions
    yield 500
    choose(panel, a)
    assert float(panel.friction.text()) == 0.02
    assert view.forces.method.currentData() == 1
    assert float(view.forces.gravity.text()) == -4.905 and not view.forces.contact.isChecked()
    log("Active inputs, disabled body hashes, historical friction and panel restart OK")
    edit(panel.friction, "0.42")
    yield 480
    manager.close()
    yield 320
    cmds.undo()
    assert cmds.getAttr(a+".friction") == 0.02
    cmds.redo()
    assert cmds.getAttr(a+".friction") == 0.42
    view = manager.show()
    view.tabs.setCurrentIndex(view.SETUP)
    panel = view.collisions
    yield 420
    choose(panel, a)
    assert float(panel.friction.text()) == 0.42
    cmds.delete(a)
    replacement = cmds.createNode("pyrCollider", name=a)
    edit(panel.friction,"0.82")
    assert cmds.getAttr(replacement + ".friction") == 0.35
    yield 470
    assert panel.node is None and not panel.active.isEnabled()
    assert panel.note.isVisible()
    choose(panel, b)
    assert not panel.active.isChecked()
    cmds.file(new=True,force=True)
    yield 490
    assert not panel.isVisible()
    manager.close()
    log("No accidental edits after same-name replacement or scene changes")
