"""Check independent animated goals, sparse sampling and additive response on CUDA."""
import csv
from pathlib import Path
import sys

from maya import cmds
from colliders import capture
from constraints import close, key, read, uid, verify_mute
from fixture import expect_error, height, only, output, run
from physical import grid
from tasks import wait_for


def panel(end):
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(minTime=1, maxTime=end)
    cmds.currentTime(1)
    driver = grid(4, 4, "cloth")
    cloth = cmds.pyrCreateCloth()
    cmds.pyrBindRest(noFixed=True)
    return driver, cloth, output()


def create(shape, vertices):
    cmds.select(shape + ".vtx[{}]".format(vertices))
    return cmds.pyrCreateConstraint(kind="goal")


def samples(project):
    from pyrrha_physics import scene
    driver, cloth, shape = panel(3)
    a = create(shape, "0:3")
    b = create(shape, "3:4")
    assert cmds.getAttr(a + ".constraintType", asString=True) == "Goal"
    assert cmds.getAttr(a + ".strength") == 1
    bad = grid(3, 5, "other")
    for target in (driver, shape, bad, cmds.spaceLocator()[0]):
        expect_error(lambda: cmds.pyrPickTarget(constraint=a, target=target))
    first = grid(4, 4, "first")
    parent = cmds.group(first, name="animated")
    second = grid(4, 4, "second")
    cmds.pyrPickTarget(constraint=a, target=first)
    expect_error(lambda: cmds.pyrValidate(physics=True))
    cmds.pyrPickTarget(constraint=b, target=second)
    cmds.undo()
    assert not scene.target_for(b)
    cmds.redo()
    assert scene.target_for(b) == "|second"
    cmds.pyrPickTarget(constraint=b, target=first)
    assert scene.target_for(b) == "|animated|first"
    # Both channels must see the same animated vertex at their shared boundary.
    key(parent + ".rotateX", [(1, 0), (1.5, 18), (3, 0)])
    _, shared = read(Path(capture("same_mesh")))
    for step in range(9):
        i = step * 18 + (9 if uid(a) < uid(b) else 0)
        j = step * 18 + (12 if uid(a) < uid(b) else 15)
        assert shared["targets"][i:i+3] == shared["targets"][j:j+3]
    cmds.pyrPickTarget(constraint=b, target=second)
    assert scene.target_for(b) == "|second"
    assert not cmds.getAttr(b + ".bindPositions")
    first_shape = cmds.listRelatives(first, shapes=True, fullPath=True)[0]
    key(first_shape + ".pnts[2].pnty", [(1, 0), (2, 1), (3, 0)])
    key(second + ".translateY", [(1, 0), (2, -2), (3, 0)])
    key(a + ".strength", [(1, 0), (2, 0.5), (3, 1)])
    key(b + ".strength", [(1, 1), (2, 0.75), (3, 0)])
    cmds.select(shape + ".vtx[3]")
    cmds.pyrSetWeights(node=b, selectedVertices=True, value=0.25)
    doc, streams = read(Path(capture("goal_samples")))
    channels = doc["physics"]["drives"]
    assert [v["kind"] for v in channels] == ["goal", "goal"]
    offset = 0
    for column, channel in enumerate(channels):
        target, node, ids, weights = {uid(a): (first, a, [0, 1, 2, 3], [1]*4),
                                      uid(b): (second, b, [3, 4], [0.25, 1])}[channel["id"]]
        assert streams["indices"][offset:offset+len(ids)] == ids
        close(streams["weights"][offset:offset+len(ids)], weights)
        for i in range(9):
            cmds.currentTime(1 + i / 4)
            expected = [v * 0.01 for k in ids
                        for v in cmds.pointPosition(target + ".vtx[{}]".format(k), world=True)]
            start = 3 * (i*6 + offset)
            close(streams["targets"][start:start+len(expected)], expected, 1e-6)
            close([streams["strengths"][2*i+column]], [cmds.getAttr(node + ".strength")])
        offset += len(ids)
    verify_mute((a, b), doc, streams)
    for ext, mode in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("goals." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=mode, force=True)
        cmds.file(path, open=True, force=True)
        assert capture() == doc["inputHash"]
    cmds.pyrCapture(physics=True, compare=True)
    cmds.pyrCapture(sample=True)
    cmds.setAttr(first + ".translateZ", 1.0)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.pyrCapture(abort=True)
    cmds.undo()
    cmds.polyNormal(second, normalMode=0, constructionHistory=False)
    expect_error(lambda: cmds.pyrValidate(physics=True))


