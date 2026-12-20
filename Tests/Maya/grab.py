"""Maya-to-CUDA equivalence for follow, attach and release without hard world pins."""
import csv

from maya import cmds
from constraints import key
from fixture import height, output, run
from physical import grid
from tasks import wait_for


def channel_setup():
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=0, maxTime=23)
    cmds.currentTime(0)
    mesh = grid(width=7, depth=7)
    cloth = cmds.pyrCreateCloth()
    assert cmds.pyrBindRest(noFixed=True) == 0
    shape = output()
    cmds.select(shape + ".vtx[0:6]")
    cmds.pyrSetWeights(node=cloth, selectedVertices=True, value=1)
    controls = [mesh]
    curves = [cloth + ".followStrength"]
    for vtx, kind in (("7:27", "attach"), ("28:48", "grab")):
        cmds.select(shape + ".vtx[{}]".format(vtx))
        node = cmds.pyrCreateConstraint(kind=kind)
        ctrl = cmds.spaceLocator(name=kind + "_target")[0]
        cmds.pyrPickTarget(constraint=node, target=ctrl)
        controls.append(ctrl)
        curves.append(node + ".strength")
    for target in controls:
        key(target + ".translateY", [(0, 0), (4.5, 0), (9, 12)])
    for attr in curves:
        key(attr, [(0, 0), (1.5, 0), (3, 1), (13.5, 1), (15, 0)])
    # Maya can replace a previous key's tangents while adding the next key.
    for attr in curves + [target + ".translateY" for target in controls]:
        cmds.keyTangent(attr, edit=True, lock=False)
        cmds.keyTangent(attr, edit=True, inTangentType="linear", outTangentType="linear")
    cmds.currentTime(7)
    return mesh, shape, cloth, curves


def test(project):
    from pyrrha_physics import tasks, scene
    mesh, shape, cloth, curves = channel_setup()
    cmds.select(mesh)
    controller = tasks.instance()
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    assert cmds.currentTime(q=True) == 7 and cmds.ls(sl=True) == [mesh]
    folder = controller.directory
    doc = scene.result_summary(folder / "result.json", cmds.ls(cloth, uuid=True)[0])
    assert doc["schemaVersion"] == 5
    assert len(doc["physics"]["drives"]) == 3 and not doc["physics"]["fixedWorldVertices"]
    with (folder / "drives.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 92 * 3
    for row in rows:
        i = int(row["step"])
        if i in (9, 57):
            assert abs(float(row["strength"]) - 0.5) < 1e-5
        if i >= 60:
            assert int(row["active"]) == 0
    original = (folder / "result.json").relative_to(project).as_posix()
    cmds.pyrAttachCache(original)
    for index in (0, 14, 37):
        assert abs(height(shape, 12, index) - 41.99894) < 0.002
        assert abs(height(shape, 23, index) - 3.67554) < 0.02
    # Creating a constraint while watching a previous solve must bind the displayed pose.
    cmds.select(shape + ".vtx[37]")
    pin = cmds.pyrCreateConstraint(kind="pin")
    saved = cmds.getAttr(pin + ".bindPositions")
    assert abs(saved[37][1] - 3.67554) < 0.02 and abs(saved[37][1] - 42) > 30
    cmds.undo()
    assert not cmds.objExists(pin)
    for ext, kind in (("ma","mayaAscii"), ("mb","mayaBinary")):
        path = (project / ("grab." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind, force=True)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert abs(height(shape, 23, 37) - 3.67554) < 0.02
        controller.start(compare=True, physics=True)
        wait_for(controller)
        assert controller.phase == "checked" and controller.fingerprint == doc["inputHash"], controller.message
    for attr in curves:
        cmds.keyframe(attr, edit=True, relative=True, time=(13.5, 15), timeChange=2)
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    newer = controller.directory
    assert (folder / "input/driveWeights.bin").read_bytes() == (newer / "input/driveWeights.bin").read_bytes()
    assert (folder / "input/targets.bin").read_bytes() == (newer / "input/targets.bin").read_bytes()
    assert (folder / "input/strengths.bin").read_bytes() != (newer / "input/strengths.bin").read_bytes()
    previous_y = height(shape, 23, 37)
    cmds.pyrAttachCache((newer / "result.json").relative_to(project).as_posix())
    delayed_y = height(shape, 23, 37)
    assert delayed_y > previous_y + 10
    print("Release frame 15 vs 17, Y at 23 (cm)", previous_y, delayed_y)
    cmds.pyrAttachCache(original)
    assert abs(height(shape, 23, 37) - previous_y) < 1e-5


if __name__ == "__main__":
    run(test)
