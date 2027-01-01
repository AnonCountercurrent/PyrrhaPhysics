"""Drive the live cache page on a saved pressure take. Cross-check the full curve."""
import json
import math
import os
import struct

from maya import cmds
from maya.api import OpenMaya as om
from pyrrha_physics._qt import QtCore

from layer_failure_ui import mounted
from pressure_solve import stamp
from section_ui import state, stroke


def wait(dialog):
    from pyrrha_physics.compare_run import Review
    while Review.live or dialog.job:
        yield 40
    yield 100


def verify(job, cache):
    files = [cache/d["jobId"]/"output"/"positions.bin" for d in (job.source.a, job.source.b)]
    count = job.source.mounted.count
    positions = struct.Struct("<{}f".format(count*3))
    with files[0].open("rb") as left, files[1].open("rb") as right:
        for n, peak in enumerate(job.peak):
            differences = [a-b for a, b in zip(*(positions.unpack(f.read(positions.size))
                                                for f in (left, right)))]
            distances = [1000*math.sqrt(sum(v*v for v in differences[i:i+3]))
                         for i in range(0, len(differences), 3)]
            ordered = sorted(distances)
            index, remainder = divmod((count-1)*95, 100)
            p95 = (ordered[index]*(100-remainder) + ordered[index+1]*remainder) / 100.
            rms = math.sqrt(sum(v*v for v in distances)/count)
            assert distances.index(max(distances)) == job.vertex[n]
            assert sum(v > 1 for v in distances) == job.over[n]
            assert all(math.isclose(v, w, abs_tol=1.e-10) for v, w in
                       [(peak, ordered[-1]), (job.rms[n], rms), (job.p95[n], p95)])
        assert not left.read(1) and not right.read(1)


def rejects_bad_data(job):
    import copy
    from pyrrha_physics.compare_run import Review

    def reject(action, data):
        try:
            action(data)
        except ValueError:
            return
        raise AssertionError(data)

    for field, value in (("sameSolveInput", False), ("firstOver", None), ("framesOver", True),
                         ("thresholdMm", True), ("endFrame", job.source.end+1)):
        reject(job.validate, dict(job.final, **{field: value}))
    tampered = copy.deepcopy(job.final)
    tampered["b"]["outputHash"] = "0"*64
    reject(job.validate, tampered)
    trial = Review(job.source, 1.)
    reject(trial.describe, {"phase": "verifying", "index": 1})
    for i in (0, 1):
        trial.describe({"phase": "verifying", "index": i})
    reject(trial.validate, job.final)
    reject(trial.describe, dict(phase="comparing", last=job.source.start+1, rows=[[0, 0, 0, 0, 0]]))
    for bad in ([0, 0, 0, 0, 1], [1, -1, 0, 0, 0], [2, 0, 1, float("nan"), 2], [0, 0, 1, 0, 0]):
        reject(trial.describe, dict(phase="comparing", last=job.source.start, rows=[bad]))


def mixed(root, log, shot, data):
    from pyrrha_physics import manager, scene
    project = root.parents[1]
    pair = next(v for v in data["versions"] if v["name"] == "Lift")
    solo = pair["independent"]
    signature = None
    for current, compare in ((pair, solo), (solo, pair)):
        path = project/"scenes"/data["id"]/current["scene"]
        assert stamp(path) == current["sceneSha256"]
        cmds.workspace(project.as_posix(), openWorkspace=True)
        cmds.file(path.as_posix(), open=True, force=True)
        yield 260
        scene.choose(data["members"][0]["cloth"])
        panel = manager.show()
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.CACHE)
        yield 200
        other = compare["jobs"][0]
        before, caches = state(), mounted()
        view = panel.versions.inspect_differences(other)
        assert view, panel.versions.info.text()
        view.run.click()
        yield from wait(view)
        job = view.report
        assert job and job.source.a["jobId"] == current["jobs"][0], view.note.text()
        assert job.final["sameMemberInput"] and not job.final["sameSolveInput"]
        verify(job, project/"cache"/"pyrrha")
        assert before == state() and mounted() == caches
        result = job.worst, job.first, job.frames_over
        if signature:
            assert signature == result
        signature = result
        log("Single / paired " + str(signature))
        shot(view, "mixed-"+path.stem)
        view.close()
        assert stamp(path) == current["sceneSha256"]