def pose_target(project, cloth, shape, directory):
    from pyrrha_physics import goal_pose, scene

    def rejected(fn):
        try:
            fn()
        except (ValueError, RuntimeError):
            return
        raise AssertionError("Accepted invalid Goal source")

    cmds.currentTime(11)
    cache = scene.cache_for(cloth)
    positions = directory / "output" / "positions.bin"
    saved = positions.read_bytes()
    original = [cmds.pointPosition(shape+".vtx[{}]".format(v), world=True) for v in range(16)]
    node = create(shape, "5:6")
    ref = cmds.spaceLocator(name="Reference")[0]
    key(ref+".translateY", [(1, 1), (11, 1), (17, 4)])
    key(ref+".rotateY", [(1, 15), (11, 15), (17, 25)])
    stamp = goal_pose.source(node)
    assert stamp["count"] == 2 and stamp["frame"] == 11 and stamp["job"] == directory.name
    cmds.currentTime(11.5)
    rejected(lambda: goal_pose.source(node))
    cmds.currentTime(12)
    rejected(lambda: goal_pose.create(node, ref, 15, expected=stamp))
    cmds.currentTime(11)
    cmds.setAttr(ref+".scaleX", 2)
    rejected(lambda: goal_pose.create(node, ref))
    cmds.setAttr(ref+".scaleX", 1)
    rejected(lambda: goal_pose.create(node, ref, 11))
    rejected(lambda: goal_pose.create(node, ref, 21))
    cmds.setAttr(node+".targetMatrix", lock=True)
    rejected(lambda: goal_pose.create(node, ref))
    cmds.setAttr(node+".targetMatrix", lock=False)
    cmds.setAttr(cache+".enabled", False)
    rejected(lambda: goal_pose.create(node, ref))
    cmds.setAttr(cache+".enabled", True)
    assert not cmds.ls("PyrrhaGoalPose*") and not scene.target_for(node)
    key(node+".strength", [(1,0), (11,.4)])
    rejected(lambda: goal_pose.create(node, ref, 15))
    # A world-space target can use an existing animation unchanged.
    world = goal_pose.create(node)
    assert cmds.keyframe(node+".strength", q=True, valueChange=True) == [0., .4]
    assert world.count("|") == 1 and not cmds.getAttr(world+".visibility")
    close(cmds.pointPosition(world+".vtx[5]", world=True), original[5])
    cmds.undo()
    assert not cmds.objExists(world) and not scene.target_for(node)
    cmds.undo()
    cmds.undo()
    assert not cmds.connectionInfo(node+".strength", isDestination=True)
    target = goal_pose.create(node, ref, 15, .75, stamp)
    assert target.startswith("|Reference|") and scene.target_for(node) == target
    assert cmds.keyframe(node+".strength", q=True, timeChange=True) == [11., 15.]
    rejected(lambda: goal_pose.create(node, ref))
    cmds.undo()
    assert not cmds.objExists(target) and not scene.target_for(node)
    assert not cmds.connectionInfo(node+".strength", isDestination=True)
    cmds.redo()
    assert scene.target_for(node) == target and cmds.getAttr(cache+".outStatus") == "cache"
    for v, point in enumerate(original):
        close(cmds.pointPosition(target+".vtx[{}]".format(v), world=True), point)
    mesh, = cmds.listRelatives(target, shapes=True, fullPath=True)
    assert not cmds.connectionInfo(mesh+".inMesh", isDestination=True)
    cmds.move(0., .1, 0., mesh+".vtx[5]", relative=True, worldSpace=True)
    close(cmds.pointPosition(shape+".vtx[5]", world=True), original[5])
    revised = cmds.pointPosition(target+".vtx[5]", world=True)
    assert abs(revised[1]-original[5][1]-.1) < .0001, (revised, original[5])
    cmds.select(cloth)
    cmds.pyrCapture(begin="pose", physics=True, cloth=cloth)
    for _ in range(77):
        cmds.pyrCapture(sample=True)
    job, streams = read(Path(cmds.pyrCapture(finish=True)))
    channels = job["physics"]["drives"]
    index, = (k for k,c in enumerate(channels) if c["id"]==uid(node))
    offset = sum(c["pointCount"] for c in channels[:index])
    assert streams["indices"][offset:offset+2] == [5,6]
    for step in range(77):
        frame = 1+step/4.
        cmds.currentTime(frame)
        begin = 3*(len(streams["indices"])*step + offset)
        expected = [.01*x for v in (5,6) for x in cmds.pointPosition(
            target+".vtx[{}]".format(v), world=True)]
        close(streams["targets"][begin:begin+6], expected, 1e-6)
        value = min(1., max(0., (frame-11)/4.))*.75
        close([streams["strengths"][len(channels)*step+index]], [value])
    path = (project / "CapturedGoal.mb").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaBinary", force=True)
    cmds.file(path, open=True, force=True)
    assert scene.target_for(node) == target and cmds.getAttr(cache+".outStatus") == "cache"
    cmds.pyrCapture(physics=True, compare=True, cloth=cloth)
    for _ in range(77):
        cmds.pyrCapture(sample=True)
    assert cmds.pyrCapture(finish=True) == job["inputHash"]
    assert saved == positions.read_bytes()


def solve(project):
    from pyrrha_physics import tasks
    driver, cloth, shape = panel(20)
    for name, distance, level in (("up", 2, 0.25), ("down", -2, 0.75)):
        target = grid(4, 4, name)
        node = create(shape, "0:15")
        cmds.pyrPickTarget(constraint=node, target=target)
        key(target + ".translateY", [(1, 0), (5, distance)])
        key(node + ".strength", [(1, level), (12, level), (13, 0)])
    cmds.select(driver)
    task = tasks.instance()
    task.start(physics=True)
    wait_for(task, 180000)
    assert task.phase == "complete", task.message
    with (task.directory / "drives.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2 * 76 and all(r["kind"] == "goal" for r in rows)
    assert all(int(r["active"]) == 0 for r in rows if int(r["step"]) >= 48)
    cmds.pyrAttachCache((task.directory / "result.json").relative_to(project).as_posix())
    # The targets are at 32 and 28 cm. Their weighted mean is 29 cm.
    held = [height(shape, 11, i) for i in range(16)]
    assert max(abs(y - 29) for y in held) < 0.02, held
    released = height(shape, 20, 0)
    assert released < 10, released
    print("Goal heights (cm)", min(held), max(held), released)
    pose_target(project, cloth, shape, task.directory)


if __name__ == "__main__":
    run(solve if "--gpu" in sys.argv else samples)
