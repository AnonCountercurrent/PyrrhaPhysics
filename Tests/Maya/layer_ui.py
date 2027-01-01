"""Joint simulation, cache, evidence, input edits and re-open in a real Maya window."""
import json
from pathlib import Path
from hashlib import sha256
import time
from uuid import uuid4

from maya import cmds
from pyrrha_physics._qt import QtCore, QtWidgets

from layer_cache import setup, snapshot, verify


def wait_for(task, expected, log, timeout=90):
    deadline = time.monotonic()+timeout
    while task.active and time.monotonic()<deadline:
        yield 65
    log("{} {} at {}/{}".format(task.phase, task.message, task.completed, task.total))
    assert not task.active and task.phase == expected, (task.phase, task.message)
    yield 430


def color(node, name, rgb):
    shader = cmds.shadingNode("lambert", asShader=True, name=name)
    cmds.setAttr(shader + ".color", *rgb, type="double3")
    cmds.setAttr(shader + ".ambientColor", .12, .12, .12, type="double3")
    group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + "SG")
    cmds.connectAttr(shader + ".outColor", group + ".surfaceShader")
    cmds.sets(node, edit=True, forceElement=group)


def present(parts):
    color(parts[0]["result"], "DeepJade", (.065, .48, .45))
    color(parts[1]["result"], "Saffron", (.93, .42, .09))
    color("support", "Slate", (.085, .115, .16))
    cmds.setAttr("persp.translate", 12, 36.4, 20, type="double3")
    cmds.setAttr("persp.rotate", -15.5, 31, 0, type="double3")
    cmds.setAttr("perspShape.centerOfInterest", 24)
    for pane in cmds.getPanel(type="modelPanel"):
        if "persp" in cmds.modelEditor(pane, query=True, camera=True):
            cmds.modelEditor(pane, edit=True, displayAppearance="smoothShaded", grid=False,
                             displayLights="default", twoSidedLighting=True)
    cmds.select("inner")


