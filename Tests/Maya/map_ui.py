"""Interact with real Maya 2022 windows for fitted motion textures."""
from hashlib import sha256
import json
import os
import time

from maya import cmds
from pyrrha_physics._qt import QtWidgets

from map_task import setup


def checks(root, log, trigger):
    from pyrrha_physics import clip_meta, i18n, manager, map_meta, tasks
    take = os.getenv("PYRRHA_GUI_DEMO")
    job = tasks.instance()
    maps = job.maps
    long_shot = take and take.startswith("SleeveReceiver_")
    key = os.getenv("PYRRHA_GUI_SNAPSHOT")
    expected = os.getenv("PYRRHA_GUI_RECEIPT")
    if take:
        project = root.parents[1]
        record = "capture.json" if long_shot else "solve.json"
        doc = json.loads((project/"data"/take/record).read_bytes())
        path = project/(doc["scene"] if long_shot else doc["versions"]["Return90"]["scene"])
        sha = sha256(path.read_bytes()).hexdigest()
        if long_shot:
            assert sha == doc["sceneSha256"]
        cmds.workspace(project.as_posix(), openWorkspace=True)
        cmds.file(path.as_posix(), open=True, force=True, prompt=False)
        ref = (map_meta if long_shot else clip_meta).Ref(project.resolve(), key, expected)
        ref.check()
        start = 55.375 if long_shot else 45.375
        target = "Knit"
    else:
        project = root/"GUI Test"
        job, ref, target, mesh, group = setup(project, split_uv=True)
        start = -.625
    cmds.currentTime(start)
    cmds.select(target, replace=True)
    yield 520
    trigger("Bake Pose Maps…")
    yield 550

    def dock():
        widget = manager.show()
        widget.setFixedSize(302, 823)
        widget.tabs.setCurrentIndex(widget.OUTPUT)
        widget.output.mode.setCurrentIndex(1)
        return widget, widget.output.poses

    def wait(phase, timeout=100):
        end = time.monotonic()+timeout
        while job.active:
            assert time.monotonic()<end, (job.phase, job.message)
            yield 50
        yield 600
        assert job.phase == phase, (phase, job.phase, job.message)
        log(phase+" "+job.message)
        check_errors()

    def check_errors():
        errors = (root/"steps.log").read_text(encoding="utf8")
        assert "UI error" not in errors, errors[-1300:]

    def peek():
        end = time.monotonic()+20
        while dialog.peek.process or dialog.peek.timer.isActive() or not dialog.peek.summary:
            assert not dialog.peek.error and time.monotonic()<end, (dialog.peek.error, dialog.guide.text())
            yield 80
        yield 180
        assert dialog.run.isEnabled(), (dialog.note.text(), dialog.guide.text())
        check_errors()

    def grab(name):
        assert dialog.grab().save(str(root/("maps-"+name+".png")))
        log("{} {} {} {}".format(name, dialog.size(), dialog.note.text(), dialog.guide.text()))
        assert dialog.scroll.horizontalScrollBar().maximum() == 0, dialog.scroll.widget().minimumSizeHint()
        assert dialog.note.height() >= dialog.note.heightForWidth(dialog.note.width())
        for btn in dialog.findChildren(QtWidgets.QPushButton):
            if btn.isVisible():
                assert not btn.autoDefault() and not btn.isDefault()
                assert btn.width() >= btn.fontMetrics().horizontalAdvance(btn.text()) + 4, (btn.text(), btn.size())
        check_errors()

    view, page = dock()
    yield 560
    assert page.maps.isEnabled() and page.maps.isVisible()
    if long_shot:
        page.maps.click()
        yield 260
        dialog = page.map_dialog
        dialog.mode.setCurrentIndex(1)
        i = dialog.list.findData(key)
        assert i >= 0 and dialog.list.count() >= 2
        for j in (i, (i+1)%dialog.list.count(), i):
            dialog.list.setCurrentIndex(j)
            yield 125
        yield from peek()
        assert not maps.ready() and "尚未复核" in dialog.heading.text()
        assert dialog.selected() == ref and dialog.peek.summary["id"] == key
        assert dialog.doc["count"] == 120 and dialog.doc["peaks"]["nonPositiveZ"]["value"] == 3499
        grab("sleeve")
        for i, (frame, number) in enumerate(((58, "0035"), (55, "0032"), (55, "0032"),
                                             (54, "0031"), (54, "0031"))):
            link = dialog.risks.entries[i][2]
            assert number in link.text()
            link.click()
            assert cmds.currentTime(q=True) == frame, dialog.note.text()
        dialog.resize(335, 476)
        yield 360
        grab("sleeve-small")
        dialog.run.click()
        assert maps.active
        yield 500
        dialog.cancel.click()
        yield from wait("cancelled")
        assert not maps.ready() and not dialog.open.isVisible()
        dialog.close()
        assert sha == sha256(path.read_bytes()).hexdigest()
        log("120 frame index, risks, numbering, cancellation and source identity OK")
        manager.close()
        yield 300
        return

    page.clip.click()
    yield 380
    clip = page.clip_dialog
    clip.mode.setCurrentIndex(1)
    i = clip.list.findData(ref.id)
    assert i >= 0
    clip.list.setCurrentIndex(i)
    yield 950
    assert clip.run.isEnabled(), clip.guide.text()
    clip.run.click()
    yield from wait("clipVerified")
    clip.check.click()
    yield from wait("clipReviewed")
    assert clip.apply.isEnabled()
    clip.apply.click()
    yield 630
    assert job.clip.preview and clip.maps.isVisible(), clip.note.text()
    clip.maps.click()
    yield 470
    dialog = page.map_dialog
    assert dialog.isVisible()
    clip.close()
    yield 400
    page.maps.click()
    assert dialog is page.map_dialog
    assert dialog.shape()==job.clip.preview["shape"] and dialog.run.isEnabled(), dialog.guide.text()
    assert not dialog.apply.isVisible()
    if not take:
        original = job.clip.preview["transform"]
        new_name = cmds.rename(original, "Garment_"+"SleeveCuff"*9)
        yield 620
        assert new_name.split("|")[-1] in dialog.shape() and dialog.run.isEnabled()
    initial = cmds.ls(type="file")
    assert ref.id[:12] in dialog.guide.text()
    assert dialog.seams.isVisible() and not dialog.seams.isChecked()
    grab("start")
    dialog.run.click()
    assert not dialog.seams.isEnabled()
    assert maps.active
    dialog.cancel.click()
    yield from wait("cancelled")
    assert not maps.ready() and not dialog.apply.isEnabled()
    dialog.run.click()
    yield from wait("mapReview")
    assert dialog.apply.isEnabled() and not dialog.open.isVisible()
    assert dialog.doc["firstFrame"]==(44 if take else -1)
    assert abs(cmds.currentTime(q=True)-start)<1.e-6
    assert "seamPadding" not in dialog.doc
    grab("review")
    if not take:
        key = dialog.approved
        dialog.seams.click()
        yield 250
        assert dialog.seam_help.isVisible() and not maps.reviewed() and not dialog.approved
        assert not dialog.apply.isEnabled() and dialog.doc is None
        dialog.run.click()
        assert not dialog.seams.isEnabled()
        yield from wait("mapReview")
        assert dialog.approved and dialog.approved != key
        assert dialog.doc["seamPadding"]["pixels"] > 0 and "候选像素" in dialog.summary.text()
        grab("cut-review")
    original_size = dialog.size()
    dialog.resize(332, 465)
    yield 480
    grab("compact")
    dialog.resize(original_size)
    yield 400
    for i, (_, _, link) in enumerate(dialog.risks.entries):
        stat = dialog.risks.data[i][1]
        frame = stat["frame"]
        assert "{:04d}".format(frame-dialog.doc["firstFrame"]+1) in link.text()
        link.click()
        assert cmds.currentTime(q=True) == frame, dialog.note.text()
        assert maps.reviewed(), dialog.note.text()
    dialog.mode.setCurrentIndex(1)
    yield 240
    assert not maps.reviewed() and not dialog.apply.isEnabled()
    dialog.mode.setCurrentIndex(0)
    yield 200
    assert dialog.run.isEnabled()
    dialog.run.click()
    yield from wait("mapReview")
    assert dialog.apply.isEnabled()
    dialog.apply.click()
    assert maps.active and not dialog.apply.isEnabled()
    dialog.close()
    manager.close()
    yield 600
    view, page = dock()
    yield 460
    page.maps.click()
    yield 300
    dialog = page.map_dialog
    yield from wait("mapVerified")
    assert maps.ready() and dialog.open.isVisible(), (dialog.guide.text(),dialog.note.text())
    if not take:
        assert dialog.seams.isChecked() and "seamPadding" in dialog.doc
        dialog.seams.click()
        yield 120
        assert not dialog.open.isVisible() and not dialog.material.action.isVisible()
        dialog.seams.click()
        yield 120
        assert dialog.open.isVisible() and dialog.doc["seamPadding"]["version"] == 1
    assert cmds.ls(type="file") == initial
    grab("verified")
    package = maps.ref

    def start_look():
        button = dialog.material.action
        assert button.isVisible() and button.isEnabled(), (dialog.note.text(), dialog.material.hint.text())
        assert dialog.material.approval is None
        button.click()
        assert job.shading and job.active and dialog.cancel.isVisible(), dialog.note.text()

    def accepted():
        start_look()
        yield from wait("materialReview")
        assert job.material.reviewed() and dialog.material.approval
        assert dialog.material.action.isEnabled() and "确认安装" in dialog.material.action.text()
        assert "UV" in dialog.note.text() and "→" in dialog.note.text(), dialog.note.text()
        assert not cmds.ls(type="file") or cmds.ls(type="file") == initial

    start_look()
    dialog.cancel.click()
    yield from wait("cancelled")
    assert not job.material.reviewed()
    yield from accepted()
    old = job.material.approval
    dialog.mode.setCurrentIndex(1)
    yield from peek()
    assert not job.material.approval and dialog.selected() == package
    assert not dialog.seams.isVisible()
    if not take:
        assert dialog.doc["seamPadding"]["pixels"] > 0 and "候选像素" in dialog.summary.text()
    dialog.mode.setCurrentIndex(0)
    yield 300
    yield from accepted()
    assert old != job.material.approval
    grab("material")
    approval, shape = dialog.material.approval, dialog.shape()
    for code in ("te", "ur", "zh"):
        view.language.setCurrentIndex(view.language.findData(code))
        yield 200
        assert dialog.material.approval == approval and dialog.shape() == shape
        assert dialog.material.action.text() == i18n.tr("确认安装预览材质")
        assert dialog.risks.entries[1][0].text() == i18n.tr("非正 Z")
        assert dialog.mode.tabText(1) == dialog.mode.picker.itemText(1) == i18n.tr("工程贴图")
        assert i18n.tr("请确认只更换独立预览的材质。") in view.status.text()
        assert dialog.isRightToLeft() == (code in i18n.RIGHT_TO_LEFT)
    size = dialog.size()
    dialog.resize(336, 500)
    yield 320
    grab("material-small")
    dialog.resize(size)
    yield 300
    dialog.close()
    yield 300
    assert not job.material.reviewed()
    page.maps.click()
    yield 500
    dialog = page.map_dialog
    dialog.mode.setCurrentIndex(0)
    yield 220
    yield from accepted()
    dialog.material.action.click()
    assert job.material.active
    dialog.cancel.click()
    yield from wait("cancelled")
    assert cmds.ls(type="file") == initial
    yield from accepted()
    dialog.material.action.click()
    yield from wait("materialApplied")
    result = job.material.result
    assert cmds.objExists(result["file"]) and not dialog.material.action.isVisible()
    assert "已连接" in dialog.note.text(), dialog.note.text()
    grab("applied")
    cmds.undo()
    yield 740
    assert not cmds.objExists(result["file"]) and dialog.material.action.isEnabled(), dialog.note.text()
    cmds.redo()
    yield 730
    assert cmds.objExists(result["file"]) and "已连接" in dialog.note.text()
    cmds.undo()
    yield 650
    assert not cmds.objExists(result["file"]) and cmds.ls(type="file") == initial

    dialog.mode.setCurrentIndex(1)
    dialog.list.setCurrentIndex(dialog.list.findData(package.id))
    yield from peek()
    assert dialog.selected() == package and dialog.run.isEnabled()
    dialog.run.click()
    yield from wait("mapVerified")
    assert maps.ref == package and maps.ready()
    grab("history")
    yield from accepted()
    dialog.material.action.click()
    yield from wait("materialApplied")
    assert job.material.result["id"] == package.id
    shape = job.material.result["shape"]
    for item in (shape+".f[0]", shape):
        cmds.sets(item, edit=True, forceElement="initialShadingGroup")
        yield 640
        assert "分配已改变" in dialog.note.text() and not dialog.material.action.isVisible(), dialog.note.text()
        cmds.undo()
        yield 640
        assert "已连接" in dialog.note.text(), dialog.note.text()
    cmds.undo()
    yield 560
    assert not cmds.objExists(job.material.result["file"])
    log("Two material entry points, approval, cancellation, undo and redo OK")
    if not take:
        reader = job.clip.preview["reader"]
        cmds.currentTime(2.625)
        cmds.setAttr(reader+".enabled", False)
        dialog.risks.entries[0][2].click()
        assert cmds.currentTime(q=True) == 2.625 and dialog.error
        cmds.undo()
        dialog.risks.entries[0][2].click()
        assert not dialog.error and cmds.currentTime(q=True) == maps.result["report"]["peaks"]["beyondThreshold"]["frame"]
        cmds.file(new=True, force=True)
        yield 650
        assert not maps.ready() and not dialog.open.isVisible()
        dialog.risks.entries[0][2].click()
        assert dialog.error
    if take:
        assert sha256(path.read_bytes()).hexdigest() == sha
    check_errors()
    log("Motion textures {} {}".format(package.id, package.stamp))
    dialog.close()
    manager.close()
    yield 400
