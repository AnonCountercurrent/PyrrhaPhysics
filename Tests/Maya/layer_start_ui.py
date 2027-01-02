"""Re-open a rejected and two valid production-sized sample inputs without solving."""
import json
import os
import time

from maya import cmds

from layer_failure_ui import mounted
from layer_task import selected_start
from pressure_solve import stamp
from section_ui import state


def checks(root, log, shot):
    from pyrrha_physics import layer_capture, manager, scene, tasks
    project = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    receipt = project / "data" / name / "shot.json"
    assert stamp(receipt) == os.environ["PYRRHA_GUI_RECEIPT"]
    data = json.loads(receipt.read_bytes())
    active = len(data["colliders"]) == 3
    drape = data["versions"][0]
    clear = drape["phase"] == "complete"
    item = next(v for v in data["versions"] if v.get("scene") == "Free03.mb") if active else drape["source"]
    path = project / "scenes" / name / item["scene"]
    assert path.parent == project / "scenes" / name and stamp(path) == item["sceneSha256"]
    # Finish Maya's deferred tool and HumanIK startup callbacks before
    # opening the sample. Keep the entire undo/modified baseline intact.
    yield 4000
    assert cmds.undoInfo(q=True, state=True)
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(path.as_posix(), open=True, force=True)
    assert cmds.currentTime(q=True) != 0
    yield 300
    view = manager.show()
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.mode.setCurrentIndex(1)
    task = tasks.instance()
    for _ in range(160):
        if task.probe.device:
            break
        yield 80
    assert task.probe.device, task.probe.issue
    a, b = [m["cloth"] for m in data["members"]]
    scene.choose(a)
    view.refresh(force=True)
    yield 400
    mounted_before = mounted()
    if active:
        assert len(mounted_before) == 2 and all(v[0] == item["job"] and v[-1] == "cache"
                                                for v in mounted_before.values())
    view.joint.click()
    yield 190
    dialog = view.layer_dialog
    assert dialog.names() == (a, b)
    before = state()
    assert not before[-1], before
    start = time.monotonic()
    dialog.check.click()
    elapsed = time.monotonic() - start
    assert state() == before, (before, state())
    yield 340
    report = dialog.report
    assert report and dialog.start.isEnabled() == report["clear"] == clear, dialog.status.text()
    assert report["layersClear"] and abs(data["preflight"]["gapMm"] - report["gapMm"]) < .00001
    assert {r["colliderId"] for r in report["contacts"]} == set(data["colliders"])
    assert dialog.contacts.topLevelItemCount() == len(data["colliders"])*2 + 1
    assert dialog.contacts.horizontalScrollBar().maximum() == 0
    assert dialog.contacts.verticalScrollBar().maximum() == 0
    assert all(label.height() >= label.heightForWidth(label.width())
               for label in (dialog.info, dialog.detail, dialog.status))
    assert state() == before and mounted() == mounted_before and not task.active, (before, state())
    rows = report["contacts"]
    body, = [v for v in rows if v["member"] == 1 and data["colliders"][v["colliderId"]] == "Body"]
    if clear:
        assert abs(body["gapMm"]-5.313) < .001
    else:
        assert body == dialog.chosen() and abs(body["gapMm"]-.318) < .001
        status = project / "cache/pyrrha" / drape["job"] / "status.json"
        assert stamp(status) == drape["evidence"]["status.json"]
        old = json.loads(status.read_bytes())
        assert "cloth face {}, collider face {}".format(body["clothFace"], body["colliderFace"]) in old["message"]
        assert body["colliderId"] in old["message"] and "step 0 " in old["message"]
        assert sum(not r["clear"] for r in rows) == 1
    shot(dialog, "initial")
    # A readable local cross section must not grant submission permission.
    assert dialog.order_button.isVisible()
    dialog.order_button.click()
    yield 200
    local = dialog.order_dialog
    assert local and local.isVisible(), dialog.status.text()
    local.inner.setCurrentIndex(2)
    for edit, value in zip(local.center, (17., 1010., 138.)):
        edit.setValue(value)
    local.length.setValue(160.)
    local.offset.setValue(6.)
    for expected in ("ordered", "reversed"):
        local.run.click()
        for _ in range(100):
            if local.source.token is None:
                break
            yield 40
        yield 150
        assert local.report, local.notice.toolTip()
        log("Local order {}. {}".format(expected, local.overview.text()))
        assert local.report["state"] == expected and local.report["valid"] == 5
        assert dialog.report is report and dialog.start.isEnabled() == clear
        assert state() == before and mounted() == mounted_before
        shot(local, "local-"+expected)
        local.locate.click()
        assert len(cmds.ls(sl=True, long=True)) == 2
        local.reverse.click()
        assert not local.report and state() == before
    local.close()
    yield 150
    assert dialog.report is report and dialog.start.isEnabled() == clear and state() == before
    reverse = layer_capture.inspect(b, a)
    assert state() == before, (before, state())
    yield 340
    assert reverse["clear"] == clear and abs(reverse["gapMm"]-report["gapMm"]) < .000001
    for i, row in enumerate(rows):
        assert dict(row, member=1-row["member"]) == reverse["contacts"][i^1]
        log("Member {} / {}: {:.9f} mm, faces {} and {}".format(
            row["member"], data["colliders"][row["colliderId"]],
            row["gapMm"], row["clothFace"], row["colliderFace"]))
    assert before == state() and mounted_before == mounted(), (before, state(), mounted_before, mounted())
    dialog.contacts.setCurrentItem(dialog.contacts.topLevelItem(dialog.rows.index(body)))
    assert dialog.chosen() == body and dialog.select.isEnabled()
    dialog.select.click()
    yield 410
    selected_start(report, body)
    assert mounted_before == mounted() and not task.active
    shot(dialog, "initial-locate")
    with (root / "initial.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(source=name, scene=item["scene"], seconds=elapsed, report=report),
                  stream, allow_nan=False, indent=2)
    log("Start pose checked in {:.2f} ms, locate kept both attachments".format(elapsed*1000))
    dialog.close()
    # Exercise a non-empty undo queue and an already modified scene.
    radius = body["collider"] + ".radiusMm"
    value = cmds.getAttr(radius)
    cmds.undoInfo(openChunk=True, chunkName="Edit collider radius")
    try:
        cmds.setAttr(radius, value + .125)
    finally:
        cmds.undoInfo(closeChunk=True)
    yield 280
    changed = state()
    log("Edited scene {}".format(changed))
    assert changed[-1] and changed[1] == "Edit collider radius", changed
    edited = layer_capture.inspect(a, b)
    assert any(r["collider"] == body["collider"] and r["radiusMm"] == value + .125
               for r in edited["contacts"])
    assert state() == changed and mounted() == mounted_before
    cmds.undo()
    assert cmds.getAttr(radius) == value
    manager.close()
    yield 270
