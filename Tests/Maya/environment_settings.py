"""Static settings are shared only by their owners, and captured once."""
from pathlib import Path
import struct
import sys

from maya import cmds
from fixture import expect_error, only, run
from physical import grid, prepare
from contact import make_tray
from tasks import wait_for


def record(name=None, cloth=None):
    from pyrrha_physics import scene
    mode = {"begin": name} if name else {"compare": True}
    if cloth:
        mode["cloth"] = cloth
    cmds.pyrCapture(physics=True, **mode)
    for i in range(100):
        if cmds.pyrCapture(sample=True) == 5:
            break
    else:
        raise AssertionError("No final frame")
    value = cmds.pyrCapture(finish=True)
    return scene.read_json(Path(value)) if name else value


def start():
    cmds.pyrCapture(compare=True, physics=True)
    cmds.pyrCapture(sample=True)


def test(project):
    from pyrrha_physics import scene
    prepare(end=5)
    cloth, solver = only("pyrCloth"), only("pyrSolver")
    gravity, contact = solver+".gravityY", cloth+".selfContact"
    empty = record()
    tray = make_tray()
    node = cmds.pyrCreateCollider()
    friction, enabled = node+".friction", node+".enabled"
    internal = node+".selfContact"
    assert cmds.getAttr(internal) and cmds.getAttr(contact)
    method = solver+".femPreconditioner"
    prediction = solver+".velocityPrediction"
    limit = solver+".extendNewtonLimit"
    assert not cmds.getAttr(limit)
    assert cmds.getAttr(prediction) == 2  # Auto, below the cloth vertex threshold
    startup = cloth+".initialization"
    assert cmds.getAttr(startup) == 0
    assert cmds.getAttr(method) == 0
    for plug in (gravity, contact, friction, enabled, method, prediction, startup, internal, limit):
        name, attr = plug.split(".")
        assert not cmds.attributeQuery(attr, node=name, connectable=True)
        assert not cmds.getAttr(plug, keyable=True)
    initial = record("initial")
    assert initial["schemaVersion"] == 5
    props = initial["physics"]
    assert props["gravityY"] == -9.81 and props["selfContact"] is True
    assert props["solver"]["linearRelativeTolerance"] == 1e-7
    assert "velocityPrediction" not in props["solver"]
    assert props["colliders"][0]["friction"] == 0.35
    assert scene.colliders(active_only=True) == [node]
    original = initial["inputHash"]
    assert original != empty and "newtonLimit" not in props["solver"]
    cmds.setAttr(limit, True)
    extended = record("extended")
    assert extended["schemaVersion"] == 5 and extended["inputHash"] != original
    assert extended["physics"]["solver"] == dict(props["solver"], newtonLimit=320)
    cmds.setAttr(solver+".strictConvergence", True)
    strict = record("strict")
    assert strict["schemaVersion"] == 10 and "newtonLimit" not in strict["physics"]["solver"]
    cmds.setAttr(limit, False)
    assert record() == strict["inputHash"]
    cmds.setAttr(solver+".strictConvergence", False)
    assert record() == original
    assert "selfContact" not in props["colliders"][0]
    cmds.setAttr(internal, False)
    alternate = record("independent")["physics"]
    assert alternate["colliders"][0]["selfContact"] is False and alternate["selfContact"] is True
    cmds.setAttr(internal, True)
    assert record() == original
    for attr, new in ((friction, 0), (internal, False), (gravity, 0), (contact, False), (enabled, False),
                      (method, 1), (prediction, 1), (startup, 2), (limit, True)):
        start()
        cmds.setAttr(attr, new)
        expect_error(lambda: cmds.pyrCapture(sample=True))
        assert record() != original
        cmds.undo()
        assert record() == original
        cmds.redo()
        assert record() != original
        cmds.undo()
    start()
    changed = cmds.createNode("pyrCollider")
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.delete(changed)
    cmds.setAttr(enabled, False)
    assert not scene.colliders(active_only=True) and record() == empty
    start()
    cmds.setAttr(enabled, True)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.setAttr(enabled, False)
    cmds.setAttr(friction, 0.71)
    cmds.setAttr(tray + ".translateX", 90)
    assert record() == empty
    src = cmds.connectionInfo(node+".inMesh", sourceFromDestination=True)
    cmds.disconnectAttr(src, node+".inMesh")
    assert record() == empty
    cmds.setAttr(enabled, True)
    expect_error(lambda: cmds.pyrValidate(physics=True))
    cmds.pyrValidate()
    cmds.connectAttr(src, node+".inMesh")
    cmds.setAttr(gravity, -4.905)
    cmds.setAttr(contact, False)
    baseline = record()
    cmds.setAttr(method,1)
    doc = record("changed")
    assert doc["schemaVersion"] == 6 and doc["inputHash"] != baseline
    assert doc["physics"]["solver"]["femPreconditioner"] == "mas"
    assert doc["physics"]["gravityY"] == -4.905
    assert doc["physics"]["selfContact"] is False
    assert doc["physics"]["colliders"][0]["friction"] == 0.71
    other = grid(2, 2, "prop", height_cm=-20)
    inactive = cmds.pyrCreateCollider()
    cmds.setAttr(inactive + ".enabled", False)
    assert record() == doc["inputHash"]
    cmds.setAttr(startup,1)
    expect_error(lambda: cmds.pyrValidate(physics=True))
    cmds.setAttr(startup,2)
    cmds.setAttr(prediction, 1)
    balanced = record("balanced")
    assert balanced["physics"]["solver"]["velocityPrediction"] is True
    assert balanced["schemaVersion"] == 8 and balanced["inputHash"] != doc["inputHash"]
    assert balanced["physics"]["initialization"] == "sag-free-v2"
    cmds.setAttr(limit, True)
    assert record() == balanced["inputHash"]
    for ext, kind in (("ma","mayaAscii"), ("mb","mayaBinary")):
        path = (project/("settings." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, force=True, type=kind)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert cmds.getAttr(method) == 1 and cmds.getAttr(prediction) == 1
        assert scene.colliders(active_only=True) == [node]
        assert cmds.getAttr(startup) == 2 and cmds.getAttr(limit)
        assert len(scene.colliders()) == 2 and record() == balanced["inputHash"]
    cmds.setAttr(limit, False)
    cmds.setAttr(prediction, 0)
    cmds.setAttr(startup,0)
    assert record() == doc["inputHash"]
    cmds.currentTime(1)
    grid(name="shirt", height_cm=120)
    second = cmds.pyrCreateCloth()
    cache = scene.cache_for(second)
    result = cmds.listConnections(cache + ".resultShape", shapes=True)[0]
    cmds.select(result + ".vtx[0]")
    cmds.pyrBindRest(cloth=second)
    first = record(cloth=cloth)
    assert first == doc["inputHash"]
    second_doc = record("other", second)
    assert second_doc["schemaVersion"] == 6
    assert second_doc["physics"]["selfContact"] is True
    assert second_doc["physics"]["gravityY"] == -4.905
    assert second_doc["physics"]["colliders"] == doc["physics"]["colliders"]
    for plug, value in ((prediction, 1), (gravity, 0), (limit, True)):
        cmds.setAttr(plug, value)
        assert record(cloth=cloth) != first and record(cloth=second) != second_doc["inputHash"]
        cmds.undo()


def gpu(project):
    from pyrrha_physics import tasks, scene
    prepare(end=8)
    gravity = only("pyrSolver") + ".gravityY"
    cmds.setAttr(gravity, 0)
    cmds.setAttr(only("pyrCloth") + ".selfContact", False)
    make_tray()
    node = cmds.pyrCreateCollider()
    cmds.setAttr(node + ".friction", 0.12)
    controller = tasks.instance()
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    root = controller.directory
    doc = scene.read_json(root/"result.json")
    assert doc["schemaVersion"] == 5 and doc["physics"]["colliders"][0]["friction"] == 0.12
    assert doc["physics"]["gravityY"] == 0 and not doc["physics"]["selfContact"]
    points = (root/"output/positions.bin").read_bytes()
    deviation = max(abs(0.30 - y) for x,y,z in struct.iter_unpack("<3f",points))
    assert deviation < 1e-6, deviation
    print("Peak Y deviation with zero gravity (m)", deviation)
    cmds.setAttr(only("pyrSolver")+".femPreconditioner",1)
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    version = scene.result_summary(controller.directory/"result.json", doc["clothId"])
    assert version["schemaVersion"] == 6 and version["inputHash"] != doc["inputHash"]
    assert version["physics"]["solver"]["femPreconditioner"] == "mas"
    normal = controller.directory
    cmds.setAttr(only("pyrSolver")+".extendNewtonLimit", True)
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    path = controller.directory/"result.json"
    extended = scene.result_summary(path, doc["clothId"])
    assert extended["schemaVersion"] == 6 and extended["inputHash"] != version["inputHash"]
    assert extended["physics"]["solver"] == dict(version["physics"]["solver"], newtonLimit=320)
    from timing_test import verify
    assert verify(path, extended, host=True)["maximumIterations"] == 320
    from copy import deepcopy
    for value in (None, 100, True, 320., 321, "320"):
        bad = deepcopy(extended)
        bad["physics"]["solver"]["newtonLimit"] = value
        try:
            scene.validate_summary(path, bad, doc["clothId"], 6)
        except ValueError:
            continue
        raise AssertionError("Invalid Newton limit accepted")
    cmds.setAttr(only("pyrSolver")+".extendNewtonLimit", False)
    for job in (normal,root,controller.directory):
        cmds.pyrAttachCache((job/"result.json").relative_to(project).as_posix())
        cmds.currentTime(4)
        assert cmds.getAttr(only("pyrCache")+".outStatus") == "cache"
    cmds.setAttr(node + ".enabled", False)
    cmds.setAttr(gravity, -9.81)
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    root = controller.directory
    doc = scene.read_json(root/"result.json")
    assert "contactSurfaces" not in doc and "colliders" not in doc["physics"]
    assert not (root/"input/motion.bin").exists()
    points = (root/"output/positions.bin").read_bytes()
    assert min(y for x,y,z in struct.iter_unpack("<3f",points)) < 0.10


if __name__ == "__main__":
    run(gpu if "--gpu" in sys.argv else test)
