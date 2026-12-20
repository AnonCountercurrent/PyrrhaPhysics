"""Compare a rejected joint substep with unchanged Maya playback on both garments."""
import json
import os
import time

from maya import cmds
from maya.api import OpenMaya as om

import failure_ui
import gap_ui
import section_ui
from pressure_solve import stamp


def mounted():
    return {cache: tuple(cmds.getAttr(cache+"."+attr) for attr in
                         ("layerGroup", "manifestPath", "boundOutputHash", "enabled", "outStatus"))
            for cache in cmds.ls(type="pyrCache")}


def selected_face(owner, face):
    from pyrrha_physics import scene
    from pyrrha_physics.layer_failure import address
    active = om.MGlobal.getActiveSelectionList()
    assert active.length() == 1, owner.hint.text()
    dag, component = active.getComponent(0)
    assert component.hasFn(om.MFn.kMeshPolygonComponent), owner.hint.text()
    index, local = address(owner.faces.info, face)
    assert list(om.MFnSingleIndexedComponent(component).getElements()) == [local]
    expected = owner.faces.info["members"][index]
    garment, = cmds.ls(expected["clothId"], type="pyrCloth", long=True)
    result = scene.validation_info(cmds.pyrValidate(cloth=garment))["result"]
    assert dag.fullPathName() == result, (dag.fullPathName(), result)


def check_source(cache, item):
    folder = cache / item["job"]
    assert stamp(folder / "pair.json") == item["evidence"]["pair.json"]
    assert stamp(folder / "simulation/contact-failure.bin") == item["combined"]["contact-failure.bin"]
    assert not (folder / "complete.json").exists() and not (folder / "cancel.request").exists()
    assert all(not (cache / name / "result.json").exists() for name in item["unpublished"])


