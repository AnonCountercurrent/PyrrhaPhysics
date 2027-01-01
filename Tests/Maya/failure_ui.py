"""Review captured pressure failures and a live tracking failure without mounting either."""
from hashlib import sha256
import json
import os

from maya import cmds
from pyrrha_physics._qt import QtCore

from fixture import only
from contact import make_tray
from physical import prepare


def scene_state():
    cache = only("pyrCache")
    return (cmds.getAttr(cache + ".manifestPath"), cmds.getAttr(cache + ".enabled"),
            cmds.currentTime(query=True), cmds.ls(selection=True, long=True),
            cmds.file(query=True, modified=True))


def wait(window):
    from pyrrha_physics import failure
    while window.job or failure.Review.live:
        yield 40
    yield 130


def checks(root, log):
    from pyrrha_physics import failure, manager, section, tasks
    import section_ui
    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    info = json.loads((project / "data" / demo / "pressure.json").read_text(encoding="utf-8"))
    assert info["id"] == demo
    good = next(r for r in info["versions"] if r["phase"] == "complete")
    rejected = [r for r in info["versions"] if r["phase"] == "failed"]
    assert rejected
    records = {r["job"]: r["evidence"][failure.RECORD] for r in rejected}
    scene = project / "scenes" / demo / good["scene"]
    assert sha256(scene.read_bytes()).hexdigest() == good["sceneSha256"]
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(scene.as_posix(), open=True, force=True)
    yield 360
    view = manager.show()
    view.setFixedWidth(315)
    view.setFixedHeight(800)
    view.tabs.setCurrentIndex(view.CACHE)
    panel = view.versions
    yield 420
    assert panel.history.isVisible() and panel.history.isEnabled()
    assert set(e.job for e in panel.failures) == set(records)
    before = scene_state()
    assert good["job"] in before[0] and before[1]
    assert view.grab().save(str(root / "failure-history.png"))
    panel.history.click()
    window = panel.failure_dialog
    assert window.isVisible() and window.job
    window.stop.click()
    yield from wait(window)
    assert "取消" in window.note.text() and not window.report and not window.pick.isEnabled()
    assert scene_state() == before
    log("Cancelled without changing scene or mounted cache")
    window.retry.click()
    old = window.job
    for r in reversed(rejected):
        window.choose.setCurrentIndex(window.choose.findData(r["job"]))
    yield from wait(window)
    assert old not in failure.Review.live
    assert window.report, (window.note.text(), window.raw.toPlainText())
    assert window.report["jobId"] == rejected[0]["job"]
    assert window.table.topLevelItemCount() == 2 and window.report["reason"] == "clearance"
    first = window.report["failedIndex"]
    group = window.table.topLevelItem(first)
    assert window.selected() == window.report["colliders"][first]
    assert "首错" in group.text(0)
    assert "不足" in group.child(0).text(0)
    assert int(group.child(0).text(3)) == window.selected()["target"]["clothFace"]
    assert int(group.child(1).text(3)) == window.selected()["proxy"]["clothFace"]
    assert window.table.horizontalScrollBar().maximum() == 0
    assert window.choose.fontMetrics().horizontalAdvance(window.choose.currentText()) + 28 < window.choose.width()
    assert window.pick.isEnabled() and window.jump.isEnabled()
    assert scene_state() == before
    assert window.grab().save(str(root / "failure-report.png"))
    yield from section_ui.exercise(root, log, window, group)
    assert scene_state() == before
    log("Verified first error {} at frame {}".format(window.report["jobId"], window.report["frame"]))
    window.table.setCurrentItem(window.table.topLevelItem(1-first).child(1))
    assert window.selected() == window.report["colliders"][1-first]
    window.raw_toggle.click()
    assert window.raw.isVisible() and window.selected()["id"] != window.report["colliders"][first]["id"]
    assert window.report["message"] in window.raw.toPlainText()
    window.raw_toggle.click()
    window.table.setCurrentItem(group.child(0))
    window.pick.click()
    assert cmds.ls(selection=True)
    window.jump.click()
    yield 270
    assert abs(cmds.currentTime(query=True) - window.report["frame"]) < .001
    assert scene_state()[:2] == before[:2]
    window.retry.click()
    cmds.file(scene.as_posix(), open=True, force=True)
    yield 700
    assert window.stale and not window.report and not window.jump.isEnabled()
    assert not failure.Review.live
    window.close()
    manager.close()
    yield 450
    log("Reopening the exact file invalidated the previous live review")
    for job, digest in records.items():
        folder = project / "cache" / "pyrrha" / job
        assert sha256((folder / failure.RECORD).read_bytes()).hexdigest() == digest
        assert not (folder / "result.json").exists() and not (folder / "cancel.request").exists()
    assert sha256(scene.read_bytes()).hexdigest() == good["sceneSha256"]

    cmds.workspace((root / "GUI Test").as_posix(), openWorkspace=True)
    prepare(end=17)
    make_tray()
    collider = cmds.pyrCreateCollider()
    cmds.setAttr(collider + ".driveStrength", 1.0)
    view = manager.show()
    view.setFixedWidth(295)
    view.setFixedHeight(820)
    view.tabs.setCurrentIndex(view.SIMULATION)
    ctl = tasks.instance()
    view.mode.setCurrentIndex(1)
    ctl.start(physics=True)
    while ctl.active:
        yield 50
    yield 450
    assert ctl.phase == "failed" and view.inspect_issue.isVisible(), (ctl.phase, ctl.message)
    assert view.grab().save(str(root / "failure-current.png"))
    view.inspect_issue.click()
    window = view.versions.failure_dialog
    yield from wait(window)
    assert window.report and window.report["reason"] == "tracking", window.note.text()
    assert not window.check_gap.isEnabled()
    assert window.report["jobId"] == ctl.directory.name
    assert window.grab().save(str(root / "failure-tracking.png"))
    assert not scene_state()[0]
    yield from section_ui.tracking(root, window)
    window.close()
    yield 120
    from uuid import uuid4
    from pyrrha_physics import scene as current_scene
    import shutil
    copy = ctl.directory.parent / uuid4().hex
    copy.mkdir()
    doc = current_scene.read_json(ctl.directory / "job.json")
    doc["jobId"] = copy.name
    (copy / "job.json").write_text(json.dumps(doc), encoding="utf-8")
    shutil.copyfile(str(ctl.directory / "status.json"), str(copy / "status.json"))
    view.versions.inspect_failures(copy.name)
    window = view.versions.failure_dialog
    assert not window.report and not window.job and window.note.text() == failure.MISSING
    assert not window.jump.isEnabled() and not window.retry.isEnabled()
    (copy / failure.RECORD).write_bytes(b"bad")
    view.versions.inspect_failures(copy.name)
    window = view.versions.failure_dialog
    yield from wait(window)
    assert not window.report and not window.job and window.note.text() == failure.INVALID
    assert not window.jump.isEnabled() and window.retry.isEnabled()
    log("Missing samples and unreadable jobs could not enable actions")
    window.choose.setCurrentIndex(window.choose.findData(ctl.directory.name))
    assert window.job
    manager.close()
    yield 650
    assert not failure.Review.live and not section.Review.live
    log("Opened a live tracking failure and closed the manager during recheck")
