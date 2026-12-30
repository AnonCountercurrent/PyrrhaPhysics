"""Joint requests stay bound to two scene identities throughout both sample passes."""
from pathlib import Path

from maya import cmds

from fixture import expect_error, maya_directory, only, run
from layer_cache import setup, snapshot, verify
from tasks import wait_for


def state():
    return (cmds.currentTime(q=True), tuple(cmds.ls(sl=True, long=True)))


def rejected(call, message=None):
    try:
        call()
    except (RuntimeError, ValueError, OSError) as err:
        if message:
            assert message in str(err), (message, err)
        return
    raise AssertionError("Expected failure")


def files(project):
    return {(path.relative_to(project), path.stat().st_size, path.stat().st_mtime_ns)
            for path in (project / "cache").rglob("*") if path.is_file()}


def verify_drives(record, other):
    import csv
    from pyrrha_physics import diagnostics

    def read(pair, interval=None):
        data = []
        list(diagnostics.report(pair.path,pair.doc,data,interval,pair))
        return data

    before = state()
    data = read(record)
    assert data and all(v.kind == v.identity == "follow" for v in data)
    assert {v.owner for v in data} == {0,1}
    assert {v._replace(owner=1-v.owner) for v in data} == set(read(other))
    table = record.group/"simulation"/"drives.csv"
    with table.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 432
    for i,doc in enumerate((record.doc, record.peer)):
        index = doc["layers"]["index"]
        candidates = [r for r in rows if r["id"] == "layer{}_000".format(index)]
        peak = max(candidates,key=lambda r:float(r["max_error_m"]))
        values = {v.label:v for v in data if v.owner==i}
        assert values["最大单点偏差"].frame == int(peak["step"])/6
        local = int(peak["vertex"])-record.mapping["members"][index]["vertexBase"]
        assert values["最大单点偏差"].component == "vtx[{}]".format(local)
        assert 0 <= local < doc["vertexCount"]
        assert values["峰值时的通道强度"].value == ("0.65" if i else "0.35")
        assert "满强度单点峰值" not in values
    original = table.read_bytes()
    try:
        row = rows[1]
        assert row["id"] == "layer1_000"
        for key,invalid in (("vertex","0"),("vertex","130"),("kind","follow"),("id","layer0_000")):
            with table.open("w", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(row))
                writer.writeheader()
                writer.writerows([rows[0],dict(row,**{key:invalid})]+rows[2:])
            rejected(lambda:read(record,(18,36)))
    finally:
        table.write_bytes(original)
    assert read(record) == data and before == state()


def verify_trace(record, other):
    from pyrrha_physics.layer_trace import Trace, Series, Point
    a, b = Trace(record), Trace(other)
    list(a.validate())
    list(b.validate())
    assert a.last == 216 and len(a.series.points) == 217 and len(b.frames.series.points) == 37
    for x, y in zip(a.series.points, b.series.points):
        assert x.step == y.step and x.gap == y.gap and x.faces == y.faces[::-1]
    assert a.series.minimum.faces == record.closest()["faces"]
    for name in ("substeps.csv", "layers.csv"):
        path = record.group / name
        data = path.read_bytes()
        try:
            # Valid numbers but a different byte representation.
            changed = data.replace(b"\n0,", b"\n00,", 1)
            assert changed != data
            path.write_bytes(changed)
            rejected(lambda: list(Trace(other).validate()), "摘要")
        finally:
            path.write_bytes(data)
    count = 18009
    series = Series(count)
    for i in range(count):
        series.add(Point(i, 1. if i == 755 else (4. if i == 756 else 2.), (0, 1)), i+1 == count)
    steps = [p.step for p in series.points]
    assert 755 in steps and 756 in steps and steps[0] == 0 and steps[-1] == count-1
    assert series.minimum.step == 755 and steps == sorted(set(steps)) and len(steps) <= 8000