def checks(root, log, shot):
    from pyrrha_physics import manager, review, scene, tasks
    project = root.parents[1]
    cmds.workspace(project.as_posix(), openWorkspace=True)
    parts = setup()
    for g, name in zip(parts, ("InnerLayer", "OuterLayer")):
        g["cloth"] = cmds.rename(g["cloth"], name)
    present(parts)
    task = tasks.instance()
    view = manager.show()
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.setFixedSize(max(298, 16*view.fontMetrics().height()), 800)
    for _ in range(120):
        if task.probe.device:
            break
        yield 100
    assert task.probe.device, task.probe.issue
    view.mode.setCurrentIndex(1)
    view.refresh(force=True)
    area = view.tabs.currentWidget()
    area.ensureWidgetVisible(view.joint)
    yield 390
    def narrow(label):
        area = view.tabs.currentWidget()
        log("{} horizontal scroll {}".format(label, area.horizontalScrollBar().maximum()))
        shot(view, label)
        assert area.horizontalScrollBar().maximum() == 0
    a, b = [g["cloth"] for g in parts]
    assert view.joint.isVisible() and view.joint.isEnabled() and scene.current() == a
    narrow("joint-run")
    view.joint.click()
    yield 260
    dialog = view.layer_dialog
    assert dialog.names() == (a, b) and not dialog.start.isEnabled()
    before = snapshot(parts)
    dialog.check.click()
    yield 350
    assert dialog.start.isEnabled(), (dialog.info.text(), dialog.status.text())
    assert abs(dialog.report["gapMm"] - 24) < .001 and cmds.currentTime(q=True) == 22
    assert not task.active and snapshot(parts) == before
    shot(dialog, "joint-ready")
    # The result and garment prefix alone do not identify the collider.
    table = dialog.contacts
    for index in range(table.topLevelItemCount()):
        for column in range(table.columnCount()):
            text = table.topLevelItem(index).text(column)
            assert table.fontMetrics().horizontalAdvance(text) + 6 <= table.columnWidth(column), text
    assert dialog.info.height() >= dialog.info.heightForWidth(dialog.info.width()), dialog.info.size()
    cmds.setAttr(b + ".selfContact", False)
    dialog.start.click()
    yield 320
    assert not task.active and not dialog.start.isEnabled()
    dialog.check.click()
    yield 260
    assert "自接触" in dialog.status.text()
    shot(dialog, "joint-settings")
    cmds.setAttr(b + ".selfContact", True)
    cmds.keyframe("outer.translateY", edit=True, time=(0, 0), absolute=True, valueChange=-2.4)
    dialog.check.click()
    yield 340
    assert not dialog.start.isEnabled() and dialog.select.isEnabled(), dialog.status.text()
    shot(dialog, "joint-overlap")
    dialog.select.click()
    yield 360
    assert len(cmds.ls(sl=True, flatten=True)) == 2 and cmds.currentTime(q=True) == 0, dialog.status.text()
    cmds.keyframe("outer.translateY", edit=True, time=(0, 0), absolute=True, valueChange=0)
    cmds.currentTime(22)
    cmds.select("inner")
    # Travel across the three neighboring float32 heights around 1 mm.
    y = cmds.pointPosition(parts[1]["source"]+".vtx[0]", local=True)[1]
    cmds.setAttr("inner.translateY", -30.)
    for value, sign in ((.09999999, -1), (.1, 0), (.10000002, 1)):
        cmds.keyframe("outer.translateY", edit=True, absolute=True, time=(0, 0), valueChange=value-y)
        dialog.check.click()
        yield 180
        nearest = dialog.chosen()
        assert nearest["member"] is None and dialog.start.isEnabled() == (sign > 0)
        row = dialog.contacts.currentItem()
        margin = float(row.text(3))
        assert (margin == 0 if not sign else sign*margin > 0)
        assert (float(row.text(1)) > float(row.text(2))) == (sign > 0)
        assert dialog.contacts.horizontalScrollBar().maximum() == 0
        shot(dialog, "joint-limit-{}".format(sign+1))
    cmds.setAttr("inner.translateY", 0.)
    cmds.keyframe("outer.translateY", edit=True, absolute=True, time=(0, 0), valueChange=0.)
    body, = cmds.ls(type="pyrCollider")
    radius = cmds.getAttr(body + ".radiusMm")
    cmds.keyframe("support.translateY", edit=True, time=(0, 0), absolute=True, valueChange=7.4)
    dialog.check.click()
    yield 320
    assert dialog.report and dialog.report["layersClear"] and not dialog.start.isEnabled()
    hit = dialog.chosen()
    assert hit["member"] == 1 and not hit["clear"] and body in dialog.detail.text()
    assert dialog.contacts.topLevelItemCount() == 3 and dialog.select.isEnabled()
    shot(dialog, "joint-collider")
    dialog.select.click()
    yield 320
    from layer_task import selected_start
    selected_start(dialog.report, hit)
    cmds.currentTime(22)
    cmds.select("inner")
    cmds.setAttr(body + ".enabled", False)
    dialog.check.click()
    yield 330
    assert dialog.start.isEnabled() and "没有启用" in dialog.status.text()
    assert dialog.contacts.topLevelItemCount() == 1
    cmds.setAttr(body + ".enabled", True)
    yield 550
    assert not dialog.start.isEnabled() and not dialog.report
    cmds.keyframe("support.translateY", edit=True, time=(0, 0), absolute=True, valueChange=0.)
    dialog.check.click()
    assert dialog.start.isEnabled(), dialog.status.text()
    cmds.setAttr(body + ".radiusMm", radius + .25)
    yield 550
    assert not dialog.start.isEnabled() and not dialog.report
    cmds.setAttr(body + ".radiusMm", radius)
    assert not task.active and snapshot(parts) == before
    dialog.check.click()
    yield 320
    assert dialog.start.isEnabled(), dialog.status.text()
    dialog.start.click()
    yield 80
    assert task.active and view.cancel.isEnabled()
    view.cancel.click()
    yield from wait_for(task, "cancelled", log)
    assert snapshot(parts) == before and cmds.currentTime(q=True) == 22
    view.joint.click()
    yield 310
    dialog = view.layer_dialog
    dialog.check.click()
    yield 150
    assert dialog.start.isEnabled(), dialog.status.text()
    dialog.start.click()
    yield 160
    assert task.active and not view.run_button.isEnabled() and not view.joint.isEnabled()
    shot(view, "joint-progress")
    yield from wait_for(task, "complete", log)
    assert snapshot(parts) == before and cmds.currentTime(q=True) == 22
    group = task.directory
    result = task.layers.result
    for g, doc in zip(parts, (result.doc, result.peer)):
        g["folder"] = group.parent / doc["jobId"]
        g["path"] = (g["folder"] / "result.json").relative_to(project).as_posix()
        g["resultDoc"] = doc
    log("Group {} gap {}".format(group.name, result.closest()))
    view.tabs.setCurrentIndex(view.CACHE)
    yield 410
    panel = view.versions
    assert panel.selected() == parts[0]["path"] and "两件" in panel.mount.text()
    panel.mount.click()
    yield 450
    assert panel.detach.isVisible(), panel.info.text()
    installed = snapshot(parts)
    verify(parts, group)
    panel.check.click()
    yield from wait_for(task, "checked", log)
    def label():
        return panel.items.currentItem().text()
    assert "两件已核对" in label(), label()
    assert panel.advice.isVisible() and "输入一致" in panel.advice.text()
    panel.timing.click()
    yield 290
    metrics = panel.timing_dialog
    assert metrics and metrics.isVisible() and metrics.data["layerSamples"] > 1, panel.info.text()
    shot(metrics, "joint-timing")
    old_time = cmds.currentTime(q=True)
    assert metrics.peak and metrics.peak.isVisible()
    metrics.peak.click()
    assert abs(cmds.currentTime(q=True)-metrics.peak_time) < .001
    metrics.close()
    cmds.currentTime(old_time)
    narrow("joint-cache")
    cmds.pyrSetWeights(node=b, allVertices=True, value=.8)
    yield 690
    assert "待核对" in label(), label()
    panel.check.click()
    yield from wait_for(task, "checked", log)
    assert "已过期" in label(), label()
    assert panel.advice.isVisible() and "首个差异" in panel.advice.text(), panel.advice.text()
    cmds.select("outer")
    yield 770
    assert scene.current() == b and "已过期" in label(), label()
    assert snapshot(parts) == installed
    narrow("joint-stale")
    cmds.pyrSetWeights(node=b, allVertices=True, value=1)
    cmds.select("inner")
    yield 600
    panel.check.click()
    yield from wait_for(task, "checked", log)
    assert "两件已核对" in label(), label()
    panel.source.click()
    yield 390
    assert not cmds.getAttr(parts[0]["cache"] + ".enabled") and cmds.getAttr(parts[1]["cache"] + ".enabled")
    panel.cache.click()
    yield 430
    assert snapshot(parts) == installed
    cmds.setAttr(parts[0]["cache"] + ".enabled", lock=True)
    panel.source.click()
    assert snapshot(parts) == installed and panel.cache.isChecked() and "切换失败" in panel.info.text()
    cmds.setAttr(parts[0]["cache"] + ".enabled", lock=False)
    panel.review.switch.click()
    yield 400
    assert review.active() and panel.review.body.count() == 1, panel.review.note.text()
    panel.review.switch.click()
    assert not review.active()
    panel.motion.click()
    yield 180
    movement = panel.motion_dialog
    assert movement and movement.run.isEnabled(), panel.info.text()
    movement.run.click()
    for _ in range(180):
        if not movement.job:
            break
        yield 75
    assert movement.report, movement.note.text()
    assert movement.report["whole"]["vertices"] == 81 and movement.report["jobId"] == result.doc["jobId"]
    movement.close()
    assert snapshot(parts) == installed and cmds.currentTime(q=True) == 22
    panel.metrics.click()
    yield 620
    report = panel.report
    assert report and report.isVisible() and report.selected, panel.info.text()
    assert abs(report.selected.gap*1000-result.closest()["gapMm"]) < 1.e-9
    assert report.selected.faces == result.closest()["faces"]
    shot(report, "joint-curve")
    from pyrrha_physics.locate import selected_vertices
    report.drives.click()
    yield 370
    drives = report.drive_dialog
    assert drives and drives.table.topLevelItemCount() == 2, report.notice.text()
    assert {v.owner for v in drives.values} == {0,1} and all(v.kind == "follow" for v in drives.values)
    assert installed == snapshot(parts) and cmds.currentTime(q=True) == 22
    for i in range(2):
        group_item = drives.table.topLevelItem(i)
        items = [group_item.child(j) for j in range(group_item.childCount())]
        drives.table.setCurrentItem(next(item for item in items if item.text(0)=="最大单点偏差"))
        metric = drives.selected()
        garment = parts[metric.owner]["cloth"]
        assert garment in group_item.text(0) and "已挂载" in drives.hint.text()
        drives.pick.click()
        yield 150
        check = scene.validation_info(cmds.pyrValidate(cloth=garment))
        vertex, = selected_vertices(check["result"],check["vertices"],drives.hint.text())
        assert metric.component == "vtx[{}]".format(vertex)
    shot(drives, "joint-follow")
    drives.close()
    yield 190
    report.zoom.click()
    yield 260
    assert report.plot.near and report.scrub.value() == report.selected.step
    report.scrub.setValue(report.scrub.value() - 1)
    yield 190
    assert report.selected.step == result.closest()["step"] - 1
    shot(report, "joint-near")
    report.zoom.click()
    now = cmds.currentTime(q=True)
    report.plot.choose(report.plot.chart.left() + report.plot.chart.width() * 79 / 216)
    yield 300
    assert report.selected.step == 79 and cmds.currentTime(q=True) == now
    assert "前一整帧" in report.notice.text()
    shot(report, "joint-step")
    report.place.click()
    yield 350
    assert abs(cmds.currentTime(q=True) - 79/6.) < 1.e-5, report.notice.text()
    assert len(cmds.ls(sl=True, flatten=True)) == 2, (cmds.ls(sl=True), report.notice.text())
    report.low.click()
    report.place.click()
    yield 260
    assert abs(cmds.currentTime(q=True) - result.closest()["frame"]) < 1.e-5
    assert {int(s.split("[")[-1][:-1]) for s in cmds.ls(sl=True, flatten=True)} == set(report.selected.faces)
    report.close()
    yield 180
    trace = group / "substeps.csv"
    data = trace.read_bytes()
    try:
        trace.write_bytes(data[:-5])
        panel.metrics.click()
        yield 490
        assert not panel.report.place.isEnabled() and "无法复核" in panel.report.notice.text()
        shot(panel.report, "joint-damaged")
        assert all(cmds.getAttr(g["cache"]+".outStatus") == "cache" for g in parts)
        panel.report.close()
    finally:
        trace.write_bytes(data)
    yield 300
    panel.detach.click()
    yield 420
    assert all(not any(values) for values in snapshot(parts))
    cmds.undo()
    yield 490
    assert snapshot(parts) == installed
    cmds.currentTime(22)
    cmds.select("inner")
    yield 370
    scene_id = "Panels_" + uuid4().hex[:12]
    folder = project / "scenes" / scene_id
    folder.mkdir()
    path = folder / "Contact.mb"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True, type="mayaBinary")
    receipt = dict(scene=path.relative_to(project).as_posix(), group=group.name,
                   hash=sha256(path.read_bytes()).hexdigest(), closest=result.closest(),
                   complete=sha256((group/"complete.json").read_bytes()).hexdigest())
    with (root / "joint.json").open("x") as stream:
        json.dump(receipt, stream, indent=2)
    cmds.file(new=True, force=True)
    cmds.file(path.as_posix(), open=True, force=True)
    cmds.select("inner")
    view.refresh(force=True)
    yield 640
    verify(parts, group)
    assert panel.current == parts[0]["path"] and panel.detach.isVisible()
    panel.check.click()
    yield from wait_for(task, "checked", log)
    assert "两件已核对" in label(), label()
    assert snapshot(parts) == installed
    log("Reopened " + receipt["scene"])
    # Create a fresh tracking failure after saving, without changing the saved example.
    import failure_ui
    cmds.setAttr(cmds.ls(type="pyrCollider")[0] + ".driveStrength", .1)
    cmds.setKeyframe("support.translateY", time=4 + 1/6., value=-4)
    scene.choose(a)
    view.refresh(force=True)
    task.start_layers(a, b)
    yield from wait_for(task, "failed", log)
    assert task.issue and task.issue.frame and view.inspect_issue.isVisible(), task.message
    assert snapshot(parts) == installed and cmds.currentTime(q=True) == 22
    shot(view, "joint-issue")
    view.inspect_issue.click()
    failure_dialog = panel.failure_dialog
    yield from failure_ui.wait(failure_dialog)
    assert failure_dialog.report and failure_dialog.report["reason"] == "tracking", failure_dialog.note.text()
    assert failure_dialog.entry().job == task.directory.name and failure_dialog.evidence["layers"]
    assert failure_dialog.inspect.isEnabled() and not failure_dialog.check_gap.isEnabled()
    assert snapshot(parts) == installed and cmds.currentTime(q=True) == 22
    shot(failure_dialog, "joint-tracking")
    failure_dialog.close()
    log("Reviewed a live failed pair without replacing the last good attachment")
    assert "UI error" not in (root / "steps.log").read_text(encoding="utf-8")
    manager.close()
    yield 330
