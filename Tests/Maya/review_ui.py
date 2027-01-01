"""Inspect the actual VP2 colour buffer and the physical result independently."""
import csv
import json
import os
import shutil

from maya import cmds
from pyrrha_physics._qt import QtGui

from fixture import only
from hem_preview import open_panel, render


def isolated(root):
    source = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    info = json.loads((source/"data"/name/"demo.json").read_text(encoding="utf-8"))
    assert info["verified"] and info["id"] == name
    output = root/"GUI Test"
    scene = info["versions"]["lift"]["scene"]
    (output/scene).parent.mkdir(parents=True)
    shutil.copyfile(str(source/scene), str(output/scene))
    jobs = []
    for key in ("lift", "later"):
        job = info["versions"][key]["job"]
        relative = "cache/pyrrha/" + job
        dest = output/relative
        records = source/relative
        shutil.copytree(str(records/"output"), str(dest/"output"))
        for file in ("result.json", "contact.csv"):
            shutil.copyfile(str(records/file), str(dest/file))
        jobs.append(dest)
    cmds.file((output/scene).as_posix(), open=True, force=True)
    return jobs


def pixels(view, root, key, log):
    path = root/("23-" + key + ".png")
    render(view, path, height=900)
    image = QtGui.QImage(str(path))
    assert not image.isNull()
    pink = cyan = yellow = 0
    for y in range(0, image.height(), 2):
        for x in range(0, image.width(), 2):
            r,g,b,_ = image.pixelColor(x,y).getRgb()
            pink += r>180 and b>90 and g+65<r and g+40<b
            cyan += b>170 and g>155 and r+65<g and r+70<b
            yellow += r>185 and g>145 and b+75<g
    log("{} pink/cyan/yellow {} {} {}".format(key, pink, cyan, yellow))
    return pink,cyan,yellow