def rejected_group(directory, garments):
    from copy import deepcopy
    from failure_test import geometry, review
    from pyrrha_physics import failure, layer_failure, scene, section
    before = state()
    # The group status may be all that was saved on initialization failure.
    from uuid import uuid4
    import json
    early = directory.parent / uuid4().hex
    early.mkdir()
    metadata = scene.read_json(directory / "pair.json")
    metadata["groupId"] = early.name
    (early / "pair.json").write_text(json.dumps(metadata))
    (early / "status.json").write_text(json.dumps(dict(phase="failed", completed=0, total=37,
                                                        message="initial overlap")))
    scene.choose(garments[0])
    status = layer_failure.discover(early, cmds.ls(garments[0], uuid=True)[0])
    assert status and not status.recorded and status.request_hash
    rejected(lambda: failure.Source(failure.History([status]), status), failure.MISSING)
    entries = []
    verified = None
    assert layer_failure.discover(directory, "foreign") is None
    for garment in garments:
        scene.choose(garment)
        entry = layer_failure.discover(directory, cmds.ls(garment, uuid=True)[0])
        entries.append(entry)
        assert entry.recorded and entry.job == directory.name and entry.request_hash
        source = failure.Source(failure.History([entry]), entry)
        assert source.path == directory / "pair.json"
        message, event = review(source)
        assert not message and event and event["layers"]["groupId"] == entry.job, message
        if verified:
            assert verified == event
            break
        verified = event
        geometry(source, event)
        if metadata["schemaVersion"] == 3:
            assert event["failure"]["schemaVersion"] == event["layers"]["schemaVersion"] == 2
            for name in ("secondThicknessMm", "secondFaceBase"):
                invalid = deepcopy(event)
                invalid["failure"][name] += 1
                rejected(lambda: failure.verify_report(source, invalid))
            invalid = deepcopy(event)
            invalid["failure"]["colliders"][0]["proxyRequiredMm"] += 1
            rejected(lambda: failure.verify_report(source, invalid))
        for field, value in (("groupId", "e"*32), ("requestSha256", "f"*64),
                             ("target", {"member": 3, "face": 1}), ("combinedInputHash", "a"*64),
                             ("gap", {"mm": -1., "firstFace": 0, "secondFace": 0})):
            invalid = deepcopy(event)
            invalid["layers"][field] = value
            rejected(lambda: failure.verify_report(source, invalid))
        for key in ("faceBase", "vertexCount", "channelBase", "jobId", "topologyHash", "clothId"):
            invalid = deepcopy(event)
            invalid["layers"]["members"][1][key] = -1
            rejected(lambda: failure.verify_report(source, invalid))
        bad = deepcopy(event)
        del bad["layers"]
        rejected(lambda: failure.verify_report(source, bad))
        assert section.options(event, 0, "target", 20, 3.)["groupId"] == directory.name
        previous = source
    assert entries[0].request_hash == entries[1].request_hash and entries[0].cloth != entries[1].cloth
    rejected(previous.verify)
    assert state() == before
    # Change a member claim only in this temporary Maya project.
    claim = source.pair.folders[0] / "worker.log"
    claim.write_bytes(claim.read_bytes()+b" ")
    rejected(source.verify)
    message, event = review(failure.Source(failure.History([entry]), entry))
    assert event is None and failure.INVALID in message
    assert not (directory / "complete.json").exists()


def selected_start(report, row):
    from maya.api import OpenMaya as om
    expected = {report["members"][row["member"]]["result"]: [row["clothFace"]],
                row["source"]: [row["colliderFace"]]}
    selection = om.MGlobal.getActiveSelectionList()
    assert selection.length() == 2 and cmds.currentTime(q=True) == report["members"][0]["start"]
    for i in range(2):
        dag, part = selection.getComponent(i)
        assert part.hasFn(om.MFn.kMeshPolygonComponent)
        assert list(om.MFnSingleIndexedComponent(part).getElements()) == expected.pop(dag.fullPathName())
    assert not expected


def check_vertex_keys():
    from constraints import key
    from pyrrha_physics import layer_capture
    for mode in ("off", "parallel"):
        cmds.evaluationManager(mode=mode)
        parts = setup()
        names = [g["cloth"] for g in parts]
        support, = cmds.listRelatives("support", shapes=True)
        for source, delta, index in ((support, 5., 12), (parts[0]["source"], 2.4, 40)):
            address = source + ".pnts[{}].pnty".format(index)
            key(address, [(0, 0), (1, 0), (36, 0)])
            for frame in (22, 1, 0):
                cmds.currentTime(frame)
                for fraction in (0., 1., .7, 1., 0.):
                    cmds.keyframe(address, edit=True, absolute=True, time=(0, 0), valueChange=delta*fraction)
                    before = state()
                    report = layer_capture.inspect(*names)
                    gap = report["contacts"][0]["gapMm"] if source == support else report["gapMm"]
                    assert abs(gap-10*delta*(1.-fraction)) < .0001, (mode, source, frame, fraction, gap)
                    assert report["clear"] == (fraction < 1) and state() == before
    cmds.evaluationManager(mode="off")