def checks(root, log, shot):
    from pyrrha_physics import failure, gap, manager, scene, section
    from pyrrha_physics.section_plot import PEER
    project = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    receipt = project / "data" / name / "shot.json"
    assert stamp(receipt) == os.environ["PYRRHA_GUI_RECEIPT"]
    data = json.loads(receipt.read_bytes())
    good = next(d for d in data["versions"] if d["gapMm"] == 4 and d["phase"] == "complete")
    samples = [d for d in data["versions"] if d["phase"] == "failed"]
    first = next(d for d in samples if d["gapMm"] == 12 and d["grab"])
    last = next(d for d in samples if d["gapMm"] == 2.5 and not d["grab"])
    body, = [k for k,v in data["colliders"].items() if v == "Body"]
    cache = project / "cache/pyrrha"
    for item in samples:
        check_source(cache, item)
    file = project / "scenes" / name / good["scene"]
    assert stamp(file) == good["sceneSha256"]
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(file.as_posix(), open=True, force=True)
    yield 280
    view = manager.show()
    view.tabs.setCurrentIndex(view.CACHE)
    panel = view.versions
    garments = [m["cloth"] for m in data["members"]]
    scene.choose(garments[1])
    view.refresh(force=True)
    yield 360
    original = mounted()
    assert len(original) == 2 and all(v[0] == good["job"] and v[-1] == "cache" for v in original.values())
    before = section_ui.state()
    assert scene.current() == garments[1] and panel.history.isEnabled()
    ids = {e.job for e in panel.failures if e.request_hash}
    assert all(d["job"] in ids for d in samples) and good["job"] not in ids
    log("Found {} joint failures from liner".format(len(ids)))
    start = time.monotonic()
    panel.inspect_failures(first["job"])
    log("Open and scan {:.3f}s".format(time.monotonic()-start))
    owner = panel.failure_dialog
    assert owner.job and owner.entry().job == first["job"]
    owner.stop.click()
    yield from failure_ui.wait(owner)
    assert "取消" in owner.note.text() and not owner.face.isEnabled()
    owner.retry.click()
    for item in (last, first):
        owner.choose.setCurrentIndex(owner.choose.findData(item["job"]))
    yield from failure_ui.wait(owner)
    assert owner.report, (owner.note.text(), owner.raw.toPlainText())
    assert owner.evidence["layers"]["groupId"] == first["job"] and owner.report["step"] == 388
    assert good["job"][:8] in owner.hint.text() and first["job"][:8] in owner.hint.text()
    assert "1.245526" in owner.pair.text() and owner.face.isEnabled()
    main = owner.table.topLevelItem(owner.report["failedIndex"])
    assert main.child(0).text(3).strip() == "A 107" and "不足" in main.child(0).text(0)
    assert owner.table.horizontalScrollBar().maximum() == 0
    assert all(name in owner.pair.text() for name in garments)
    shot(owner, "pair-failure")
    owner.inspect.click()
    cut = owner.section_window
    cut.radius.setValue(80.)
    yield from section_ui.wait(cut)
    assert cut.plot.data and first["job"][:8] in cut.heading.text(), cut.status.text()
    assert garments[0] in cut.hint.text()
    assert cut.plot.data["options"]["groupId"] == first["job"]
    for i, style in enumerate((0, PEER)):
        layer, = [(text, lines) for key, text, lines in cut.plot.layers if key == style]
        assert garments[i] in layer[0] and layer[1]
        assert all(0 <= line[0] < owner.faces.info["members"][i]["faceCount"] for line in layer[1])
        test = any(garments[i] in cut.plot.identify(cut.plot.screen(
            .5*(q[2]+q[4]), .5*(q[3]+q[5]))) for q in layer[1])
        assert test
    shot(cut, "pair-section")
    cut.radius.setValue(5.)
    cut.turn.click()
    yield from section_ui.wait(cut)
    assert cut.plot.data["options"]["angleDegrees"] == 90
    shot(cut, "pair-zoom")
    cut.close()
    yield 180
    owner.check_gap.click()
    dialog = owner.gap_window
    index = next(i for i,v in enumerate(owner.report["colliders"]) if v["id"] == body)
    dialog.second.setCurrentIndex(dialog.second.findData(index))
    yield from gap_ui.wait(dialog)
    gap_ui.compare(dialog)
    assert first["job"][:8] in dialog.heading.text()
    assert dialog.table.horizontalScrollBar().maximum() == 0
    assert dialog.data["target"]["hits"][1]["face"] == 2045
    dialog.select("target", 1)
    assert dialog.table.item(dialog.table.currentRow(), 2).text().strip() == "B 517"
    assert garments[1] in dialog.note.text() and "259 / 299 / 298" in dialog.note.text(), dialog.note.text()
    shot(dialog, "pair-gap")
    assert mounted() == original and section_ui.state() == before
    log("Read-only inspection preserved both mounts, selection, time, tool, undo and scene state")
    dialog.locate.click()
    yield 480
    selected_face(owner, 2045)
    dialog.swap.click()
    yield from gap_ui.wait(dialog)
    gap_ui.compare(dialog)
    assert dialog.table.rowCount() >= 2 and dialog.active_pair[0] == index
    dialog.close()
    yield 180
    owner.table.setCurrentItem(main.child(0))
    owner.face.click()
    yield 860
    selected_face(owner, 107)
    assert not owner.stale and scene.current() == garments[1]
    assert cmds.currentTime(q=True) == before[4] and mounted() == original
    log("Selected local faces 517 and 107 on the correct displayed meshes")
    owner.choose.setCurrentIndex(owner.choose.findData(last["job"]))
    yield from failure_ui.wait(owner)
    main = owner.table.topLevelItem(owner.report["failedIndex"])
    assert [main.child(i).text(3).strip() for i in (0, 1)] == ["A 395", "A 397"]
    main.setExpanded(True)
    owner.table.setCurrentItem(main.child(1))
    owner.face.click()
    yield 430
    selected_face(owner, 397)
    shot(owner, "pair-proxy")
    owner.retry.click()
    scene.choose(garments[0])
    view.refresh(force=True)
    yield 950
    assert owner.stale and not owner.report and not owner.face.isEnabled()
    assert {e.job for e in panel.failures if e.request_hash} == ids
    panel.inspect_failures(first["job"])
    second = panel.failure_dialog
    yield from failure_ui.wait(second)
    assert second.report and second.report["step"] == 388
    assert second.entry().cloth != data["members"][1]["clothId"] and second.jump.isEnabled()
    second.jump.click()
    yield 380
    assert abs(cmds.currentTime(q=True)-388/6.) < .001 and mounted() == original
    second.inspect.click()
    second.check_gap.click()
    cmds.file(file.as_posix(), open=True, force=True)
    yield 980
    assert second.stale and not second.report and not second.jump.isEnabled()
    for _ in range(60):
        if not (failure.Review.live or section.Review.live or gap.Review.live):
            break
        yield 65
    assert not (failure.Review.live or section.Review.live or gap.Review.live)
    for item in samples:
        check_source(cache, item)
    assert stamp(file) == good["sceneSha256"]
    assert mounted() == original
    manager.close()
    yield 250
    log("Rechecked from outer, jumped explicitly and invalidated reviews on reopen")
