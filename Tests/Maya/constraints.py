"""Author independent motion constraints in Maya and inspect each substep."""
import json
from pathlib import Path
import struct

from maya import cmds
from maya.api import OpenMaya as om
from colliders import capture
from fixture import expect_error, only, output, run, swatch


def read(path):
    doc = json.loads(path.read_bytes())
    data = {}
    for name, array in doc["driveStreams"].items():
        raw = (path.parent / array["path"]).read_bytes()
        data[name] = list(v[0] for v in struct.iter_unpack("<I" if name == "indices" else "<f", raw))
    return doc, data


def uid(node):
    return cmds.ls(node, uuid=True)[0]


def matrix(node, t):
    return om.MMatrix(cmds.getAttr(node + ".worldMatrix[0]", time=t))


def close(a, b, epsilon=2e-5):
    assert len(a) == len(b) and all(abs(x-y) < epsilon for x, y in zip(a,b)), (a,b)


def key(plug, samples):
    for t, x in samples:
        cmds.setKeyframe(plug, time=t, value=x, inTangentType="linear", outTangentType="linear")


def verify_mute(nodes, doc, streams):
    original = doc["inputHash"]
    channels = doc["physics"]["drives"]
    for node in nodes:
        index, = (i for i,d in enumerate(channels) if d["id"] == uid(node))
        mute = node + ".muteStrength"
        level = node + ".strength"
        assert not cmds.attributeQuery("muteStrength", node=node, connectable=True)
        assert not cmds.getAttr(mute, keyable=True) and not cmds.getAttr(mute)
        curve = cmds.keyframe(level, q=True, valueChange=True)
        bound = cmds.getAttr(node + ".weights")
        cmds.setAttr(mute, True)
        trial, samples = read(Path(capture("mute_{}_{}".format(channels[index]["kind"], index))))
        assert trial["inputHash"] != original and trial["physics"] == doc["physics"]
        expected = streams["strengths"].copy()
        expected[index::len(channels)] = [0.0] * 9
        assert samples == dict(streams, strengths=expected)
        assert cmds.keyframe(level, q=True, valueChange=True) == curve
        assert cmds.getAttr(node + ".weights") == bound
        cmds.undo()
        assert not cmds.getAttr(mute) and capture() == original
        cmds.redo()
        assert cmds.getAttr(mute) and capture() == trial["inputHash"]
        cmds.undo()
        # The same capture as replacing only strength with a literal zero.
        cmds.undoInfo(openChunk=True, chunkName="Zero strength reference")
        try:
            if curve:
                cmds.cutKey(level, clear=True)
            cmds.setAttr(level, 0.0)
        finally:
            cmds.undoInfo(closeChunk=True)
        assert capture() == trial["inputHash"]
        cmds.undo()
        assert capture() == original and cmds.keyframe(level, q=True, valueChange=True) == curve


