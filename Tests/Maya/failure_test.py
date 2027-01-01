"""Extra negative tests against disposable jobs made by maya.contact."""
from copy import deepcopy
import json
import shutil
from uuid import uuid4

from maya import cmds

from fixture import only


def refused(check):
    try:
        check()
    except (ValueError, RuntimeError):
        return
    raise AssertionError("Invalid failure report accepted")


def review(source, cancel=False):
    from pyrrha_physics.failure import Review
    return run_review(Review(source), cancel)


def run_review(task, cancel=False):
    from pyrrha_physics._qt import QtCore
    loop = QtCore.QEventLoop()
    results = []

    def finish(*args):
        results.append(args)
        loop.quit()

    task.finished.connect(finish)
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(15000)
    task.start()
    if cancel:
        task.cancel()
    if not results:
        loop.exec_()
    timer.stop()
    assert len(results) == 1 and not task.active and task not in task.live
    assert not task.marker.parent.exists()
    return results[0]


def geometry(source, event):
    from pyrrha_physics import section

    for mode in section.MODES:
        request = section.options(event, 0, mode, 37, 4.)
        message, result = run_review(section.Review(source, event, request))
        assert not message and result["section"]["options"] == request
        data = result["section"]
        for key, value in (("centerM", [1,1,1]), ("vertical", [0,0,0]),
                           ("horizontal", [1,2,3]), ("radiusMm", float("nan")),
                           ("options", {}), ("distanceMm", 3.), ("surfaces", [])):
            invalid = deepcopy(result)
            invalid["section"][key] = value
            refused(lambda: section.validate(invalid, event, request))
        other = deepcopy(result)
        other["failure"]["jobId"] = "foreign"
        refused(lambda: section.validate(other, event, request))
        for index in range(len(data["surfaces"])):
            surface = data["surfaces"][index]
            if not surface["lines"]:
                continue
            for i, v in ((0, -1), (1, "invented"), (2, float("inf")), (3, data["radiusMm"]+1)):
                bad = deepcopy(result)
                bad["section"]["surfaces"][index]["lines"][0][i] = v
                refused(lambda: section.validate(bad, event, request))
        if mode != "tracking":
            bad = deepcopy(result)
            bad["section"]["surfaces"][0]["lines"] = []
            refused(lambda: section.validate(bad, event, request))
    message, result = run_review(section.Review(source, event, request), True)
    assert result is None and "取消" in message
    for args in ((0,"tracking",180,2), (True,"proxy",0,2), (0,"other",0,2), (0,"proxy",1,0)):
        refused(lambda: section.options(event, *args))


def inspect(jobs, event):
    from pyrrha_physics import failure, scene
    cloth = scene.current()
    uid = cmds.ls(cloth, uuid=True)[0]

    def state():
        cache = only("pyrCache")
        return (cmds.currentTime(q=True), cmds.ls(sl=True), cmds.getAttr(cache + ".enabled"),
                cmds.getAttr(cache + ".manifestPath"))

    before = state()
    entries = []
    for folder in jobs:
        doc = scene.read_json(folder / "job.json")
        assert failure.discover(folder, doc, "other") is None
        entry = failure.discover(folder, doc, uid)
        if entry:
            entries.append(entry)
    assert len(entries) == 3 and sum(e.recorded for e in entries) == 1
    history = failure.History(entries)
    entry = next(e for e in entries if e.recorded)
    for old in entries:
        if not old.recorded:
            refused(lambda: failure.Source(history, old))
    source = failure.Source(history, entry)
    message, result = review(source)
    assert not message and result == event, (message, result)
    geometry(source, event)
    message, result = review(source, True)
    assert result is None and "取消" in message
    assert not (source.directory / "cancel.request").exists()
    for key, bad in (("jobId", "x"), ("inputHash", "0" * 64), ("step", True),
                     ("failedIndex", -1), ("frame", float("inf")), ("substeps", 0),
                     ("reason", "clearance"), ("message", "new"), ("colliders", [])):
        copy = deepcopy(event)
        copy["failure"][key] = bad
        refused(lambda: failure.verify_report(source, copy))
    for key, bad in (("id", "old"), ("trackingVertex", -1), ("trackingMm", float("nan")),
                     ("failed", False), ("target", {}), ("requiredMm", 3)):
        copy = deepcopy(event)
        copy["failure"]["colliders"][0][key] = bad
        refused(lambda: failure.verify_report(source, copy))
    for which in ("target", "proxy"):
        for key, value in (("clothFace", -1), ("colliderFace", True), ("distanceMm", -1.),
                           ("marginMm", float("inf"))):
            copy = deepcopy(event)
            copy["failure"]["colliders"][0][which][key] = value
            refused(lambda: failure.verify_report(source, copy))
    copy = deepcopy(event)
    copy["recordSha256"] = "f" * 64
    refused(lambda: failure.verify_report(source, copy))

    # The copied files are private to this test. Do not edit the original job.
    clone = source.directory.parent / uuid4().hex
    shutil.copytree(str(source.directory), str(clone))
    path = clone / "job.json"
    doc = scene.read_json(path)
    assert failure.discover(clone, doc, uid) is None
    doc["jobId"] = clone.name
    path.write_text(json.dumps(doc), encoding="utf-8")
    duplicate = failure.discover(clone, doc, uid)
    current = failure.Source(failure.History([duplicate]), duplicate)
    text, result = review(current)
    assert result is None and failure.INVALID in text
    data = clone / failure.RECORD
    data.write_bytes(data.read_bytes()[:-1])
    refused(current.verify)
    text, result = review(failure.Source(failure.History([duplicate]), duplicate))
    assert result is None and failure.INVALID in text
    (clone / "result.json").write_bytes(b"{}")
    assert failure.discover(clone, doc, uid) is None
    refused(lambda: failure.Source(failure.History([duplicate]), duplicate))
    source.verify()
    assert state() == before
