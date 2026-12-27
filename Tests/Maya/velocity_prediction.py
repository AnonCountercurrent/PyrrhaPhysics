"""Velocity prediction follows the participating cloth, not the scene or GPU padding."""
import json
from pathlib import Path

from maya import cmds

from fixture import only, run
from physical import grid


def garment(name, width, depth, height):
    grid(width, depth, name, height)
    cloth = cmds.pyrCreateCloth()
    cmds.pyrBindRest(noFixed=True, cloth=cloth)
    cmds.pyrSetWeights(node=cloth, allVertices=True, value=1.)
    cmds.setAttr(cloth + ".followStrength", 0.35)
    return cloth


def capture(first, second=None, name=None):
    flags = dict(physics=True, cloth=first)
    if second:
        flags["peer"] = second
    if name:
        flags["begin"] = name
        if second:
            flags["peerJob"] = name + "-peer"
    else:
        flags["compare"] = True
    cmds.pyrCapture(**flags)
    assert cmds.pyrCapture(sample=True) == 1
    assert cmds.pyrCapture(sample=True) == 2
    result = cmds.pyrCapture(finish=True)
    items = list(result) if second else [result]
    if name:
        return [json.loads(Path(item).read_bytes()) for item in items]
    return items


def test(project):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=1, maxTime=2)
    cmds.currentTime(1)
    below = garment("below", 151, 217, 20)  # 32,767
    large = garment("large", 128, 256, 40)  # 32,768
    grid(2, 2, "body", 0)
    cmds.pyrCreateCollider()
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".substeps", 1)
    mode = solver + ".velocityPrediction"
    assert cmds.getAttr(mode) == 2
    for cloth, enabled in ((below, False), (large, True)):
        info = cmds.pyrValidate(cloth=cloth, physics=True, resolution=True)
        assert json.loads(info[-1]).get("velocityPrediction", False) is enabled
        doc, = capture(cloth, name="auto-" + cloth)
        settings = doc["physics"]["solver"]
        assert ("velocityPrediction" in settings) == enabled
        assert settings.get("velocityPrediction", False) is enabled
        cmds.setAttr(mode, int(enabled))
        assert capture(cloth) == [doc["inputHash"]]
        cmds.setAttr(mode, int(not enabled))
        assert capture(cloth) != [doc["inputHash"]]
        cmds.setAttr(mode, 2)
        assert capture(cloth) == [doc["inputHash"]]

    # The disabled override must survive saving even though it is omitted from jobs.
    cmds.setAttr(mode, 0)
    for ext, kind in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("disabled." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind, force=True)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert cmds.getAttr(mode) == 0
        assert "velocityPrediction" not in capture(large, name="off-" + ext)[0]["physics"]["solver"]

    # Two sub-threshold layers cross the boundary together. Both manifests and
    # the second, read-only pass must resolve the same value, in either order.
    left = garment("left", 128, 128, 60)
    right = garment("right", 128, 128, 80)
    cmds.setAttr(mode, 2)
    cmds.setAttr(solver + ".femPreconditioner", 1)
    assert "velocityPrediction" not in capture(left, name="single")[0]["physics"]["solver"]
    assert json.loads(cmds.pyrInspectLayers(left, right))["velocityPrediction"] is True
    docs = capture(left, right, "pair")
    assert all(d["physics"]["solver"]["velocityPrediction"] is True for d in docs)
    hashes = [d["inputHash"] for d in docs]
    assert capture(right, left) == hashes[::-1]
    cmds.setAttr(mode, 1)
    assert capture(left, right) == hashes
    cmds.setAttr(mode, 0)
    assert "velocityPrediction" not in json.loads(cmds.pyrInspectLayers(left, right))
    assert all(a != b for a, b in zip(capture(left, right), hashes))


if __name__ == "__main__":
    run(test)
