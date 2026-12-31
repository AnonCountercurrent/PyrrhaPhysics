"""Drive real atlas controls and verify the output without editing the scene."""
import os
import time

from maya import cmds
from PySide2 import QtWidgets

from atlas_task import bake_pair
from pose_fit_test import fixture, xyz


def checks(root, log, trigger):
    from pyrrha_physics import atlas_dialog, i18n, manager, tasks
    controller = tasks.instance()
    job = controller.atlas
    project = root / "GUI Test"
    prepared = fixture(project)
    # Let the first viewport refresh finish before monitoring edits.
    yield 1000
    mesh, poses = bake_pair(project, prepared)
    selected, before = cmds.ls(sl=True, long=True), xyz(mesh)
    trigger("Normal Atlas…")
    yield 420
    dialog = atlas_dialog._window
    assert dialog and dialog.isVisible()
    log("available {} min {} font {}".format(QtWidgets.QApplication.desktop().availableGeometry(dialog),
                                             dialog.minimumSizeHint(), dialog.fontMetrics().height()))
    initial = dialog.size()
    compose, mix = dialog.compose, dialog.mixer

    def wait(phase=None):
        until = time.monotonic()+60
        while controller.active or dialog.mailbox or dialog.key[1] != job.epoch:
            assert time.monotonic() < until, (controller.phase, dialog.status.text())
            yield 90
        yield 300
        if phase:
            assert controller.phase == phase, (phase, controller.phase, controller.message, dialog.status.text())
        assert "UI error" not in (root / "steps.log").read_text(encoding="utf8")

    def snap(key):
        target = root / ("atlas-" + key + ".png")
        assert dialog.grab().save(str(target))
        log("Atlas {} {}x{} {}".format(key, dialog.width(), dialog.height(), dialog.status.text()))
        for widget in dialog.findChildren(QtWidgets.QPushButton):
            if widget.isVisible():
                assert widget.width() >= widget.minimumSizeHint().width(), widget.text()
                bottom = widget.mapTo(dialog, widget.rect().bottomRight())
                assert dialog.rect().contains(bottom), (widget.text(), bottom, dialog.size())

    yield from wait()
    assert compose.pool.rowCount() == 2 and not compose.publish.isEnabled()
    compose.recent.click()
    assert compose.search.text() == poses[0].id
    for i, label in enumerate(("休息", "屈肘")):
        compose.pool.selectRow(i)
        compose.name.setText(label)
        assert compose.add.isEnabled()
        compose.add.click()
    assert compose.check.isEnabled()
    compose.up.click()
    assert compose.items[0][1] == "屈肘"
    compose.down.click()
    assert compose.items[0][1] == "休息"
    compose.check.click()
    assert controller.active and dialog.cancel.isVisible()
    dialog.cancel.click()
    yield from wait("cancelled")
    assert not compose.publish.isEnabled()
    compose.check.click()
    dialog.close()
    assert not dialog.isVisible()
    trigger("Normal Atlas…")
    assert atlas_dialog._window is dialog
    yield from wait("atlasReview")
    assert compose.publish.isEnabled(), dialog.status.text()
    compose.layers.item(1, 1).setText("抬臂")
    assert not compose.publish.isEnabled()
    compose.layers.item(1, 1).setText("屈肘")
    assert not compose.publish.isEnabled()
    compose.check.click()
    yield from wait("atlasReview")
    snap("review")
    approval, row = compose.approved, compose.layers.currentRow()
    for code in ("ar", "hi", "zh"):
        i18n.set_language(code)
        yield 150
        assert dialog.isRightToLeft() == (code in i18n.RIGHT_TO_LEFT)
        assert compose.publish.isEnabled() and compose.approved == approval
        assert compose.layers.item(0, 0).text() == i18n.tr("中立")
        assert compose.layers.item(1, 1).text() == "屈肘" and compose.layers.currentRow() == row
        assert i18n.tr("核对中立层、来源和旋转风险后再发布。") in dialog.status.text()
    compose.details.click()
    yield 100
    assert dialog.detail.isVisible() and job.review
    dialog.detail.close()
    compose.publish.click()
    yield from wait("atlasPublished")
    assert dialog.tabs.currentIndex() == 1 and mix.ref == job.verified, dialog.status.text()
    assert mix.add.isEnabled()
    mix.frame.setValue(-1)
    mix.add.click()
    mix.frame.setValue(-1)
    mix.add.click()
    assert mix.model.frames == [-1] and "末帧" in dialog.status.text()
    mix.frame.setValue(2)
    mix.add.click()
    mix.one.click()
    assert mix.model.tables == [[["0"]], [["1"]]]
    mix.add.click()
    mix.remove.click()
    assert mix.model.frames == [-1, 2]
    cell = mix.model.index(1, 0)
    mix.model.setData(cell, "nan")
    mix.export.click()
    assert not job.active and "有限数字" in dialog.status.text()
    mix.model.setData(cell, "0.75")
    # Reopen a hidden project window without resetting editable cells.
    dialog.close()
    i18n.set_language("pnb")
    assert atlas_dialog.show() is dialog
    yield 200
    assert mix.model.frames == [-1, 2] and mix.model.data(cell) == "0.75"
    assert mix.frame.prefix().strip() == i18n.tr("帧号")
    assert mix.export.text() == i18n.tr("输出混合贴图")
    i18n.set_language("zh")
    mix.export.click()
    yield from wait("mixed")
    assert mix.reread.isEnabled() and job.report["request"]["samples"][1]["coefficients"] == [[.75]]
    mix.reread.click()
    yield from wait("mixVerified")
    snap("result")
    mix.model.setData(cell, "0.6")
    assert not mix.reread.isEnabled()
    mix.packages.setCurrentIndex(0)
    mix.packages.setCurrentIndex(1)
    assert not mix.model.frames
    assert selected == cmds.ls(sl=True, long=True)
    assert xyz(mesh) == before and cmds.currentTime(q=True) == 3
    dialog.close()
    trigger("Bake Pose Maps…")
    yield 550
    view = manager.show()
    view.output.poses.atlas.click()
    yield 400
    assert dialog.isVisible() and not view.controller.active
    cmds.file(new=True, force=True)
    yield 450
    yield from wait()
    assert not compose.items and not mix.ref
    mix.packages.setCurrentIndex(1)
    assert not mix.add.isEnabled()
    mix.verify.click()
    yield from wait("atlasVerified")
    assert mix.add.isEnabled()
    manager.close()
    yield 450
    sample = os.environ.get("PYRRHA_GUI_SNAPSHOT")
    if sample:
        project = root.parents[1]
        cmds.workspace(project.as_posix(), openWorkspace=True)
        yield 450
        yield from wait()
        assert not mix.ref and not compose.items
        dialog.tabs.setCurrentIndex(1)
        for k in range(1, mix.packages.count()):
            if mix.packages.itemData(k).id == sample:
                mix.packages.setCurrentIndex(k)
                break
        assert mix.ref and mix.ref.id == sample and not mix.add.isEnabled()
        mix.verify.click()
        yield from wait("atlasVerified")
        assert len(mix.ref.regions) == 3 and len(mix.ref.poses) >= 5
        mix.frame.setValue(1)
        mix.add.click()
        mix.add.click()
        for k in range(3):
            mix.model.setData(mix.model.index(3+k, k), str(.25*(k+1)))
        mix.export.click()
        yield from wait("mixed")
        mix.reread.click()
        yield from wait("mixVerified")
        snap("sleeve")
        assert all(job.report["request"]["samples"][1]["coefficients"][i][i] == .25*(i+1)
                   for i in range(3))
        log("Checked three-region maps " + job.mixed.id + " " + job.mixed.stamp)
        dialog.tabs.setCurrentIndex(0)
        compose.search.setText("map1")
        yield 350
        snap("project")
        assert not compose.pool.horizontalScrollBar().maximum(), (dialog.size(), compose.pool.width())
    dialog.resize(760, 660)
    yield 350
    snap("narrow")
    dialog.resize(initial)
    log("Menu, naming, invalidation, background tasks, switching, mixing and recheck passed")
    atlas_dialog.close()
    yield 320
