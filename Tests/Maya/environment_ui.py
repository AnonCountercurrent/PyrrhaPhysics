"""Exercise static controls, version comparison and recorded versus live settings."""
import csv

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
    assert panel.contact.isChecked()
    panel.contact.click()
    assert not cmds.getAttr(b+".selfContact")
    # Changing a UI language or resizing the dock must not edit a collider.
    original = view.language.currentData()
    names = {"zh": "自身碰撞", "ja": "自己衝突", "en": "Self-contact"}
    for language in ("zh", "ja", "en", original):
        view.language.setCurrentIndex(view.language.findData(language))
        for width in (355, 320):
            view.setFixedSize(width, 850)
            yield 180
            assert view.language.currentData()==language
            assert panel.node==b and not panel.contact.isChecked()
            assert panel.contact.text()==names[language], panel.contact.text()
            area = view.tabs.currentWidget()
            area.ensureWidgetVisible(panel.contact)
            for box in (panel.active, panel.contact, panel.locate):
                required = box.minimumSizeHint().width()
                log("{} {} {} {} / {}".format(language, width, box.text(), box.width(), required))
                assert box.isVisible() and box.width()>=required, (language, width, box.text())
            assert not area.horizontalScrollBar().maximum(), (language, width)
    assert not cmds.getAttr(b+".selfContact")
    assert cmds.getAttr(a+".selfContact") and cmds.getAttr(cloth+".selfContact")
    panel.contact.click()
    assert cmds.getAttr(b+".selfContact")
    yield 520
    panel.active.click()
    assert not cmds.getAttr(b+".enabled")
    assert not panel.friction.isEnabled() and not panel.radius.isEnabled() and not panel.contact.isEnabled()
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
    from pyrrha_physics import solver_options
    assert not panel.pair.isChecked() and not panel.pair_value.isEnabled()
    panel.pair.click()
    yield 400
    assert panel.pair_value.isEnabled() and float(panel.pair_value.text()) == .58
    edit(panel.pair_value, "0")
    yield 400
    link = solver_options.find(cloth, a)
    assert link and cmds.getAttr(link+".pairFriction") == 0
    assert cmds.getAttr(a+".friction") == .58 and not solver_options.find(cloth,b)
    panel.pair.click()
    yield 490
    assert not solver_options.find(cloth,a) and not panel.pair_value.isEnabled()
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
    assert forces.startup.currentData() == 0
    forces.startup.setCurrentIndex(2)
    forces.startup.activated[int].emit(2)
    yield 490
    assert cmds.getAttr(cloth+".initialization") == 2 and forces.start_note.isVisible()
    assert not forces.extended.isEnabled()
    cmds.undo()
    yield 490
    assert forces.startup.currentData() == 0 and not forces.start_note.isVisible()
    cmds.redo()
    yield 490
    assert forces.startup.currentData() == 2
    forces.startup.setCurrentIndex(0)
    forces.startup.activated[int].emit(0)
    yield 490
    assert cmds.getAttr(cloth+".initialization") == 0
    assert forces.method.currentData() == 0
    assert not forces.strict.isChecked()
    assert forces.extended.isEnabled() and not forces.extended.isChecked()
    forces.extended.click()
    yield 490
    assert cmds.getAttr(solver+".extendNewtonLimit") and not cmds.getAttr(solver+".strictConvergence")
    view.check_button.click()
    assert "320" in view.check_label.text(), view.check_label.text()
    assert view.grab().save(str(root/"28-extended.png"))
    cmds.undo()
    yield 490
    assert not forces.extended.isChecked() and not cmds.getAttr(solver+".extendNewtonLimit")
    forces.preset.click()
    yield 490
    assert forces.method.currentData() == 1 and forces.prediction.currentData() == 1 and forces.strict.isChecked()
    view.check_button.click()
    assert "严格收敛" in view.check_label.text()
    assert forces.strict_note.isVisible() and "自由端" in forces.strict_note.text()
    assert not forces.extended.isEnabled()
    assert view.grab().save(str(root/"28-strict.png"))
    cmds.undo()
    yield 490
    assert forces.method.currentData() == 0 and forces.prediction.currentData() == 2
    assert not forces.strict.isChecked() and not forces.strict_note.isVisible()
    assert forces.extended.isEnabled()
    forces.method.setCurrentIndex(1)
    forces.method.activated[int].emit(1)
    assert cmds.getAttr(solver+".femPreconditioner") == 1
    cmds.undo()
    yield 490
    assert forces.method.currentData() == 0
    cmds.redo()
    yield 490
    assert forces.method.currentData() == 1
    prediction = forces.prediction
    assert prediction.currentData() == 2
    view.check_button.click()
    assert "速度预测 关" in view.check_label.text()
    prediction.setCurrentIndex(prediction.findData(1))
    prediction.activated[int].emit(prediction.currentIndex())
    assert cmds.getAttr(solver+".velocityPrediction") == 1
    cmds.undo()
    yield 490
    assert prediction.currentData() == 2
    cmds.redo()
    yield 490
    assert prediction.currentData() == 1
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
    assert not view.record_substeps.isChecked()
    view.record_substeps.click()
    view.check_button.click()
    assert "MiB" in view.check_label.text(), view.check_label.text()
    assert "MAS" in view.check_label.text() and "速度预测 开" in view.check_label.text()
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
    with (task.directory / "steps.csv").open(newline="") as table:
        steps = list(csv.DictReader(table))
    assert len(steps) == 28 and all(float(row["fixed_error_m"]) == 0 for row in steps)
    assert forces.isEnabled() and panel.isEnabled()
    view.tabs.setCurrentIndex(view.CACHE)
    versions = view.versions
    versions.items.setCurrentRow(0)
    versions.mount.click()
    yield 470
    assert cmds.getAttr(only("pyrCache") + ".outStatus") == "cache"
    assert len(cmds.getAttr(only("pyrCache") + ".boundSubstepHash")) == 64

    def compare(expected):
        versions.check.click()
        assert task.phase == "capture"
        while task.active:
            yield 65
        yield 410
        assert task.phase == "checked", task.message
        assert expected in versions.items.item(0).text(), versions.items.item(0).text()

    yield from compare("已核对")
    assert versions.advice.isVisible() and "输入一致" in versions.advice.text()
    versions.timing.click()
    yield 200
    metrics = versions.timing_dialog
    assert metrics and metrics.isVisible() and metrics.data["frames"] == 8, versions.info.text()
    assert metrics.grab().save(str(root/"28-timing.png"))
    original_time = cmds.currentTime(q=True)
    metrics.step.click()
    assert abs(cmds.currentTime(q=True)-metrics.step_time) < .001
    assert metrics.peak and metrics.peak.isVisible()
    metrics.peak.click()
    assert abs(cmds.currentTime(q=True)-metrics.peak_time) < .001
    metrics.close()
    cmds.currentTime(original_time)
    assert "MAS" in versions.items.item(0).text()
    assert "速度预测" in versions.items.item(0).text()
    cmds.setAttr(solver+".velocityPrediction",0)
    yield 460
    yield from compare("已过期")
    assert "解算设置" in versions.advice.text()
    cmds.setAttr(solver+".velocityPrediction",1)
    yield 460
    yield from compare("已核对")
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