def check_bodies(task, project, parts):
    from copy import deepcopy
    from pyrrha_physics import layer_capture, layer_scene, layer_start
    a, b = (g["cloth"] for g in parts)
    inspect = layer_capture.inspect
    original = state(), snapshot(parts), files(project)
    collider = only("pyrCollider")
    radius = cmds.getAttr(collider + ".radiusMm")
    def move(value):
        cmds.keyframe("support.translateY", edit=True, absolute=True, time=(0, 0), valueChange=value)
    for evaluation in ("off", "parallel"):
        cmds.evaluationManager(mode=evaluation)
        for target, height in ((a, 5.), (b, 7.4)):
            move(height)
            for names in ((a, b), (b, a)):
                report = inspect(*names)
                assert report["layersClear"] and not report["clear"] and report["colliders"] == 1
                assert len(report["contacts"]) == 2 and abs(report["gapMm"]-24) < 1.e-4
                hit = layer_start.rows(report)[0]
                assert names[hit["member"]] == target and hit["gapMm"] < 1.e-4
                assert hit["collider"] == collider and hit["source"].startswith("|support|")
                assert not hit["clear"] and abs(hit["marginMm"]+.5+radius) < 1.e-4
                warning = layer_start.warning(report)
                assert target in warning and collider in warning
                rejected(lambda: task.start_layers(*names), warning)
                assert not task.active and (state(), snapshot(parts), files(project)) == original
                layer_scene.select_start(names, report, hit)
                selected_start(report, hit)
                cmds.currentTime(original[0][0])
                cmds.select(list(original[0][1]))
            cmds.setAttr(collider + ".enabled", False)
            skipped = inspect(a, b)
            assert skipped["clear"] and not skipped["contacts"] and skipped["colliders"] == 0
            cmds.setAttr(collider + ".enabled", True)
            assert not inspect(a, b)["clear"]
        # 0.30078125 and 0.298828125 m are exactly representable in the capture.
        cmds.setAttr("inner.translateY", .078125)
        cmds.setAttr(collider + ".radiusMm", 1.453125)
        for delta in (.00001, 0., -.00001):
            move(4.8828125 + delta)
            data = inspect(a, b)
            row = data["contacts"][0]
            assert data["clear"] == row["clear"] == (delta < 0), (evaluation, delta, row)
            assert row["requiredMm"] == 1.953125
            if not delta:
                assert row["marginMm"] == 0, row
        cmds.setAttr("inner.translateY", 0)
        cmds.setAttr(collider + ".radiusMm", radius)
        move(0)
        assert inspect(a, b)["clear"] and (state(), snapshot(parts), files(project)) == original
    incomplete = deepcopy(report)
    del incomplete["contacts"]
    rejected(lambda: layer_start.validate(incomplete), "完整")
    for key, value in (("member", 1), ("source", ""), ("marginMm", float("nan")),
                       ("clear", True), ("colliderCorners", [1, 1, 2])):
        broken = deepcopy(report)
        broken["contacts"][0][key] = value
        rejected(lambda: layer_start.validate(broken), "完整")


