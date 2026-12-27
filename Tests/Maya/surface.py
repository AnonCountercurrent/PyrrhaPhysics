"""Independent deforming surface anchors and finite-radius sliding on Maya and CUDA."""
import csv
import math
from pathlib import Path
import sys

from maya import cmds
from maya.api import OpenMaya as om

from colliders import capture
from constraints import close, key, read, verify_mute
from fixture import expect_error, only, output, run
from physical import grid
from tasks import wait_for


def setup(end):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=1, maxTime=end)
    cmds.currentTime(1)
    driver = grid(4, 4, "Panel")
    cloth = cmds.pyrCreateCloth()
    cmds.pyrBindRest(noFixed=True)
    cmds.setAttr(only("pyrSolver") + ".gravityY", 0)
    return driver, cloth, output()


def surface(name):
    node = grid(2, 2, name, height_cm=29, spacing_cm=24)
    cmds.setAttr(node + ".translateX", -3)
    cmds.setAttr(node + ".translateZ", -4)
    return node


def attach(shape, vertices):
    cmds.select(shape + ".vtx[{}]".format(vertices))
    return cmds.pyrCreateConstraint(kind="surface")


def samples(project):
    from pyrrha_physics import scene
    driver, cloth, shape = setup(3)
    node = attach(shape, "0:2")
    assert cmds.getAttr(node + ".constraintType", asString=True) == "Surface"
    expect_error(lambda: cmds.pyrValidate(physics=True))
    for invalid in (driver, shape, cmds.spaceLocator()[0], cmds.polyPlane(sx=1, sy=1)[0]):
        expect_error(lambda: cmds.pyrPickTarget(constraint=node, target=invalid))
    target = surface("Sleeve")
    parent = cmds.group(target, name="Arm")
    deform = cmds.listRelatives(target, shapes=True, fullPath=True)[0]
    key(deform + ".pnts[1].pnty", [(1, 0), (1.75, 3), (3, -2)])
    key(parent + ".rotateZ", [(1, 0), (2, 20), (3, -5)])
    key(parent + ".translateY", [(1, 0), (3, 1)])
    key(node + ".strength", [(1, 0), (2, 0.5), (3, 1)])
    # Picking after the mesh has deformed must use the original binding frame.
    cmds.currentTime(2)
    cmds.pyrPickTarget(constraint=node, target=target)
    assert cmds.currentTime(q=True) == 2
    original = cmds.getAttr(node + ".surfaceChecksum")
    cmds.undo()
    assert not scene.target_for(node)
    cmds.redo()
    assert scene.target_for(node) == "|Arm|Sleeve"
    alternative = surface("other")
    cmds.pyrPickTarget(constraint=node, target=alternative)
    assert scene.target_for(node) == "|other"
    cmds.undo()
    assert scene.target_for(node) == "|Arm|Sleeve"
    cmds.select(shape + ".vtx[3]")
    cmds.pyrSetWeights(node=node, value=0.25, selectedVertices=True)
    cmds.setAttr(node + ".surfaceOffsetMm", 2)
    fixed, points = read(Path(capture("anchor")))
    assert "slideNormals" not in points and "slideRadiusMetres" not in fixed["physics"]["drives"][0]
    cmds.setAttr(node + ".slideRadiusMm", 10)
    doc, data = read(Path(capture("sliding")))
    assert doc["inputHash"] != fixed["inputHash"]
    assert data["targets"] == points["targets"] and data["indices"] == [0, 1, 2, 3]
    assert data["weights"] == [1, 1, 1, 0.25]
    channel, = doc["physics"]["drives"]
    assert channel["kind"] == "surface" and channel["slideRadiusMetres"] == 0.01
    assert doc["driveStreams"]["slideNormals"]["shape"] == [9, 4, 3]
    for step in range(9):
        cmds.currentTime(1 + step/4)
        a, b, c = (om.MVector(cmds.pointPosition(target + ".vtx[{}]".format(i), world=True))
                   for i in (0, 2, 1))
        normal = ((b-a) ^ (c-a)).normal()
        for vertex in range(4):
            # The closest triangle and barycentrics stay fixed. The original
            # 1 cm gap plus the extra 2 mm follow the moving normal.
            expected = a + (b-a) * (4/24) + (c-a) * ((3+2*vertex)/24) + 1.2 * normal
            start = (4*step + vertex)*3
            close(data["targets"][start:start+3], list(0.01*expected), 2e-6)
            close(data["slideNormals"][start:start+3], list(normal), 2e-6)
    verify_mute((node,), doc, data)
    for ext, mode in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("surface." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=mode, force=True)
        cmds.file(path, open=True, force=True)
        assert cmds.getAttr(node + ".surfaceChecksum") == original
        assert capture() == doc["inputHash"]
    cmds.pyrCapture(physics=True, compare=True)
    cmds.pyrCapture(sample=True)
    cmds.setAttr(node + ".slideRadiusMm", 5)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.pyrCapture(abort=True)
    cmds.undo()
    cmds.setAttr(node + ".surfaceChecksum", "invalid", type="string")
    expect_error(lambda: cmds.pyrValidate(physics=True))
    cmds.undo()
    cmds.polyNormal(target, normalMode=0, constructionHistory=False)
    expect_error(lambda: cmds.pyrValidate(physics=True))


    # Sample two sparse channels sharing one mesh, then expand both maps
    # enough to use the full mesh path. Identical points must match exactly.
    _, cloth, shape = setup(3)
    large = grid(16, 16, "Large", height_cm=29)
    key(large + ".rotateY", [(1, 0), (3, 36)])
    key(large + ".translateY", [(1, 0), (3, 4)])
    nodes = [attach(shape, "0"), attach(shape, "0")]
    for node in nodes:
        cmds.pyrPickTarget(constraint=node, target=large)
        cmds.setAttr(node + ".slideRadiusMm", 5)
    _, thin = read(Path(capture("thin")))
    for node in nodes:
        cmds.pyrSetWeights(node=node, allVertices=True, value=1)
    _, dense = read(Path(capture("dense")))
    for stream in ("targets", "slideNormals"):
        for j in range(18):
            assert thin[stream][3*j:3*j+3] == dense[stream][48*j:48*j+3]


