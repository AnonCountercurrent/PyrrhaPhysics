"""Exercise the saved production path in an isolated Maya test process."""
import json
import time

from maya import cmds

from layer_failure_ui import mounted
from layer_ui import wait_for
from pressure_solve import stamp
from tunic_solve import verify_mesh


def verify_both(project, data, take, frame):
    from pyrrha_physics import scene
    values = {}
    for garment, job in zip(data["members"], take["jobs"]):
        folder = project/"cache"/"pyrrha"/job
        cloth = garment["cloth"]
        cache = scene.cache_for(cloth)
        assert cmds.getAttr(cache+".manifestPath") == "cache/pyrrha/{}/result.json".format(job)
        assert cmds.getAttr(cache+".layerGroup") == take["job"]
        doc = scene.result_summary(folder/"result.json", garment["clothId"])
        values[cloth] = verify_mesh(doc, garment, cache, folder)
    cmds.currentTime(frame)
    return values


def check_old(before, frame, task, phase):
    assert task.phase == phase
    assert mounted() == before and cmds.currentTime(query=True) == frame
    assert not (task.directory/"complete.json").exists()
    for job in task.layers.jobs:
        assert not (task.directory.parent/job/"result.json").exists()
    return dict(phase=phase, group=task.directory.name, jobs=task.layers.jobs, message=task.message)


def checks(root, log, shot, data, take, panel):
    from pyrrha_physics import tasks, scene
    from failure_ui import wait
    project = root.parents[1]
    task = tasks.instance()
    for _ in range(120):
        if task.probe.device:
            break
        yield 100
    assert task.probe.device, task.probe.issue
    file = project/"scenes"/data["id"]/take["scene"]
    assert stamp(file) == take["sceneSha256"]
    frame = cmds.currentTime(query=True)
    original = mounted()
    assert len(original) == 2 and all(row[-1] == "cache" for row in original.values())
    names = [m["cloth"] for m in data["members"]]
    scene.choose(names[0])
    panel.mode.setCurrentIndex(1)
    panel.refresh(force=True)
    record = dict(shot=data["id"], scene=take["scene"], frame=frame, mounted=original)
    record["before"] = verify_both(project, data, take, frame)
    log("All published world positions verified " + str(record["before"]))
    task.start_layers(*names, compare=True)
    yield from wait_for(task, "checked", log)
    for garment, proof in zip(data["members"], take["verification"]):
        assert task.layers.fingerprints[garment["clothId"]] == proof["inputHash"]
    assert mounted() == original and cmds.currentTime(query=True) == frame
    for phase in ("capture", "processing"):
        task.start_layers(*names)
        deadline = time.monotonic()+120
        while task.active and time.monotonic() < deadline:
            if task.phase == phase and task.completed > 0:
                break
            yield 35
        assert task.active and task.phase == phase and task.completed > 0, (task.phase, task.message)
        log("Cancelling {} after {}/{}".format(task.phase, task.completed, task.total))
        assert panel.cancel.isEnabled()
        panel.cancel.click()
        yield from wait_for(task, "cancelled", log)
        record[phase] = check_old(original, frame, task, "cancelled")
    log("Two cancellations retained both mounted versions")
    # Weaken the active forearm in memory to trigger a tracking failure.
    arm, = [uid for uid, label in data["colliders"].items() if label == "Forearm"]
    node, = cmds.ls(arm, type="pyrCollider", long=True)
    plug = node + ".driveStrength"
    saved = cmds.getAttr(plug)
    try:
        cmds.setAttr(plug, .1)
        task.start_layers(*names)
        yield from wait_for(task, "failed", log, timeout=150)
        record["failure"] = check_old(original, frame, task, "failed")
        assert task.issue and task.issue.frame and panel.inspect_issue.isVisible(), task.message
        panel.inspect_issue.click()
        window = panel.versions.failure_dialog
        yield from wait(window)
        assert window.report and window.report["reason"] == "tracking", window.note.text()
        assert window.entry().job == task.directory.name and window.evidence["layers"]
        assert mounted() == original
        shot(window, "failed-on-mounted")
        window.close()
    finally:
        cmds.setAttr(plug, saved)
    record["after"] = verify_both(project, data, take, frame)
    assert record["after"] == record["before"] and mounted() == original
    assert stamp(file) == take["sceneSha256"]
    log("Verified both members again after a live failure. No partial publication.")
    with (root/"stage.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