def checks(root, log):
    from pyrrha_physics import manager, paint, review, scene, tasks
    job, later = isolated(root)
    yield 450
    with (job/"contact.csv").open(newline="") as file:
        rows = {(int(r["step"]),int(r["collider"])): r for r in csv.DictReader(file)}
    doc = json.loads((job/"result.json").read_text())
    bodies = doc["physics"]["colliders"]
    palm, body = sorted(range(2), key=lambda i: bodies[i]["vertexCount"])

    def sample(t, index):
        report = review.status().split("|")
        assert report[:2] == ["ok", str(t)], (report, panel.note.text())
        row = rows[info["substeps"]*t, index]
        assert abs(float(report[2]) - float(row["tracking_m"])*1000) < 1e-8
        assert int(report[3]) == int(row["tracking_vertex"])

    info = doc["physics"]
    view = manager.show()
    view.setFixedWidth(320)
    view.setFixedHeight(850)
    view.tabs.setCurrentIndex(view.CACHE)
    versions = view.versions
    panel = versions.review
    ocular, cam = open_panel()
    cmds.currentTime(54)
    # Let Maya finish its deferred startup calls to selectSuperContext.
    yield 3200
    assert panel.switch.isEnabled(), (panel.note.text(), versions.info.text())
    cache = only("pyrCache")
    assert cmds.getAttr(cache + ".outStatus") == "cache"
    plain = pixels(ocular, root, "plain", log)
    nodes = set(cmds.ls())
    previous = cmds.undoInfo(q=True, undoName=True)
    panel.switch.click()
    yield 500
    assert review.active(), (panel.note.text(), panel.note.toolTip(), cmds.currentCtx())
    panel.body.setCurrentIndex(body)
    panel.mode.setCurrentIndex(1)
    yield 450
    sample(54, body)
    target = pixels(ocular, root, "target", log)
    panel.mode.setCurrentIndex(2)
    yield 450
    proxy = pixels(ocular, root, "proxy", log)
    panel.mode.setCurrentIndex(0)
    panel.scale.setCurrentIndex(panel.scale.findData(1000))
    yield 450
    sample(54, body)
    both = pixels(ocular, root, "both", log)
    assert view.grab().save(str(root/"23-panel.png"))
    assert view.tabs.currentWidget().horizontalScrollBar().maximum()==0
    panel.peak.click()
    yield 350
    peak = pixels(ocular, root, "peak", log)
    panel.peak.click()
    panel.body.setCurrentIndex(palm)
    yield 450
    sample(54, palm)
    hand = pixels(ocular, root, "hand", log)
    assert set(cmds.ls()) == nodes
    assert cmds.undoInfo(q=True, undoName=True) == previous, (previous,cmds.undoInfo(q=True,undoName=True))
    assert target[0] > plain[0]+250 and target[1] <= plain[1]+25
    assert proxy[1] > plain[1]+250 and proxy[0] <= plain[0]+25
    assert both[0] > plain[0]+250 and both[1] > plain[1]+250 and both[2] > plain[2]+5
    assert peak[2] > plain[2]+5
    full = QtGui.QImage(str(root/"23-both.png"))
    single = QtGui.QImage(str(root/"23-peak.png"))
    changed = sum(full.pixel(x,y)!=single.pixel(x,y)
                  for y in range(0, full.height(), 3) for x in range(0, full.width(), 3))
    assert changed > 20, changed
    assert plain[1]+20 < hand[1] < both[1]
    for t in (77, 105, 32, 68, 24):
        cmds.currentTime(t)
        yield 85
        sample(t, palm)
    pixels(ocular, root, "hand24", log)
    for t, expected in ((53.5,"fraction"), (121,"range"), (-1,"range")):
        cmds.currentTime(t)
        yield 150
        assert review.status() == expected, review.status()
        colors = pixels(ocular, root, expected+str(t), log)
        assert all(a <= b+20 for a,b in zip(colors,plain))
    cmds.currentTime(60)
    yield 260
    sample(60,palm)
    cmds.setToolTo("selectSuperContext")
    yield 420
    assert not review.active() and not panel.details.isVisible()
    assert all(a <= b+20 for a,b in zip(pixels(ocular, root, "exit", log),plain))
    log("No nodes, no undo or stale overlay. Live VP2 and integer sample checks passed")

    panel.switch.click()
    # Input fallback inside the part of the timeline covered by the recording.
    cloth_file = job/"output"/"positions.bin"
    def flip_byte(path):
        with path.open("r+b") as stream:
            offset = 64*12*doc["vertexCount"]
            stream.seek(offset)
            value = stream.read(1)[0]
            stream.seek(offset)
            stream.write(bytes([value ^ 1]))
    flip_byte(cloth_file)
    cmds.currentTime(64)
    yield 280
    assert review.status() == "input"
    assert "input:" in cmds.getAttr(cache + ".outStatus")
    assert all(a <= b+20 for a,b in zip(pixels(ocular, root, "fallback", log),plain))
    flip_byte(cloth_file)
    cmds.currentTime(60)
    sample(60,palm)
    # Orbit the camera without leaving the active tool.
    cmds.tumble(cam, pivotPoint=(0, 110, 0), rotationAngles=(16.0, 0.0))
    yield 250
    sample(60,palm)
    assert pixels(ocular, root, "orbit", log)[0] > 15
    cmds.tumble(cam, pivotPoint=(0, 110, 0), rotationAngles=(-16.0, 0.0))
    yield 300
    old = panel.body.currentText()
    renamed = cmds.rename(old, "RenamedSurface")
    yield 480
    assert panel.body.currentText() == renamed
    cmds.delete(renamed)
    replacement = cmds.createNode("pyrCollider", name=renamed)
    yield 480
    assert panel.body.currentText().startswith("已录制"), panel.body.currentText()
    sample(60,palm)
    cmds.delete(replacement)
    versions.source.click()
    assert not review.active()
    versions.cache.click()
    panel.switch.click()
    yield 250
    sample(60,palm)
    path = job/"output"/"contact.bin"
    # Only this isolated copy is corrupted, never the source demo.
    offset = 8 + sum(c["faceCount"]*12 + 24*60*c["vertexCount"] for c in bodies)
    with path.open("r+b") as file:
        file.seek(offset)
        saved = file.read(1)
        file.seek(offset)
        file.write(bytes([saved[0]^1]))
    cmds.currentTime(59)
    cmds.currentTime(60)
    yield 460
    assert review.status() == "damaged"
    assert cmds.getAttr(cache + ".outStatus") == "cache"
    assert all(a <= b+20 for a,b in zip(pixels(ocular, root, "corrupt", log),plain))
    cmds.currentTime(61)
    sample(61,palm)
    panel.switch.click()
    path.rename(job/"missing.bin")
    panel.switch.click()
    assert not review.active() and "无法" in panel.note.text()
    assert cmds.getAttr(cache + ".outStatus") == "cache"
    del doc["contactSurfaces"]
    (job/"result.json").write_text(json.dumps(doc))
    versions.reload()
    assert not panel.switch.isEnabled() and "没有" in panel.note.text()
    cmds.currentTime(65)
    assert cmds.getAttr(cache + ".outStatus") == "cache"
    log("Rename/replacement, bad frame, missing file and legacy manifest isolated from cloth")

    def mount(path):
        for i in range(versions.items.count()):
            versions.items.setCurrentRow(i)
            if path.name in (versions.selected() or ""):
                break
        assert path.name in versions.selected()
        versions.mount.click()
        assert path.name in versions.current
    mount(later)
    panel.switch.click()
    yield 250
    assert review.active()
    mount(job)
    assert not review.active()
    mount(later)
    panel.switch.click()
    assert review.active()
    paint.apply(scene.current())
    assert paint.current() and not review.active()
    panel.switch.click()
    assert review.active() and not paint.current()
    manager.close()
    yield 420
    assert not review.active()
    view = manager.show()
    view.tabs.setCurrentIndex(view.CACHE)
    view.versions.review.switch.click()
    assert review.active()
    tasks.instance().start(compare=True)
    assert not review.active()
    while tasks.instance().active:
        yield 55
    view.tabs.setCurrentIndex(view.CACHE)
    view.versions.review.switch.click()
    assert review.active()
    from physical import grid
    primary = scene.current()
    grid(3, 3, name="Other")
    cmds.pyrCreateCloth()
    other = next(n for n in scene.garments() if n != primary)
    cmds.select(other)
    view.refresh(force=True)
    assert not review.active() and scene.current()==other
    cmds.select(primary)
    view.refresh(force=True)
    assert scene.current()==primary
    view.versions.review.switch.click()
    assert review.active()
    cmds.delete(cache)
    yield 450
    assert not review.active()
    cmds.undo()
    yield 450
    assert cmds.objExists(cache)
    view.versions.review.switch.click()
    assert review.active(), view.versions.review.note.text()
    cmds.file(new=True, force=True)
    yield 550
    assert not review.active()
    manager.close()
    log("Version, tool, capture, manager and scene changes clean up the overlay")
