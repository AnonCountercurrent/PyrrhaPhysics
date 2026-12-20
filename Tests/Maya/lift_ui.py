"""Compare successful pressure/lift poses and rejected substeps in one disposable Maya GUI."""
from hashlib import sha256
import json
import math
import os
import re

from maya import cmds

from fixture import only
from hem_preview import open_panel, render
from section_ui import wait as wait_section
from failure_ui import wait as wait_report
from pressure_solve import stamp


def camera(view, node, yaw, pitch, center, height):
    h, v = math.radians(yaw), math.radians(pitch)
    offset = (math.sin(h)*math.cos(v), -math.sin(v), math.cos(h)*math.cos(v))
    cmds.setAttr(node+".translate", *[c+160*d for c,d in zip(center,offset)])
    cmds.setAttr(node+".rotate", pitch,yaw,0)
    cmds.setAttr(node+".orthographicWidth",height*view.portWidth()/view.portHeight())


def snapshot(widget, path):
    assert widget.grab().save(str(path))
    return stamp(path)


def checks(root, log):
    from pyrrha_physics import manager
    project = root.parents[1]
    stem = os.environ["PYRRHA_GUI_DEMO"]
    receipt = os.environ["PYRRHA_GUI_RECEIPT"]
    assert re.fullmatch("PressureLift_[a-f0-9]{12}",stem)
    source = project/"data"/stem/"lift.json"
    assert stamp(source)==receipt
    doc = json.loads(source.read_bytes())
    assert doc["id"]==stem
    scenes = project/"scenes"/stem
    captures = root/"frames"
    captures.mkdir()
    proof = dict(id=stem,sha256=receipt,images={})
    cmds.workspace(project.as_posix(),openWorkspace=True)
    good = [r for r in doc["versions"] if r["phase"]=="complete"]
    failed = [r for r in doc["versions"] if r["phase"]=="failed"]
    for item in good:
        path = scenes/item["scene"]
        assert path.parent==scenes and stamp(path)==item["sceneSha256"]
        cmds.file(path.as_posix(), open=True, force=True)
        yield 190
        view, cam = open_panel()
        yield 300
        node = only("pyrCache")
        assert cmds.getAttr(node+".manifestPath")=="cache/pyrrha/{}/result.json".format(item["job"])
        assert cmds.ls(only("pyrCloth"),uuid=True)==[doc["clothId"]]
        for label, parameters, frames in (
                ("front", (12.,-4.,(0.,113.,6.),78.), [20,40,53,60,66,80,84,85,87,90,100,120]),
                ("end", (57.,-10.,(3.,99.,13.),35.), [53,60,66,80,85,87]),
                ("under", (32.,18.,(3.,98.,13.),31.), [60,80,85])):
            camera(view, cam, *parameters)
            for frame in frames:
                cmds.currentTime(frame)
                assert cmds.getAttr(node+".outStatus")=="cache"
                yield 36
                name = "{}-{}-{:03d}.png".format(item["name"],label,frame)
                capture = captures/name
                render(view,capture,660)
                proof["images"][name] = stamp(capture)
        assert stamp(path)==item["sceneSha256"]
        log("Captured " + item["name"] + " at matched camera poses")
    if failed:
        panel = manager.show().versions
        yield 450
        for item in failed:
            job = project/"cache"/"pyrrha"/item["job"]
            assert not (job/"result.json").exists()
            if "contact-failure.bin" not in item["evidence"]:
                continue
            panel.inspect_failures(item["job"])
            window = panel.failure_dialog
            yield from wait_report(window)
            assert window.report and window.report["jobId"] == item["job"], window.note.text()
            name = item["name"]+"-report.png"
            proof["images"][name] = snapshot(window, captures/name)
            window.inspect.click()
            review = window.section_window
            for mode, label in ((0, "target"),(1, "proxy"),(2, "tracking")):
                review.mode.setCurrentIndex(mode)
                yield from wait_section(review)
                assert review.plot.data and review.plot.data["options"]["mode"]==label
                name = item["name"]+"-"+label+".png"
                proof["images"][name] = snapshot(review, captures/name)
            window.close()
            assert stamp(job/"contact-failure.bin")==item["evidence"]["contact-failure.bin"]
            log("Captured verified sections " + item["name"])
        manager.close()
    assert stamp(source) == receipt
    data = (json.dumps(proof,indent=2)+"\n").encode("utf8")
    with (root/"poses.json").open("xb") as f:
        f.write(data)
    log("Captured {} images {}".format(len(proof["images"]),sha256(data).hexdigest()))