def pull(project, radius, overlap=1, strength=0.05, substeps=4):
    from pyrrha_physics import tasks
    _, cloth, shape = setup(25)
    cmds.setAttr(only("pyrSolver") + ".substeps", substeps)
    target = surface("Guide")
    for _ in range(overlap):
        node = attach(shape, "0:15")
        cmds.pyrPickTarget(constraint=node, target=target)
        cmds.setAttr(node + ".slideRadiusMm", radius)
    if strength:
        driver = grid(4, 4, "Pull")
        cmds.select(shape + ".vtx[0:15]")
        goal = cmds.pyrCreateConstraint(kind="goal")
        cmds.pyrPickTarget(constraint=goal, target=driver)
        cmds.setAttr(goal + ".strength", strength)
        key(driver + ".translateX", [(1, 0), (5, 0.6), (10, 0.6), (15, 3)])
    key(target + ".translateY", [(1, 0), (10, 0), (15, 1.5)])
    cmds.select(cloth)
    ctl = tasks.instance()
    ctl.start(physics=True)
    wait_for(ctl, 180000)
    assert ctl.phase == "complete", ctl.message
    cmds.pyrAttachCache((ctl.directory / "result.json").relative_to(project).as_posix(), cloth=cloth)
    with (ctl.directory / "drives.csv").open(newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["kind"] == "surface"]
    assert len(rows) == substeps*24*overlap
    for frame, pull_mm, lift in ((10, 6 if strength else 0, 0), (25, 30 if strength else 0, 15)):
        cmds.currentTime(frame)
        x = min(pull_mm, radius) + max(0, pull_mm-radius)*strength/(strength+overlap)
        y = lift*overlap/(strength+overlap)
        error = math.hypot(max(0, x-radius), y-lift)
        for i in range(16):
            pos = cmds.pointPosition(shape + ".vtx[{}]".format(i), world=True)
            close([v*10 for v in pos], [20*(i%4)+x, 300+y, 20*(i//4)], 0.03)
        for r in rows:
            if int(r["step"]) == (frame-1)*substeps:
                assert abs(float(r["max_error_m"])*1000-error) < 0.03, r
        print("Radius, disks, frame, expected x/y, observed (mm)", radius, overlap, frame,
              x, y, 10*pos[0]-60, 10*pos[1]-300)


def solve(project):
    pull(project, 0)
    pull(project, 10)
    pull(project, 10, overlap=2)
    pull(project, 10, strength=0)
    pull(project, 10, substeps=8)


if __name__ == "__main__":
    run(solve if "--gpu" in sys.argv else samples)