def test(project):
    from pyrrha_physics import layer_capture, layer_result, scene, tasks
    task = tasks.instance()
    check_vertex_keys()
    parts = setup()
    a, b = [g["cloth"] for g in parts]
    initial = state()
    directory = files(project)
    inspect = layer_capture.inspect
    result = inspect(a, b)
    assert result["clear"] and abs(result["gapMm"]-24) < 1e-4 and result["requiredMm"] == 1.
    assert [m["vertices"] for m in result["members"]] == [81, 49]
    assert state() == initial and files(project) == directory
    rejected(lambda: task.start_layers(a, a), "两件不同")
    for node, attr, value, field, expected in ((b, "thicknessMm", .6, "thickness", .0006),
                                               (scene.material_for(b), "bending", .00015, "bending", .00015)):
        address = node + "." + attr
        saved = cmds.getAttr(address)
        cmds.setAttr(address, value)
        mixed = inspect(a, b)
        assert mixed["clear"] and abs(mixed["members"][1]["material"][field] - expected) < 1.e-10
        assert abs(mixed["requiredMm"] - (.8 if field == "thickness" else 1.)) < 1.e-10
        assert inspect(b, a)["members"][0]["material"] == mixed["members"][1]["material"]
        cmds.setAttr(address, saved)
    for node, attribute, value, message in ((b, "selfContact", False, "自接触"),
                                            (scene.material_for(b), "bendPlasticity", 2., "弯曲塑性")):
        address = node + "." + attribute
        saved = cmds.getAttr(address)
        cmds.setAttr(address, value)
        rejected(lambda: task.start_layers(a, b), message)
        assert not task.active and files(project) == directory
        cmds.setAttr(address, saved)

    for evaluation in ("off", "parallel"):
        cmds.evaluationManager(mode=evaluation)
        assert inspect(b, a)["clear"]
        cmds.keyframe("outer.translateY", edit=True, absolute=True, time=(0, 0), valueChange=-2.4)
        overlap = inspect(b, a)
        assert not overlap["clear"] and overlap["gapMm"] < .001
        rejected(lambda: task.start_layers(b, a), "起始帧")
        assert state() == initial and files(project) == directory
        cmds.keyframe("outer.translateY", edit=True, absolute=True, time=(0, 0), valueChange=0)
        assert inspect(a, b)["clear"]
    check_bodies(task, project, parts)
    cmds.evaluationManager(mode="off")
    scene.choose(a)
    events = []

    def observe():
        events.append((task.phase, task.layers.reading, task.total, task.completed))
        if task.phase == "capture" and task.completed == 2:
            scene.choose(b)

    task.changed.connect(observe)
    task.start_layers(a, b)
    expect_error(task.start)
    expect_error(lambda: task.start_layers(b, a))
    wait_for(task, 240000)
    task.changed.disconnect(observe)
    assert task.phase == "complete", task.message
    assert scene.current() == b and state() == initial
    assert any(p == "capture" and reading and total == 74 and n == 37 for p, reading, total, n in events)
    assert events[-1] == ("complete", True, 37, 37)
    progress = [(reading, n) for phase, reading, total, n in events if phase == "capture"]
    assert progress == ([(False, n) for n in range(38)] + [(True, n) for n in range(37, 75)])
    assert all(not any(values) for values in snapshot(parts))
    record = task.layers.result
    group = task.directory
    assert record.group == group and record.garments() == (a, b)
    assert len(task.layers.fingerprints) == 2 and record.matches(task.layers.fingerprints)
    assert record.matches({record.doc["clothId"]: record.doc["inputHash"]}) is None
    assert task.fingerprint is None
    for g in parts:
        cmds.pyrCapture(compare=True, physics=True, cloth=g["cloth"])
        while cmds.pyrCapture(sample=True) < 37:
            pass
        single = cmds.pyrCapture(finish=True)
        assert record.fingerprints[cmds.ls(g["cloth"], uuid=True)[0]] == single
    for g, job_id in zip(parts, task.layers.jobs):
        g["folder"] = group.parent / job_id
        g["path"] = "cache/pyrrha/{}/result.json".format(job_id)
        uid = cmds.ls(g["cloth"], uuid=True)[0]
        g["resultDoc"] = scene.result_summary(g["folder"] / "result.json", uid)
    other = layer_result.record(parts[1]["folder"] / "result.json", record.peer["clothId"])
    assert record.fingerprints == other.fingerprints and other.garments() == (b, a)
    verify_trace(record, other)
    verify_drives(record, other)
    import timing_test
    timing_test.verify(other.path, other.doc, other, host=True)
    close = record.closest()
    assert 1. <= close["gapMm"] < 2. and close["frame"] == close["step"] / 6
    assert close["faces"] == tuple(reversed(other.closest()["faces"]))
    assert cmds.pyrAttachLayers(parts[0]["path"]) == group.name
    verify(parts, group)
    installed = snapshot(parts)
    before = files(project)

    def compare(expected):
        from pyrrha_physics.input_change import Comparison
        reasons = Comparison(record.doc, record.peer)
        task.start_layers(b, a, compare=True, comparison=reasons)
        wait_for(task, 50000)
        assert task.phase == "checked", task.message
        assert task.fingerprint is None and task.directory is None
        assert record.matches(task.layers.fingerprints) is expected
        assert reasons.matches(record.peer, record.doc)
        assert reasons.changes[record.doc["clothId"]]["field"] == "same"
        assert (reasons.changes[record.peer["clothId"]]["field"] == "same") == expected
        assert other.matches(task.layers.fingerprints) is expected
        assert snapshot(parts) == installed and files(project) == before

    compare(True)
    cmds.pyrSetWeights(node=b, allVertices=True, value=.9)
    compare(False)
    assert task.layers.fingerprints[record.doc["clothId"]] == record.doc["inputHash"]
    cmds.pyrSetWeights(node=b, allVertices=True, value=1.)
    compare(True)
    cmds.setAttr(b + ".selfContact", False)
    compare(False)
    cmds.setAttr(b + ".selfContact", True)
    compare(True)
    receipt = group / "complete.json"
    for path in (receipt, group / "mapping.json", other.path, record.path):
        original = path.read_bytes()
        path.write_bytes(original[:-4])
        for side in (record, other):
            rejected(lambda: scene.result_summary(side.path, side.doc["clothId"]))
        path.write_bytes(original)
    assert snapshot(parts) == installed

    for reading, cancel in ((False, False), (True, False), (True, True), (False, True)):
        def interrupt():
            if (task.phase == "capture" and task.layers.reading == reading
                    and task.layers.sampled == 1 and not seen):
                seen.append(True)
                if cancel:
                    task.cancel()
                else:
                    cmds.setAttr(b + ".followStrength", .5)
        seen = []
        task.changed.connect(interrupt)
        task.start_layers(a, b)
        wait_for(task, 60000)
        task.changed.disconnect(interrupt)
        assert seen and task.phase == ("cancelled" if cancel else "failed"), (task.phase, task.message)
        assert not task.directory.exists() and state() == initial
        assert snapshot(parts) == installed
        if not cancel:
            cmds.setAttr(b + ".followStrength", .65)
    assert (group / "complete.json").is_file()

    def stop_worker():
        if task.phase == "starting" and not task.cancel_pending:
            task.cancel()
    task.changed.connect(stop_worker)
    task.start_layers(a, b)
    wait_for(task, 180000)
    task.changed.disconnect(stop_worker)
    assert task.phase == "cancelled" and not (task.directory / "complete.json").exists()
    assert snapshot(parts) == installed and state() == initial

    path = (project / "task.mb").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaBinary", force=True)
    cmds.setAttr(only("pyrCollider") + ".driveStrength", .1)
    cmds.setKeyframe("support.translateY", time=4+1/6., value=-4)
    task.start_layers(b, a)
    wait_for(task, 180000)
    assert task.phase == "failed" and "tracking error" in task.message, (task.phase, task.message)
    assert (task.directory / "simulation/contact-failure.bin").is_file()
    rejected_group(task.directory, (a, b))
    assert snapshot(parts) == installed and not (task.directory / "complete.json").exists()
    cmds.setAttr(b + ".thicknessMm", .6)
    task.start_layers(a, b)
    wait_for(task, 180000)
    assert task.phase == "failed" and "tracking error" in task.message, (task.phase, task.message)
    rejected_group(task.directory, (a, b))
    assert snapshot(parts) == installed and not (task.directory / "complete.json").exists()
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    before = files(project)
    compare(True)
    verify(parts, group)
    assert snapshot(parts) == installed

    task.start_layers(a, b)
    cmds.pyrCapture(sample=True)
    other_project = project / "other"
    other_project.mkdir()
    (other_project / "workspace.mel").write_bytes((project / "workspace.mel").read_bytes())
    maya_directory(other_project)
    wait_for(task)
    assert task.phase == "failed" and not task.directory.exists()
    maya_directory(project)
    assert snapshot(parts) == installed

    task.start_layers(b, a, compare=True)
    cmds.file(new=True, force=True)
    cmds.currentTime(13)
    wait_for(task)
    assert task.phase == "failed" and cmds.currentTime(q=True) == 13 and not scene.garments()
    print("Verified paired input capture, read-only comparison, cancellation and failure", close)


if __name__ == "__main__":
    run(test)
