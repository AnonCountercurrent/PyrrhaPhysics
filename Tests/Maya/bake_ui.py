"""Use the staged menu, dock and the real standalone baking worker."""
from hashlib import sha256
import json
import os
import time

from maya import cmds
from fixture import only, swatch
from playback import diagnostic


def checks(root, log, trigger):
    from pyrrha_physics import manager, tasks
    from pyrrha_physics.pose_report import Details

    controller = tasks.instance()
    job = controller.bake

    def grab(name):
        assert view.grab().save(str(root / ("57-" + name + ".png")))
        bar = view.tabs.currentWidget().horizontalScrollBar()
        if bar.maximum():
            log("Minimum widths " + str([(w.objectName(), type(w).__name__, w.minimumSizeHint().width(),
                                        w.width()) for w in (page, page.form, page.uv, page.more,
                                        page.extra, page.target, page.frames, page.add, page.details,
                                        page.confirm, view.output.mode, view.output.source)]))
        assert not bar.maximum(), (name, bar.maximum(), view.size())

    def wait():
        end = time.monotonic() + 45
        while controller.active:
            assert time.monotonic() < end, (controller.phase, controller.message)
            yield 50
        yield 450

    swatch()
    cmds.pyrCreateCloth()
    trigger("Bake Pose Maps…")
    view = manager.show()
    view.setFixedSize(290, 750)
    page = view.output.poses
    yield 900
    assert view.tabs.currentIndex() == view.OUTPUT and view.output.mode.currentIndex() == 1
    assert not page.form.isVisible() and not page.inspect.isVisible()
    cmds.pyrAttachCache(diagnostic("early"))
    yield 500
    assert not page.form.isVisible() and "诊断" in page.source.text(), page.source.text()
    grab("diagnostic")
    manager.close()
    yield 350

    project = root.parents[1]
    sample = os.environ["PYRRHA_GUI_DEMO"]
    info = json.loads((project / "data" / sample / "contact.json").read_bytes())
    cmds.workspace(project.as_posix(), openWorkspace=True)
    scene = project / info["scene"]
    saved = sha256(scene.read_bytes()).hexdigest()
    cmds.file(scene.as_posix(), open=True, force=True)
    cmds.currentTime(60)
    cmds.select("Display")
    w = only("pyrWrap")
    cache = only("pyrCache")
    mounted = cmds.getAttr(cache + ".manifestPath")
    src = (project / mounted).read_bytes()
    trigger("Bake Pose Maps…")
    view = manager.show()
    view.setFixedSize(328, 895)
    page = view.output.poses
    yield 800
    assert page.chosen()[0] == w and page.chosen()[2] == "wrapOutput", page.chosen()
    assert page.target.count() == 3 and page.uv.currentData() == "map1", page.uv.currentText()
    assert page.inspect.isEnabled() and not page.confirm.isEnabled()
    page.frames.setText("61, 61")
    page.inspect.click()
    assert not controller.active and "重复" in page.note.text()
    page.frames.setText("59，85")
    page.add.click()
    assert page.frames.text() == "59, 60, 85"
    page.more.click()
    yield 320
    grab("options")
    page.more.click()
    page.inspect.click()
    assert controller.active and controller.baking and view.cancel.isVisible()
    view.cancel.click()
    yield 250
    assert controller.phase == "cancelled" and not job.snapshot
    page.inspect.click()
    assert controller.active and not view.run_button.isEnabled()
    yield from wait()
    grab("checked")
    assert controller.phase == "reviewed" and page.confirm.isEnabled(), (
        job.message, page.note.text(), page.status.text(), job.request.watch.changed)
    assert not (job.snapshot.parent / "textures").exists()
    assert job.report["capture"]["frames"] == [59, 60, 85]
    assert job.report["mapping"]["anchors"] == 822
    assert job.report["samples"][1]["stats"]["nonPositiveZ"] > 0
    page.details.click()
    yield 420
    dialog = next(obj for obj in page.findChildren(Details) if obj.isVisible())
    assert dialog.model.rowCount() == 3
    assert dialog.grab().save(str(root / "57-table.png"))
    dialog.close()
    page.depth.setCurrentIndex(1)
    assert not page.confirm.isEnabled()
    page.depth.setCurrentIndex(0)
    assert page.confirm.isEnabled()
    page.target.setCurrentIndex(1)
    assert not page.confirm.isEnabled() and page.chosen()[2] == "wrapInput"
    page.target.setCurrentIndex(0)
    assert page.confirm.isEnabled()
    log("Reviewed, verified frame choices, risk report and stale option protection.")
    page.confirm.click()
    assert controller.active and not page.confirm.isEnabled()
    manager.close()
    yield 230
    trigger("Bake Pose Maps…")
    view = manager.show()
    page = view.output.poses
    view.setFixedSize(328, 895)
    yield from wait()
    grab("published")
    assert controller.phase == "baked" and job.output, (job.message, page.note.text())
    assert job.output.samefile(controller.directory)
    batch = json.loads((job.output / "batch.json").read_bytes())
    assert batch["report"] == job.report
    assert page.open_folder.isVisible() and page.details.isVisible()
    assert page.frames.text() == "59, 60, 85" and not page.confirm.isVisible()
    first = job.output
    assert (first / "frame-60" / "normal.png").is_file()
    log("Published " + str(first))
    view.setFixedSize(230, 735)
    yield 450
    view.tabs.currentWidget().ensureWidgetVisible(page.open_folder)
    yield 300
    grab("narrow")
    page.more.click()
    yield 250
    view.tabs.currentWidget().ensureWidgetVisible(page.distance)
    yield 300
    grab("narrow-options")
    page.more.click()
    page.target.setCurrentIndex(1)
    page.frames.setText("60")
    page.width_field.setValue(512)
    page.height_field.setValue(512)
    page.inspect.click()
    yield from wait()
    assert job.phase == "reviewed" and job.report["capture"]["receiver"]["kind"] == "wrapInput"
    assert job.report["samples"][0]["contact"] is None
    assert page.confirm.isEnabled()
    cmds.setAttr(cache+".enabled", False)
    page.confirm.click()
    assert not controller.active and not page.confirm.isEnabled()
    cmds.undo()
    assert (first / "batch.json").is_file()
    assert cmds.currentTime(query=True) == 60 and cmds.ls(sl=True) == ["Display"]
    assert cmds.getAttr(cache+".manifestPath") == mounted
    assert (project / mounted).read_bytes() == src and sha256(scene.read_bytes()).hexdigest() == saved
    assert "UI error" not in (root / "steps.log").read_text("utf8")
    log("Dock recovery, skinned input, cache change and scene preservation passed.")
    # A disposable, frozen copy from the bind frame is independent of the wrap.
    cmds.currentTime(0)
    independent = cmds.duplicate("Display", returnRootsOnly=True, name="GameReceiver")[0]
    cmds.select(independent)
    yield 500
    page.target.setCurrentIndex(page.target.findData("mesh"))
    page.pick.click()
    page.frames.setText("0, 60")
    assert page.chosen()[2] == "mesh" and page.chosen()[1], page.chosen()
    page.inspect.click()
    yield from wait()
    assert job.phase == "reviewed" and page.confirm.isEnabled(), (
        job.phase, job.message, page.note.text(), page.status.text())
    assert job.report["capture"]["receiver"]["kind"] == "mesh"
    assert job.report["samples"][1]["contact"] is None
    view.tabs.currentWidget().ensureWidgetVisible(page.confirm)
    yield 300
    grab("mesh")
    page.confirm.click()
    yield from wait()
    assert job.phase == "baked" and (job.output / "frame-0" / "risk.png").is_file()
    assert job.output != first and (first / "batch.json").is_file()
    assert "UI error" not in (root / "steps.log").read_text("utf8")
    log("Confirmed independent receiver " + str(job.output))
    manager.close()
    yield 300
