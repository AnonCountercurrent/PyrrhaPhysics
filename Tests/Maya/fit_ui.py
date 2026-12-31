"""Fit a real mounted sleeve and inspect approval or refusal through the dock."""
from hashlib import sha256
import json
import os
import time

from maya import cmds

from fixture import only
from sleeve_correct import close, points


def checks(root, log, trigger):
    from pyrrha_physics import i18n, manager, tasks
    from pyrrha_physics.locate import selected_vertices
    controller = tasks.instance()
    job = controller.fit
    project = root.parents[1]
    take = os.environ["PYRRHA_GUI_DEMO"]
    meta = json.loads((project/"data"/take/"solve.json").read_bytes())
    pose = "Turn" if "Turn" in meta["versions"] else "Flex120"
    src = meta["versions"][pose]
    file = project/src["scene"]
    digest = sha256(file.read_bytes()).hexdigest()
    end = meta["end"]
    target = meta["target"]
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file(file.as_posix(),open=True,force=True,prompt=False)
    cmds.currentTime(end)
    assert src["verified"] and meta["vertices"]==80806
    cmds.select(target,replace=True)
    trigger("Bake Pose Maps…")
    yield 650

    def dock():
        view = manager.show()
        view.setFixedSize(302,820)
        view.tabs.setCurrentIndex(view.OUTPUT)
        view.output.mode.setCurrentIndex(1)
        return view,view.output.poses

    def wait():
        timeout = time.monotonic()+85
        while controller.active:
            assert time.monotonic()<timeout,(controller.phase,controller.message)
            yield 35
        yield 550

    def snap(widget,name):
        assert widget.grab().save(str(root/("fit-"+name+".png")))
        if hasattr(widget,"scroll") and hasattr(widget,"note"):
            note = widget.note
            assert note.height() >= note.heightForWidth(note.width()),(name,note.size(),note.text())

    view,page = dock()
    yield 500
    assert page.fit.isVisible() and not page.fit.isEnabled()
    page.target.setCurrentIndex(page.target.findData("mesh"))
    page.pick.click()
    page.frames.setText("{}, {}".format(end-1,end))
    page.denominator.setValue(7)
    page.width_field.setValue(256)
    page.height_field.setValue(256)
    assert page.inspect.isEnabled(),page.note.text()
    page.inspect.click()
    yield from wait()
    assert page.fit.isEnabled(),(page.status.text(),controller.message,page.note.text())
    assert view.tabs.currentWidget().horizontalScrollBar().maximum()==0
    snap(view,"page")
    page.fit.click()
    yield 200
    dialog = page.fit_dialog
    assert dialog.run.isEnabled() and not dialog.apply.isEnabled(),dialog.note.text()
    assert dialog.frame.currentData()==end and not dialog.refine.isChecked()
    if pose=="Flex120":
        dialog.refine.click()
    cmds.select(target)
    dialog.lock.click()
    assert "顶点" in dialog.note.text() and not dialog.locked,dialog.note.text()
    cmds.select(target+".vtx[3:5]",replace=True)
    dialog.lock.click()
    assert dialog.locked==[3,4,5],dialog.note.text()
    dialog.clear.click()
    assert not dialog.locked
    dialog.run.click()
    assert controller.active and controller.fitting
    dialog.cancel.click()
    yield from wait()
    assert job.phase=="cancelled" and not dialog.apply.isEnabled(),dialog.note.text()
    original = points(target)
    sel = cmds.ls(sl=True,long=True)
    dialog.run.click()
    assert job.active,dialog.note.text()
    dialog.close()
    manager.close()
    yield 420
    view,page = dock()
    yield 320
    assert page.fit.isEnabled(),(page.status.text(),view.status.text())
    page.fit.click()
    dialog = page.fit_dialog
    assert dialog and dialog.isVisible(),page.note.text()
    assert dialog.refine.isChecked()==(pose=="Flex120")
    if job.active:
        assert dialog.cancel.isVisible()
        snap(dialog,"running")
    yield from wait()
    assert job.result and not dialog.apply.isEnabled(),(job.message,dialog.note.text())
    assert cmds.currentTime(q=True)==end and cmds.ls(sl=True,long=True)==sel
    close(points(target),original)
    assert job.result["source"]["jobId"]==src["job"]
    assert job.result["accepted"]==(pose=="Flex120")
    assert not cmds.ls(type="blendShape")
    snap(dialog,pose)
    dialog.resize(332,460)
    yield 250
    snap(dialog,"small")
    assert not dialog.scroll.horizontalScrollBar().maximum(),(dialog.size(),dialog.scroll.widget().minimumSizeHint())
    dialog.scroll.verticalScrollBar().setValue(dialog.scroll.verticalScrollBar().maximum())
    snap(dialog,"narrow")
    assert dialog.high.isEnabled() and dialog.low.isEnabled(),dialog.note.text()
    dialog.high.click()
    hi = job.result["report"]["after"]["worst"]
    lo = job.result["report"]["final"]["furthest"]
    assert selected_vertices(job.request.source,80806,"high")==[hi],cmds.ls(sl=True)
    dialog.low.click()
    assert selected_vertices(job.request.shape,1702,"low")==[lo],cmds.ls(sl=True)
    log("Located {} high {} low {} · {}".format(pose,hi,lo,job.token))
    if pose=="Turn":
        assert not dialog.check.isEnabled() and not dialog.apply.isEnabled()
        assert "超限" in dialog.report.text() and "192" in dialog.report.text()
        assert not (job.folder/"points.bin").exists()
    else:
        assert dialog.check.isEnabled() and not dialog.apply.isEnabled()
        dialog.check.click()
        assert dialog.apply.isEnabled(),dialog.note.text()
        detail = job.result["report"]["refinement"]
        assert detail["decision"]=="refined" and "采用第" in dialog.report.text()
        assert detail["baseline"]["p95Mm"]>job.result["report"]["after"]["p95Mm"]
        dialog.refine.click()
        assert not dialog.apply.isEnabled() and not dialog.check.isEnabled()
        dialog.refine.click()
        assert not dialog.apply.isEnabled() and dialog.check.isEnabled()
        dialog.check.click()
        assert dialog.apply.isEnabled()
        dialog.budget.setValue(81)
        assert not dialog.apply.isEnabled() and not dialog.check.isEnabled()
        dialog.budget.setValue(80)
        assert not dialog.apply.isEnabled() and dialog.check.isEnabled()
        cmds.currentTime(end-1)
        yield 550
        assert not dialog.check.isEnabled()
        dialog.jump.click()
        assert cmds.currentTime(q=True)==end and dialog.check.isEnabled()
        dialog.frame.setCurrentIndex(0)
        assert not dialog.check.isEnabled()
        dialog.frame.setCurrentIndex(1)
        dialog.check.click()
        assert dialog.apply.isEnabled(),dialog.note.text()
        page.frames.setText(str(end))
        yield 480
        assert not dialog.apply.isEnabled()
        page.frames.setText("{}, {}".format(end-1,end))
        yield 500
        assert dialog.check.isEnabled() and not dialog.apply.isEnabled()
        dialog.check.click()
        assert dialog.apply.isEnabled(),dialog.note.text()
        yield 250
        snap(dialog,"confirmed")
        approval, settings = dialog.approved, dialog.settings()
        for code in ("ar", "es", "zh"):
            view.language.setCurrentIndex(view.language.findData(code))
            yield 180
            assert dialog.settings() == settings and dialog.approved == approval
            assert dialog.apply.isEnabled() and dialog.apply.text() == i18n.tr("确认安装修正")
            assert i18n.tr("原低模、无约束、最终 P95（mm）") in dialog.report.text()
        previous = controller.bake.snapshot
        dialog.apply.click()
        yield 600
        assert job.phase=="installed" and only("blendShape"),(job.phase,job.message)
        assert not page.confirm.isEnabled() and not page.fit.isEnabled()
        snap(view,"installed")
        page.inspect.click()
        yield from wait()
        assert controller.bake.snapshot!=previous and page.confirm.isEnabled(),page.note.text()
        page.confirm.click()
        yield from wait()
        assert controller.phase=="baked",controller.message
        log("Rebaked corrected pose "+str(controller.bake.output))
        cmds.undo()
        assert not cmds.ls(type="blendShape")
        close(points(target),original)
    assert sha256(file.read_bytes()).hexdigest()==digest
    manager.close()
    log("Confirmed static receipt, identity, explicit actions and scene isolation")
    yield 150