def checks(root, log, shot):
    from pyrrha_physics import manager, scene
    from pyrrha_physics.compare_run import Review
    project = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    receipt = project/"data"/name/"shot.json"
    assert stamp(receipt) == os.environ["PYRRHA_GUI_RECEIPT"]
    data = json.loads(receipt.read_bytes())
    if name.startswith("Tunic_"):
        yield from mixed(root, log, shot, data)
        return
    stage = os.environ["PYRRHA_GUI_SUITE"] == "StageCheck"
    gap = 12 if stage else 13.5
    good = next(v for v in data["versions"] if v["grab"] and v["gapMm"] == gap and v["phase"] == "complete")
    cache = project/"cache"/"pyrrha"
    mapping = cache/os.environ["PYRRHA_GUI_SNAPSHOT"]/"mapping.json"
    refs = json.loads(mapping.read_bytes())["members"]
    file = project/"scenes"/name/good["scene"]
    assert stamp(file) == good["sceneSha256"]
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(file.as_posix(), open=True, force=True)
    yield 250
    panel = manager.show()
    panel.tabs.setCurrentIndex(panel.CACHE)
    versions = panel.versions
    garments = [m["cloth"] for m in data["members"]]
    original = mounted()
    assert len(original) == 2 and all(v[0] == good["job"] and v[-1] == "cache" for v in original.values())
    if stage:
        from stage_ui import checks as check_stage
        yield from check_stage(root, log, shot, data, good, panel)
    for index, cloth in enumerate(garments):
        scene.choose(cloth)
        panel.refresh(force=True)
        yield 250
        ref, = [d for d in refs if d["clothId"] == scene.validate()["clothId"]]
        job = ref["jobId"]
        path = "cache/pyrrha/{}/result.json".format(job)
        options = versions.items
        row, = [i for i in range(options.count()) if options.item(i).data(QtCore.Qt.UserRole) == path]
        options.setCurrentRow(row)
        assert versions.differences.isEnabled()
        before = state()
        versions.differences.click()
        view = versions.difference_dialog
        assert view and view.choose.currentData() == job, versions.info.text()
        assert view.run.isEnabled() and not view.pick.isEnabled() and not view.jump.isEnabled()
        view.run.click()
        assert view.job and not view.choose.isEnabled()
        view.stop.click()
        yield from wait(view)
        assert "取消" in view.note.text() and not view.report and not view.pick.isEnabled(), view.note.text()
        view.run.click()
        yield from wait(view)
        report = view.report
        assert report and len(report.peak) == 121 and report.final["sameSolveInput"], view.note.text()
        verify(report, cache)
        rejects_bad_data(report)
        assert report.source.a["jobId"] == good["jobs"][index] and report.source.b["jobId"] == job
        maximum = report.worst
        log("{} vs {} first={} worst={} framesOver={}".format(
            report.source.a["jobId"], job, report.first, maximum, report.frames_over))
        shot(view, "compare-"+str(index))
        assert report.first is not None and view.first.isEnabled()
        view.first.click()
        assert view.frame.value() == report.first and view.plot.frame == report.first
        area = view.plot.area()
        for p, frame in ((area.topLeft(), report.source.start), (area.bottomRight(), report.source.end)):
            stroke(view.plot, QtCore.QEvent.MouseButtonPress, p.toPoint(), QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
            assert view.frame.value() == frame, view.frame.value()
        view.worst.click()
        assert view.frame.value() == maximum["frame"]
        assert before == state() and original == mounted(), (before, state())
        previous = cmds.ls(selection=True)
        view.jump.click()
        assert cmds.currentTime(query=True) == maximum["frame"] and cmds.ls(selection=True) == previous
        view.first.click()
        view.jump.click()
        assert cmds.currentTime(query=True) == report.first
        view.worst.click()
        view.pick.click()
        assert cmds.currentTime(query=True) == maximum["frame"], view.info.text()
        active = om.MGlobal.getActiveSelectionList()
        assert active.length() == 1, view.info.text()
        dag, vertices = active.getComponent(0)
        assert dag.fullPathName() == scene.validate()["result"] and vertices.hasFn(om.MFn.kMeshVertComponent)
        assert list(om.MFnSingleIndexedComponent(vertices).getElements()) == [maximum["vertex"]]
        assert original == mounted()
        yield 150
        shot(view, "located-"+str(index))
        view.threshold.setValue(maximum["mm"]+5)
        assert not view.report and not view.pick.isEnabled()
        view.run.click()
        yield from wait(view)
        assert view.report and view.report.first is None and not view.first.isEnabled(), view.note.text()
        view.choose.setCurrentIndex((view.choose.currentIndex()+1) % view.choose.count())
        assert not view.report and not view.jump.isEnabled()
        view.choose.setCurrentIndex(view.choose.findData(job))
        view.run.click()
        view.close()
        while Review.live:
            yield 40
        assert mounted() == original
        other = versions.inspect_differences(job)
        assert other, versions.info.text()
        other.run.click()
        if index == 0:
            yield from wait(other)
            assert other.report
            scene.choose(garments[1])
        else:
            # Change the visible result before the asynchronous reply is accepted.
            cache_node = scene.cache_for(scene.current())
            cmds.setAttr(cache_node+".enabled", False)
        other.guard()
        yield from wait(other)
        assert other.stale and not other.run.isEnabled() and not other.pick.isEnabled() and not other.report
        other.close()
        if index:
            cmds.setAttr(cache_node+".enabled", True)
        assert mounted() == original
    view = versions.inspect_differences(job)
    view.run.click()
    cmds.file(new=True, force=True)
    while Review.live:
        yield 40
    assert not cmds.ls(type="pyrCache")
    log("Both members verified. Cancellation, stale results, viewport selection and scene replacement checked.")
