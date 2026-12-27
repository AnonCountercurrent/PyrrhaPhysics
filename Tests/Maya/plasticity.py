"""Fold, hold and release a two-triangle panel. Measure angles on the Maya cache."""
import json
import math
import sys

from maya import cmds
from maya.api import OpenMaya as om

from fixture import expect_error, only, output, run, swatch
from garments import add_second, shape
from materials_test import capture
from tasks import wait_for


def material(project):
    from pyrrha_physics import scene
    swatch()
    cloth = cmds.pyrCreateCloth()
    mat = scene.material_for(cloth)
    cmds.currentTime(1)
    cmds.select(output() + ".vtx[0]")
    cmds.pyrBindRest()
    baseline = capture(cloth)
    params = {"bendPlasticity": 6, "bendYieldCurvature": 15, "bendMaxAngle": 50, "bendFlowSeconds": 0.5}
    for key, value in params.items():
        assert not cmds.attributeQuery(key, node=mat, connectable=True)
        if key != "bendPlasticity":
            cmds.setAttr(mat + "." + key, value)
    assert capture(cloth) == baseline
    cmds.setAttr(mat + ".bendPlasticity", 6)
    changed = capture(cloth)
    assert changed != baseline
    for key, value in params.items():
        cmds.setAttr(mat + "." + key, value * 2)
        assert capture(cloth) != changed
        cmds.undo()
    assert capture(cloth) == changed
    for flags in ({"saveAs": "crease"}, {"duplicateMaterial": True}):
        copy = cmds.pyrSetMaterial(cloth=cloth, **flags)
        assert all(cmds.getAttr(copy + "." + k) == v for k, v in params.items())
        assert capture(cloth) == changed
        cmds.undo()
    cmds.pyrCapture(physics=True, compare=True, cloth=cloth)
    cmds.pyrCapture(sample=True)
    cmds.setAttr(mat + ".bendFlowSeconds", 2)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.pyrCapture(abort=True)
    cmds.undo()
    path = (project / "bend.ma").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.file(path, open=True, force=True)
    assert capture(cloth) == changed
    _, other = add_second()
    cmds.currentTime(1)
    cmds.select(shape(scene.cache_for(other)) + ".vtx[0]")
    cmds.pyrBindRest(cloth=other)
    expect_error(lambda: cmds.pyrInspectLayers(cloth, other))
    cmds.pyrSetMaterial(cloth=other, useMaterial=mat)
    cmds.pyrInspectLayers(cloth, other)


def hinge(project, rate, threshold=30, limit=90, steps=4, sign=1, initial=0, duration=0, unfold=False):
    from pyrrha_physics import tasks
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=1, maxTime=61)
    cmds.currentTime(1)
    angle = math.radians(initial)
    points = [(-1, 0, 0), (1, 0, 0), (0, 0, -1), (0, math.sin(angle), math.cos(angle))]
    mesh = om.MFnMesh()
    mesh.create([om.MPoint(*p) for p in points], [3, 3], [0, 1, 2, 1, 0, 3])
    driver = cmds.listRelatives(mesh.fullPathName(), parent=True, fullPath=True)[0]
    guide = cmds.duplicate(driver, name="guide")[0]
    cmds.select(driver)
    cloth = cmds.pyrCreateCloth()
    result = output()
    cmds.select(result + ".vtx[0:2]")
    assert cmds.pyrBindRest() == 3
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".gravityY", 0)
    cmds.setAttr(solver + ".substeps", steps)
    mat = only("pyrMaterial")
    cmds.setAttr(mat + ".bendPlasticity", rate)
    cmds.setAttr(mat + ".bendYieldCurvature", threshold)
    cmds.setAttr(mat + ".bendMaxAngle", limit)
    cmds.setAttr(mat + ".bendFlowSeconds", duration)
    cmds.select(result + ".vtx[3]")
    goal = cmds.pyrCreateConstraint(kind="goal")
    cmds.pyrPickTarget(constraint=goal, target=guide)
    keys = [(1, 0), (10, -sign * 90)]
    if unfold:
        keys += [(17, -sign * 90), (22, 0)]
    for plug, curve in ((guide + ".rotateX", keys), (goal + ".strength", [(1, 1), (30, 1), (31, 0)])):
        for frame, value in curve:
            cmds.setKeyframe(plug, time=frame, value=value, inTangentType="flat", outTangentType="flat")
    cmds.select(cloth)
    task = tasks.instance()
    task.start(physics=True)
    wait_for(task, 180000)
    assert task.phase == "complete", task.message
    path = task.directory / "result.json"
    settings = json.loads(path.read_bytes())["physics"]["material"]
    if rate:
        expected = dict(ratePerSecond=rate, yieldCurvaturePerMetre=threshold, maxAngleDegrees=limit)
        if duration:
            expected["durationSeconds"] = duration
        assert settings["bendPlasticity"] == expected
    else:
        assert "bendPlasticity" not in settings
    cmds.pyrAttachCache(path.relative_to(project).as_posix(), cloth=cloth)
    angles = []
    for frame in range(1, 62):
        cmds.currentTime(frame)
        _, y, z = cmds.pointPosition(result + ".vtx[3]", world=True)
        angles.append(math.degrees(math.atan2(y, z)))
    assert abs(angles[0] - initial) < 0.01 and sign * (angles[14] - initial) > 60
    assert abs(angles[50] - angles[-1]) < 0.1
    print("Bend", rate, threshold, limit, steps, sign, initial, duration, "held/released", angles[14], angles[-1])
    return angles


def solve(project):
    off = hinge(project, 0)
    high = hinge(project, 6, threshold=1000)
    assert abs(off[-1]) < 0.01 and max(abs(a-b) for a, b in zip(off, high)) < 0.001
    held = hinge(project, 6)[-1]
    assert 73 < held < 77 and abs(hinge(project, 6, steps=8)[-1] - held) < 0.5
    for sign, initial in ((1, 0), (-1, 0), (1, 20)):
        value = hinge(project, 6, limit=25, sign=sign, initial=initial)[-1]
        assert abs(value - (initial + sign * 25)) < 0.05
    # The same later unbending motion should relax a still-active crease.
    frozen = hinge(project, 12, duration=0.5, unfold=True)
    flowing = hinge(project, 12, unfold=True)
    assert abs(frozen[29]) < 20 and frozen[-1] > 65 and flowing[-1] < 25


if __name__ == "__main__":
    run(solve if "--gpu" in sys.argv else material)