def test(project):
    transform, source = swatch()
    cloth = cmds.pyrCreateCloth()
    shape = output()
    cmds.currentTime(1)
    assert cmds.pyrBindRest(noFixed=True) == 0
    validate = lambda: cmds.pyrValidate(physics=True)
    expect_error(validate)
    cmds.select(shape + ".vtx[0]", shape + ".vtx[2]")
    assert cmds.pyrSetWeights(node=cloth, selectedVertices=True, value=0.8) == 2
    assert cmds.getAttr(cloth + ".followWeights") == [0.8, 0, 0.8, 0]
    cmds.undo()
    assert not cmds.getAttr(cloth + ".followTopology")
    cmds.redo()
    key(cloth + ".followStrength", [(1, 0), (1.5, 1), (3, 0.25)])
    validate()
    cmds.currentTime(1.5)
    cmds.select(shape + ".f[1]")
    expect_error(lambda: cmds.pyrCreateConstraint(kind="grab"))
    cmds.select(shape + ".vtx[0:1]")
    left = cmds.pyrCreateConstraint(kind="grab")
    assert cmds.getAttr(left + ".weights") == [1, 1, 0, 0]
    assert cmds.getAttr(left + ".strength") == 0 and cmds.getAttr(left + ".bindFrame") == 1.5
    cmds.undo()
    assert not cmds.objExists(left)
    cmds.redo()
    expect_error(validate)
    hand = cmds.spaceLocator(name="leftControl")[0]
    parent = cmds.group(hand, name="pivot")
    cmds.setAttr(hand + ".translateX", -4)
    cmds.setAttr(parent + ".scale", 1.2, 1.2, 1.2)
    key(parent + ".translateY", [(1, 2), (1.5, 7), (3, 5)])
    key(hand + ".rotateZ", [(1, 5), (1.5, 30), (2.25, 75), (3, 45)])
    cmds.currentTime(2.75)
    assert cmds.pyrPickTarget(constraint=left, target=hand) == left
    assert cmds.currentTime(query=True) == 2.75
    validate()
    cmds.undo()
    expect_error(validate)
    cmds.redo()
    key(left + ".strength", [(1, 0), (1.5, 0), (2, 1), (2.5, 0)])
    cmds.select(shape + ".vtx[1]")
    cmds.pyrSetWeights(node=left, value=0.45, selectedVertices=True)
    cmds.select(shape + ".vtx[2:3]")
    right = cmds.pyrCreateConstraint(kind="attach")
    assert cmds.getAttr(right + ".strength") == 1
    other = cmds.spaceLocator(name="rightControl")[0]
    cmds.pyrPickTarget(constraint=right, target=other)
    cmds.select(shape + ".vtx[3]")
    pin = cmds.pyrCreateConstraint(kind="pin")
    cmds.select(shape + ".vtx[1]")
    follow = cmds.getAttr(cloth + ".followWeights")
    weights = cmds.getAttr(pin + ".weights")
    assert cmds.pyrSetFixedVertices(cloth=cloth) == 1
    cmds.currentTime(1)
    assert cmds.pyrBindRest(cloth=cloth, restOnly=True) == 1
    cmds.currentTime(2.75)
    assert cmds.pyrSetFixedVertices(cloth=cloth, clear=True) == 0
    assert cmds.getAttr(cloth + ".followWeights") == follow
    assert cmds.getAttr(pin + ".weights") == weights
    expect_error(lambda: cmds.pyrPickTarget(constraint=pin, target=other))
    expect_error(lambda: cmds.pyrSetWeights(node=left, selectedVertices=True, value=-0.01))
    expect_error(lambda: cmds.pyrSetWeights(node=left, value=1))
    expect_error(lambda: cmds.pyrSetWeights(node=left, allVertices=True, resetTopology=True, value=1))
    cmds.select(left)
    assert cmds.pyrClothForSelection() == cloth
    path = Path(capture("channels"))
    assert cmds.currentTime(q=True) == 2.75 and cmds.ls(selection=True) == [left]
    doc, streams = read(path)
    assert doc["schemaVersion"] == 5 and not doc["physics"]["fixedWorldVertices"]
    channels = doc["physics"]["drives"]
    assert [c["id"] for c in channels] == sorted((uid(left), uid(right), uid(pin), "follow"))
    assert [len(streams[k]) for k in ("weights","indices","strengths","targets")] == [7, 7, 36, 189]
    offset = 0
    for index, c in enumerate(channels):
        kind = c["kind"]
        ids, weights, node = {
            "follow": ([0,2], [0.8,0.8], cloth), "grab": ([0,1], [1,0.45], left),
            "attach": ([2,3], [1,1], right), "pin": ([3], [1], pin)
        }[kind]
        assert streams["indices"][offset:offset+len(ids)] == ids
        close(streams["weights"][offset:offset+len(ids)], weights)
        attr = node + (".followStrength" if kind == "follow" else ".strength")
        for i in range(9):
            t = 1 + i / 4
            close([streams["strengths"][4*i+index]], [cmds.getAttr(attr, time=t)])
            if kind == "follow":
                cmds.currentTime(t)
                points = [cmds.pointPosition(shape + ".vtx[{}]".format(k), world=True) for k in ids]
            else:
                rest = cmds.getAttr(node + ".bindPositions")
                points = []
                for k in ids:
                    p = om.MPoint(rest[k])
                    if kind == "grab":
                        p = p * matrix(hand, 1.5).inverse() * matrix(hand, t)
                    points.append((p.x, p.y, p.z))
            begin = 3 * (i * 7 + offset)
            close(streams["targets"][begin:begin+len(ids)*3], [x * 0.01 for p in points for x in p])
        offset += len(ids)
    digest = doc["inputHash"]
    assert capture() == digest
    verify_mute((left, right, pin), doc, streams)
    left = cmds.rename(left, "Left_Grab")
    hand = cmds.rename(hand, "Left_Hand")
    cloth = cmds.rename(cloth, "Shirt")
    assert capture() == digest
    cmds.pyrSetWeights(node=right, allVertices=True, value=0.2)
    assert cmds.getAttr(left + ".weights") == [1,0.45,0,0]
    assert capture() != digest
    cmds.undo()
    assert capture() == digest
    cmds.setKeyframe(left + ".strength", time=2.25, value=0.8)
    assert capture() != digest
    cmds.undo()
    assert capture() == digest
    for name, change in (
        ("editmute", lambda: cmds.setAttr(left + ".muteStrength", True)),
        ("editmap", lambda: cmds.pyrSetWeights(node=left, allVertices=True, value=1)),
        ("targetmove", lambda: cmds.setAttr(parent + ".translateX", 9)),
        ("changeframe", lambda: cmds.setKeyframe(left + ".strength", time=2, value=0.1)),
        ("missing", lambda: cmds.delete(hand)),
    ):
        cmds.pyrCapture(begin=name, physics=True)
        cmds.pyrCapture(sample=True)
        change()
        expect_error(lambda: cmds.pyrCapture(sample=True))
        assert not (project / "cache/pyrrha" / name / "job.json").exists()
        cmds.undo()
        assert capture() == digest, name
    for extension, file_type in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        file = (project / ("constraints." + extension)).as_posix()
        cmds.setAttr(left + ".muteStrength", True)
        zero = capture()
        assert zero != digest
        cmds.file(rename=file)
        cmds.file(save=True, type=file_type, force=True)
        cmds.file(new=True, force=True)
        cmds.file(file, open=True, force=True)
        assert cmds.listConnections(left + ".targetMatrix") == [hand]
        assert cmds.getAttr(left + ".muteStrength") and capture() == zero
        assert cmds.getAttr(left + ".strength", time=2) == 1.
        cmds.setAttr(left + ".muteStrength", False)
        assert capture() == digest
    for change in (lambda: cmds.setAttr(left + ".boundTopology", "changed", type="string"),
                   lambda: cmds.setAttr(parent + ".scaleX", 0),
                   lambda: cmds.disconnectAttr(cloth + ".message", left + ".cloth"),
                   lambda: cmds.connectAttr(other + ".worldMatrix[0]", left + ".targetMatrix", force=True),
                   lambda: cmds.delete(hand)):
        change()
        expect_error(validate)
        cmds.pyrValidate()
        cmds.undo()
        validate()
    cmds.setAttr(cloth + ".followTopology", "changed", type="string")
    expect_error(validate)
    expect_error(lambda: cmds.pyrSetWeights(node=cloth, allVertices=True, value=0.3))
    cmds.pyrSetWeights(node=cloth, allVertices=True, resetTopology=True, value=0.3)
    validate()
    assert cmds.getAttr(cloth + ".followWeights") == [0.3]*4
    # Geometry edits must invalidate the whole map even with a new rest binding.
    generator = cmds.ls(cmds.listHistory(source), type="polyPlane")[0]
    cmds.polyPlane(generator, edit=True, subdivisionsX=2)
    assert cmds.polyEvaluate(shape, vertex=True) == 6
    expect_error(validate)
    cmds.currentTime(1)
    cmds.pyrBindRest(noFixed=True)
    expect_error(validate)
    expect_error(lambda: cmds.pyrSetWeights(node=right, allVertices=True, value=0))
    cmds.pyrSetWeights(node=cloth, allVertices=True, resetTopology=True, value=0.25)
    expect_error(validate)
    cmds.delete(left, right, pin)
    validate()
    from garments import add_second, shape as output_of
    from pyrrha_physics import scene
    _, second = add_second()
    result = output_of(scene.cache_for(second))
    cmds.select([shape + ".vtx[0]", result + ".vtx[1]"])
    expect_error(lambda: cmds.pyrCreateConstraint(kind="pin", cloth=cloth))
    expect_error(lambda: cmds.pyrSetWeights(node=cloth, selectedVertices=True, value=1))
    assert len(cmds.ls(type="pyrConstraint") or []) == 0
    cmds.select(result + ".vtx[1:2]")
    new = cmds.pyrCreateConstraint(kind="grab", cloth=second)
    cmds.select(new)
    assert cmds.pyrClothForSelection() == second
    cmds.pyrValidate(physics=True, cloth=cloth)
    expect_error(lambda: cmds.pyrValidate(physics=True, cloth=second))


if __name__ == "__main__":
    run(test)
