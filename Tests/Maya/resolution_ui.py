"""Reproduce the dense neckline, inspect from another frame and select all conflicts."""
from maya import cmds
from hem_rig import build
from resolution_test import selection


def checks(root, log):
    from pyrrha_physics import manager, tasks, resolution
    rig = build(segments=9)
    cmds.currentTime(60)
    view = manager.show()
    view.setFixedSize(292, 870)
    view.tabs.setCurrentIndex(view.SIMULATION)
    yield 3300
    assert tasks.instance().probe.device
    view.mode.setCurrentIndex(1)
    before = cmds.ls(sl=True)
    view.run_button.click()
    yield 480
    assert not tasks.instance().active and cmds.ls(sl=True) == before
    assert cmds.currentTime(query=True) == 60
    assert view.dense_button.isVisible(), view.check_label.text()
    assert "4536" in view.check_label.text() and "114779" in view.check_label.text()
    assert "0.70188" in view.check_label.text()
    area = view.tabs.currentWidget()
    area.ensureWidgetVisible(view.dense_button)
    yield 220
    assert area.horizontalScrollBar().maximum() == 0
    assert view.grab().save(str(root/"48-neckline.png"))
    # Inspect the original narrow faces from F60, before accepting Maya's
    # explicit F0 conflict selection. The preview must have no such side effect.
    view.tabs.setCurrentIndex(0)
    view.mesh_preview.click()
    yield 240
    preview = view.mesh_dialog
    assert preview and preview.isVisible(), view.status.toolTip()
    preview.all.setChecked(True)
    preview.run.click()
    for _ in range(250):
        if preview.task is None:
            break
        yield 60
    assert preview.candidate and preview.candidate["narrow"], preview.notice.toolTip()
    assert preview.candidate["method"] == "original" and not preview.candidate["added"]
    assert cmds.currentTime(q=True) == 60 and cmds.ls(sl=True) == before
    log("Narrow original triangles {}".format(len(preview.candidate["narrow"])))
    assert preview.grab().save(str(root/"narrow-preview.png"))
    preview.locate.click()
    assert cmds.ls(sl=True) and cmds.currentTime(q=True) == 60
    preview.close()
    yield 160
    assert cmds.ls(sl=True) == before
    view.tabs.setCurrentIndex(view.SIMULATION)
    yield 160
    view.dense_button.click()
    yield 350
    info = resolution.inspect(faces=True)
    assert selection() == (info["result"], info["faces"])
    assert cmds.currentTime(q=True) == 0
    assert len(info["faces"]) == 4536
    log(view.check_label.text() + " | " + view.status.text())
    cmds.undo()
    assert cmds.ls(sl=True) == before
    # A new scene with the same object names and corrected mesh.
    build(segments=10,minimum_mm=1.2)
    view.refresh(force=True)
    assert not view.dense_button.isVisible() and "过密面" not in view.status.text()
    view.check_button.click()
    assert not view.dense_button.isVisible() and "70796" in view.check_label.text(), view.check_label.text()
    log(view.check_label.text())
    area.ensureWidgetVisible(view.check_label)
    yield 220
    assert view.grab().save(str(root/"48-graded.png"))
    manager.close()
