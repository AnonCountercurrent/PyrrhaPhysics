"""Animated collider capture must preserve the exact Maya sample instants."""
import json
from pathlib import Path
import struct

from maya import cmds
from fixture import expect_error, only, output, run, swatch


def capture(name=None):
    cmds.pyrCapture(physics=True, **({"begin": name} if name else {"compare": True}))
    progress = [cmds.pyrCapture(sample=True) for _ in range(9)]
    assert progress == [1,1,1,1,2,2,2,2,3], progress
    return cmds.pyrCapture(finish=True)


def test(project):
    transform, source = swatch()
    expect_error(cmds.pyrCreateCollider)
    cmds.pyrCreateCloth()
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".startFrame", -2)
    cmds.setAttr(solver + ".endFrame", 0)
    cmds.currentTime(-2)
    cmds.select(output() + ".vtx[0]")
    cmds.pyrBindRest()
    cmds.select(transform)
    expect_error(cmds.pyrCreateCollider)
    target = cmds.polyPlane(name="target", sx=2, sy=2, w=24, h=24, ch=False)[0]
    expect_error(cmds.pyrCreateCollider)
    cmds.polyTriangulate(target, ch=False)
    parent = cmds.group(target, name="animatedParent")
    cmds.setAttr(parent + ".translateY", 7)
    shape = cmds.listRelatives(target, shapes=True, noIntermediate=True)[0]
    for time, height, deform in ((-2,2,0), (-1.5,6,1), (-1,2,0), (0,4,1)):
        cmds.setKeyframe(target + ".translateY", time=time, value=height)
        cmds.setKeyframe(shape + ".pnts[0].pnty", time=time, value=deform)
    cmds.select(target)
    node = cmds.pyrCreateCollider()
    assert only("pyrCollider") == node
    assert not cmds.getAttr(shape + ".intermediateObject")
    cmds.undo()
    assert not cmds.ls(type="pyrCollider")
    cmds.redo()
    assert only("pyrCollider") == node and cmds.pyrCreateCollider() == node
    expect_error(cmds.pyrCreateCloth)
    assert cmds.listConnections(node + ".solver") == [solver]
    cmds.setAttr(node + ".radiusMm", 1.25)
    cmds.currentTime(9)
    cmds.select(node)
    manifest = Path(capture("collider"))
    assert cmds.currentTime(q=True) == 9 and cmds.ls(sl=True) == [node]
    doc = json.loads(manifest.read_bytes())
    assert doc["schemaVersion"] == 5 and doc["motion"]["shape"] == [9,9,3]
    assert doc["physics"]["colliders"][0]["radius"] == 0.00125
    data = (manifest.parent / "input/motion.bin").read_bytes()
    assert len(data) == 9 * 9 * 12
    for step, expected in ((0,9), (2,14), (4,9), (8,12)):
        actual = struct.unpack_from("<f", data, step * 9 * 12 + 4)[0] * 100
        assert abs(actual - expected) < 0.0001, (step, actual, expected)
    digest = doc["inputHash"]
    assert capture() == digest
    node = cmds.rename(node, "body")
    assert capture() == digest
    cmds.setKeyframe(target + ".translateY", time=-1.5, value=5)
    assert capture() != digest
    cmds.undo()
    assert capture() == digest
    cmds.pyrCapture(begin="changedBody", physics=True)
    cmds.pyrCapture(sample=True)
    cmds.setAttr(parent + ".translateX", 4)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    assert cmds.currentTime(q=True) == 9
    assert not (project / "cache/pyrrha/changedBody/job.json").exists()
    cmds.undo()
    other = cmds.polyPlane(name="second", sx=1, sy=1, w=2, h=2)[0]
    cmds.polyTriangulate(other)
    cmds.select(other)
    other_node = cmds.pyrCreateCollider()
    assert node != other_node
    double = json.loads(Path(capture("two")).read_bytes())
    assert double["motion"]["shape"] == [9,13,3]
    ids = [m["id"] for m in double["physics"]["colliders"]]
    scene_ids = sorted(cmds.ls(n, uuid=True)[0] for n in cmds.ls(type="pyrCollider"))
    assert ids == scene_ids, (ids, scene_ids)
    for extension, file_type in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("body." + extension)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, force=True, type=file_type)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert capture() == double["inputHash"]
    cmds.disconnectAttr(shape + ".outMesh", node + ".inMesh")
    expect_error(lambda: cmds.pyrValidate(physics=True))
    cmds.pyrValidate()  # diagnostic does not consume contact targets


if __name__ == "__main__":
    run(test)
