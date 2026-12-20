"""Make a CUDA acceptance scene and compare every point to the native probe."""
import csv
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys

from maya import cmds
from maya.api import OpenMaya as om

from fixture import height, only, output, run
from tasks import wait_for


def grid(width=17, depth=21, name="panel", height_cm=30, spacing_cm=2):
    points = []
    indices = []
    for z in range(depth):
        for x in range(width):
            points.append(om.MPoint(x * spacing_cm, height_cm, z * spacing_cm))
            if x and z:
                corner = z * width + x
                left, back = corner - 1, corner - width
                indices.extend([back-1, left, back, corner, back, left])
    mesh = om.MFnMesh()
    mesh.create(points, [3] * (len(indices)//3), indices)
    shape = mesh.fullPathName()
    cmds.sets(shape, edit=True, forceElement="initialShadingGroup")
    transform = cmds.rename(cmds.listRelatives(shape, parent=True, fullPath=True)[0], name)
    cmds.select(transform)
    return transform


def prepare(bind=True, end=10):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=1, maxTime=end)
    cmds.currentTime(1)
    transform = grid()
    cmds.pyrCreateCloth()
    cmds.select(output() + ".vtx[0]", output() + ".vtx[16]", replace=True)
    if bind:
        assert cmds.pyrBindRest() == 2
    return transform


def compare(actual, expected):
    assert len(actual) == len(expected)
    errors = [math.sqrt(sum((a - b)**2 for a, b in zip(p, q)))
              for p, q in zip(struct.iter_unpack("<fff", actual), struct.iter_unpack("<fff", expected))]
    assert all(math.isfinite(e) for e in errors)
    return max(errors)


def test(project):
    from pyrrha_physics import scene, tasks
    prepare()
    info = scene.validate(physics=True)
    assert info["vertices"] == 357 and info["triangles"] == 640, info
    assert info["fps"] == 30 and info["end"] == 10, info
    if "--capture-only" in sys.argv or os.environ.get("PYRRHA_CAPTURE_ONLY"):
        cmds.pyrCapture(begin="swatch", physics=True)
        for _ in range(10):
            cmds.pyrCapture(sample=True)
        path = Path(cmds.pyrCapture(finish=True))
        assert scene.read_json(path)["physics"]["fixedWorldVertices"] == [0, 16]
        print("Physical capture accepted", info)
        return
    controller = tasks.instance()
    original = os.environ["PATH"]
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert os.environ["PATH"] == original
    directory = controller.directory
    if controller.phase != "complete":
        log = directory / "engine.log"
        if log.is_file():
            print(log.read_bytes()[-2000:].decode("utf-8", "replace"))
        raise RuntimeError(controller.message or controller.phase)
    doc = scene.result_summary(directory / "result.json", info["clothId"])
    assert doc["backend"] == "uipc.cuda" and doc["backendVersion"] == "libuipc 1.0.1"
    assert not cmds.getAttr(only("pyrCache") + ".enabled")
    data = (directory / "output/positions.bin").read_bytes()
    stride = 357 * 12
    assert len(data) == 10 * stride
    assert data[:stride] == (directory / "input/samples.bin").read_bytes()[:stride]
    with (directory / "steps.csv").open(newline="") as steps:
        rows = list(csv.DictReader(steps))
    assert len(rows) == 36 and max(float(r["fixed_error_m"]) for r in rows) < 1e-6
    report = {"frames": len(data) // stride, "vertices": 357, "substeps": len(rows)}
    reference = os.environ.get("PYRRHA_PROBE_POINTS")
    if reference:
        binary = Path(reference).read_bytes()
        assert len(binary) == 36 * stride
        report["probe_max_error_m"] = max(
            compare(data[f*stride:(f+1)*stride], binary[(4*f-1)*stride:(4*f)*stride])
            for f in range(1, 10))
        assert report["probe_max_error_m"] < 1e-4, report
    relative = (directory / "result.json").relative_to(project).as_posix()
    cmds.pyrAttachCache(relative)
    assert cmds.getAttr(only("pyrCache") + ".enabled")
    cmds.undo()
    assert not cmds.getAttr(only("pyrCache") + ".enabled")
    cmds.redo()
    assert cmds.getAttr(only("pyrCache") + ".manifestPath") == relative
    for frame in (10, 1, 4, 8, 10):
        cmds.currentTime(frame)
        selection = om.MSelectionList()
        selection.add(output())
        points = om.MFnMesh(selection.getDagPath(0)).getPoints(om.MSpace.kWorld)
        played = b"".join(struct.pack("<fff", p.x/100, p.y/100, p.z/100) for p in points)
        assert compare(played, data[(frame-1)*stride:frame*stride]) < 1e-6
    end_y = height(output(), 10, 348)
    report["free_drop_m"] = (30 - end_y) / 100
    assert end_y < 29 and abs(height(output(), 10) - 30) < 1e-4, report
    for extension, file_type in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("hanging." + extension)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=file_type, force=True)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert abs(height(output(), 10, 348) - end_y) < 1e-4
        controller.start(compare=True, physics=True)
        wait_for(controller)
        assert controller.fingerprint == doc["inputHash"], controller.message
    cmds.setAttr(only("pyrMaterial") + ".bending", 2e-5)
    controller.start(compare=True, physics=True)
    wait_for(controller)
    assert controller.phase == "checked" and controller.fingerprint != doc["inputHash"]
    assert abs(height(output(), 10, 348) - end_y) < 1e-4
    # Cancel after the worker has actually computed part of the new job.
    cmds.setAttr(only("pyrSolver") + ".endFrame", 50)

    def cancel():
        if (controller.phase == "processing" and controller.completed >= 2
                and not controller.cancel_pending):
            controller.cancel()

    controller.changed.connect(cancel)
    controller.start(physics=True)
    wait_for(controller, 240000)
    controller.changed.disconnect(cancel)
    assert controller.phase == "cancelled", (controller.phase, controller.message)
    assert not (controller.directory / "result.json").exists()
    assert abs(height(output(), 10, 348) - end_y) < 1e-4
    print(json.dumps(report, indent=2))
    if os.environ.get("PYRRHA_KEEP_PHYSICS"):
        destination = Path(os.environ["PYRRHA_KEEP_PHYSICS"])
        destination.mkdir(parents=True)
        (destination / "summary.json").write_text(json.dumps(report, indent=2))
        for name in ("job.json", "result.json", "worker.log", "engine.log", "steps.csv"):
            shutil.copyfile(str(directory / name), str(destination / name))


if __name__ == "__main__":
    run(test)
