"""Drive continuous fits via the actual output page at Maya UI scales."""
from hashlib import sha256
import json
import os
import time

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma
from pyrrha_physics._qt import QtWidgets

from clip_audit_test import prepare
from clip_preview_test import error_mm, expected, read_samples, status
from fit_task import reject
from fixture import only


def checks(root, log, trigger):
    from pyrrha_physics import i18n, manager, tasks, pose_page
    from pyrrha_physics.locate import selected_vertices
    controller = tasks.instance()
    job = controller.clip
    take = os.getenv("PYRRHA_GUI_DEMO")
    if take:
        project = root.parents[1]
        meta = json.loads((project/"data"/take/"solve.json").read_bytes())
        src = meta["versions"]["Return90"]
        scene = project/src["scene"]
        digest = sha256(scene.read_bytes()).hexdigest()
        cmds.workspace(project.as_posix(), openWorkspace=True)
        cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
        target, text, denom, at = "Knit", "44-46", 7, 45.375
        key = os.environ["PYRRHA_GUI_SNAPSHOT"]
        reference = project/"data"/"pyrrha"/"fitClips"/key
        assert sha256((reference/"clip.json").read_bytes()).hexdigest() == os.environ["PYRRHA_GUI_RECEIPT"]
    else:
        project = root/"GUI Test"
        target, mesh, parent, path = prepare(project)
        text, denom, at = "-1-3", 2, -.625
    assert pose_page.parse("-3--1, 2, 4-6") == [-3, -2, -1, 2, 4, 5, 6]
    for invalid in ("1-3,2", "2-1", "1-8000000", "1.2", "2--1", "-2147483649-0"):
        reject(lambda:pose_page.parse(invalid))
    cmds.currentTime(at)
    cmds.select(target, replace=True)
    yield 800
    trigger("Bake Pose Maps…")
    yield 500

    def dock():
        widget = manager.show()
        widget.setFixedSize(302, 823)
        widget.tabs.setCurrentIndex(widget.OUTPUT)
        widget.output.mode.setCurrentIndex(1)
        return widget, widget.output.poses

    def wait(phase):
        end = time.monotonic()+105
        while controller.active:
            assert time.monotonic()<end, (controller.phase, controller.message)
            yield 60
        yield 480
        assert controller.phase == phase, (phase, controller.phase, controller.message)
        errors = (root/"steps.log").read_text(encoding="utf8")
        assert "UI error" not in errors, errors[-1000:]
        log("task "+phase+" "+controller.message)

    def peek():
        yield 180
        end = time.monotonic()+15
        while dialog.peek.process or dialog.peek.timer.isActive():
            assert time.monotonic()<end
            yield 40
        yield 300
        assert dialog.peek.summary and dialog.run.isEnabled(), (dialog.guide.text(),dialog.note.text())

    def grab(name):
        assert dialog.grab().save(str(root/("clip-"+name+".png")))
        log("{} {} {} {}".format(name, dialog.size(), dialog.note.text(), dialog.guide.text()))
        assert dialog.scroll.horizontalScrollBar().maximum() == 0, dialog.scroll.widget().minimumSizeHint()
        assert dialog.note.height() >= dialog.note.heightForWidth(dialog.note.width()), dialog.note.text()
        for btn in (dialog.check, dialog.apply, dialog.run, dialog.cancel):
            if btn.isVisible():
                assert btn.width() >= btn.minimumSizeHint().width(), (btn.text(), btn.size())
                assert not btn.isDefault() and not btn.autoDefault()

    view, page = dock()
    yield 480
    assert page.clip.isVisible() and page.clip.isEnabled()
    if take:
        page.clip.click()
        yield 220
        dialog = page.clip_dialog
        assert dialog.mode.currentIndex() == 1 and dialog.isVisible()
        i = dialog.list.findData(key)
        assert i >= 0
        dialog.list.setCurrentIndex(i)
        yield from peek()
        assert "44" in dialog.summary.text() and not dialog.check.isEnabled()
        grab("prior")
        dialog.run.click()
        assert controller.active
        yield from wait("clipVerified")
        assert job.ref.id == key and job.result["substeps"] == 8
        dialog.check.click()
        yield from wait("clipReviewed")
        assert job.proof["total"] == 17 and dialog.apply.isEnabled()
        grab("history")
        dialog.close()
        yield 220
        assert not job.reviewed() and not cmds.ls(type="pyrFitClip")
    cmds.select(target, replace=True)
    page.target.setCurrentIndex(page.target.findData("mesh"))
    page.pick.click()
    if not take:
        page.uv.setCurrentIndex(page.uv.findData("second"))
    page.frames.setText(text)
    page.denominator.setValue(denom)
    page.width_field.setValue(128)
    page.height_field.setValue(128)
    assert page.inspect.isEnabled(), page.note.text()
    page.inspect.click()
    yield from wait("reviewed")
    assert page.frames.text() == text and page.fit.isEnabled(), page.status.text()
    assert not view.tabs.currentWidget().horizontalScrollBar().maximum()
    assert view.grab().save(str(root/"clip-page.png"))
    page.clip.click()
    yield 300
    dialog = page.clip_dialog
    page.clip.click()
    assert page.clip_dialog is dialog and dialog.isVisible()
    assert dialog.mode.currentIndex()==0 and dialog.run.isEnabled(), (dialog.guide.text(), dialog.note.text())
    form = dialog.settings
    assert form.first.value()==(44 if take else -1) and form.last.value()==(46 if take else 3)
    form.first.setValue(form.last.value())
    assert not dialog.run.isEnabled()
    form.first.setValue(44 if take else -1)
    form.lock.click()
    assert "顶点" in dialog.note.text()
    cmds.select(target+".vtx[3:5]", replace=True)
    form.lock.click()
    assert form.locked == (3,4,5), dialog.note.text()
    form.clear.click()
    assert not form.locked
    if not take:
        form.budget.setValue(.01)
        form.maximum.setValue(.001)
        dialog.run.click()
        yield from wait("clipRejected")
        assert not dialog.apply.isEnabled() and not dialog.check.isEnabled()
        grab("rejected")
        form.more.setChecked(True)
        form.maximum.setValue(5.)
    form.budget.setValue(120.)
    form.refine.click()
    yield 320
    grab("new")
    initial = dialog.size()
    dialog.resize(332, 466)
    yield 220
    grab("new-small")
    dialog.resize(initial)
    yield 140
    dialog.run.click()
    assert job.active and controller.clipping and dialog.cancel.isVisible()
    dialog.cancel.click()
    yield from wait("cancelled")
    assert not dialog.apply.isEnabled()
    dialog.run.click()
    assert job.active
    dialog.close()
    manager.close()
    yield 650
    view, page = dock()
    yield 540
    assert page.clip.isEnabled()
    page.clip.click()
    yield 350
    dialog = page.clip_dialog
    assert dialog.settings.refine.isChecked() and dialog.settings.budget.value() == 120
    if job.active:
        grab("progress")
    yield from wait("clipVerified")
    assert dialog.check.isEnabled() and not dialog.apply.isEnabled(), (dialog.guide.text(),dialog.note.text())
    assert not cmds.ls(type="pyrFitClip") and abs(cmds.currentTime(q=True)-at) < 1.e-8
    if take:
        assert read_samples(job.ref.folder) == read_samples(reference)
    key = job.ref.id
    grab("checked")
    for i, kind in ((2, "source"), (3, "receiver")):
        stat = job.result["metrics"][("maximum" if i==2 else "movement")]
        dialog.metrics.entries[i][2].click()
        mesh = cmds.ls(job.result[kind]["shapeId"],long=True)[0]
        assert selected_vertices(mesh, job.result[kind]["vertices"], kind) == [stat["vertex"]]
        assert cmds.currentTime(q=True) == stat["frame"]
    dialog.metrics.entries[4][2].click()
    if take:
        assert cmds.currentTime(q=True) == at
    dialog.check.click()
    assert job.active and not dialog.apply.isEnabled()
    dialog.cancel.click()
    yield from wait("cancelled")
    assert not job.reviewed()
    dialog.check.click()
    yield from wait("clipReviewed")
    assert dialog.apply.isEnabled()
    dialog.settings.correction.setValue(.3)
    assert not dialog.check.isEnabled() and not dialog.apply.isEnabled()
    dialog.settings.correction.setValue(1.5)
    assert dialog.check.isEnabled() and not dialog.apply.isEnabled()
    dialog.check.click()
    yield from wait("clipReviewed")
    grab("review")
    # Switching captions must not look like editing the settings or selecting
    # a different saved clip. Both operations release the inspection token.
    proof, settings = dialog.approved, dialog.settings.values()
    for code in ("ar", "zh-TW", "zh"):
        view.language.setCurrentIndex(view.language.findData(code))
        yield 160
        assert dialog.approved == proof and dialog.apply.isEnabled()
        assert dialog.settings.values() == settings and page.frames.text() == text
        assert dialog.mode.tabText(0) == dialog.mode.picker.itemText(0) == i18n.tr("新建片段")
        assert i18n.tr("拟合前 P95") == dialog.metrics.entries[0][0].text()
        assert i18n.tr("请检查报告，再确认创建独立预览。") in view.status.text()
        assert dialog.apply.text() == i18n.tr("确认创建预览")
    initial = dialog.size()
    dialog.resize(332, 466)
    yield 350
    grab("narrow")
    dialog.scroll.verticalScrollBar().setValue(dialog.scroll.verticalScrollBar().maximum()//2)
    yield 180
    grab("middle")
    dialog.scroll.verticalScrollBar().setValue(dialog.scroll.verticalScrollBar().maximum())
    yield 200
    grab("bottom")
    dialog.resize(initial)
    dialog.mode.setCurrentIndex(1)
    assert not dialog.apply.isEnabled()
    i = dialog.list.findData(key)
    assert i >= 0, (key, dialog.list.count())
    for index in [0, min(1, dialog.list.count()-1), i]:
        dialog.list.setCurrentIndex(index)
    yield from peek()
    assert dialog.peek.summary["id"] == key
    assert not dialog.apply.isEnabled()
    dialog.run.click()
    yield from wait("clipVerified")
    assert dialog.check.isEnabled() and not dialog.apply.isEnabled()
    dialog.check.click()
    yield from wait("clipReviewed")
    assert dialog.apply.isEnabled()
    # Project history has its own selection and approval.
    proof = dialog.approved
    for code in ("fr", "zh"):
        view.language.setCurrentIndex(view.language.findData(code))
        yield 120
        assert dialog.selected().id == key and dialog.approved == proof and dialog.apply.isEnabled()
    def undo_state(stage):
        log("{} undo {} top {!r} redo {!r}".format(stage, cmds.undoInfo(q=True,state=True),
            cmds.undoInfo(q=True, undoName=True), cmds.undoInfo(q=True, redoName=True)))

    undo_state("before")
    dialog.apply.click()
    undo_state("clicked")
    yield 600
    undo_state("displayed")
    assert job.phase == "clipPreview" and not dialog.apply.isEnabled(), dialog.note.text()
    status(job.preview, "clip")
    grab("preview")
    assert cmds.undoInfo(q=True, undoName=True) == "Pyrrha motion preview"

    # The currentTime command creates an undo entry. Exercise playback
    # through the animation API without adding edits above the creation.
    def play(t):
        oma.MAnimControl.setCurrentTime(om.MTime(t, om.MTime.uiUnit()))
        assert abs(cmds.currentTime(q=True)-t) < 1.e-8

    samples = read_samples(job.ref.folder)
    for t in (at, samples[0], samples[0]+.5):
        play(t)
        status(job.preview, "clip")
        assert error_mm(job.preview["shape"], expected(samples,t)) <= .001
    undo_state("played")
    play(samples[0]-1)
    status(job.preview, "outside")
    play(at)
    undo_state("returned")
    assert cmds.undoInfo(q=True, undoName=True) == "Pyrrha motion preview"
    cmds.undo()
    undo_state("undone")
    yield 300
    undo_state("updated")
    assert not cmds.ls(type="pyrFitClip")
    cmds.redo()
    yield 300
    assert only("pyrFitClip") == job.preview["reader"]
    status(job.preview, "clip")
    cmds.undo()
    if take:
        assert sha256(scene.read_bytes()).hexdigest() == digest
    assert "UI error" not in (root/"steps.log").read_text(encoding="utf8")
    log("clip {} {} verified through UI and undo".format(key, job.ref.stamp))
    dialog.close()
    manager.close()
    yield 220
