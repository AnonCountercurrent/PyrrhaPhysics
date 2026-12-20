from maya import cmds
from fixture import expect_error, height, only, output, run, swatch


def invalid_selection():
    cmds.file(new=True, force=True)
    expect_error(cmds.pyrCreateCloth)
    mesh = cmds.polyPlane(sx=1, sy=1)[0]
    expect_error(cmds.pyrCreateCloth)
    cmds.polyTriangulate(mesh)
    cmds.select(mesh + ".vtx[0]")
    expect_error(cmds.pyrCreateCloth)
    cmds.instance(mesh)
    cmds.select(mesh)
    expect_error(cmds.pyrCreateCloth)
    assert not cmds.ls(type="pyrSolver")


def verify(source, cloth):
    solver = only("pyrSolver")
    cache = only("pyrCache")
    result = output()
    assert cmds.getAttr(solver + ".startFrame") == 1
    assert cmds.getAttr(solver + ".endFrame") == 3
    assert cmds.isConnected(solver + ".message", cloth + ".solver")
    assert cmds.isConnected(source + ".outMesh", cloth + ".inMesh")
    assert cmds.isConnected(cloth + ".message", cache + ".cloth")
    assert cmds.isConnected(source + ".outMesh", cache + ".inMesh")
    assert cmds.getAttr(source + ".intermediateObject")
    assert cmds.listConnections(result, type="shadingEngine")
    assert cmds.getAttr(cache + ".outStatus") == "input"
    for frame, value in [(3, 30), (1, 10), (2, 23)]:
        assert abs(height(result, frame) - value) < 1e-5
    for target in (result, source, cmds.listRelatives(source, parent=True)[0]):
        cmds.select(target)
        assert cmds.pyrCreateCloth() == cloth
        assert only("pyrCloth") == cloth


def test(project):
    invalid_selection()
    transform, source = swatch()
    group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="sampleSG")
    cmds.sets(source + ".f[0]", edit=True, forceElement=group)
    cmds.select(transform)
    cmds.pyrCreateCloth()
    assert cmds.pyrCreateCloth() == only("pyrCloth")
    assert cmds.sets(output() + ".f[0]", isMember=group)
    assert not cmds.sets(output() + ".f[1]", isMember=group)
    cmds.undo()
    assert cmds.sets(source + ".f[0]", isMember=group)
    transform, source = swatch()
    cmds.undoInfo(state=True)
    cloth = cmds.pyrCreateCloth()
    assert only("pyrCloth") == cloth
    cmds.undo()
    assert not cmds.ls(type="pyrCloth")
    assert not cmds.ls(type="pyrCache")
    assert not cmds.ls(type="pyrSolver")
    assert not cmds.getAttr(source + ".intermediateObject")
    assert cmds.listRelatives(transform, shapes=True, noIntermediate=True) == [source]
    cmds.redo()
    verify(source, cloth)
    cloth = cmds.rename(cloth, "renamedCloth")
    cmds.rename(transform, "renamedShirt", ignoreShape=True)
    source = cmds.rename(source, "animatedMesh")
    verify(source, cloth)
    for suffix, kind in [("ma", "mayaAscii"), ("mb", "mayaBinary")]:
        path = (project / ("sample." + suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        verify(source, cloth)
    swatch()
    cmds.playbackOptions(minTime=-10, maxTime=-3)
    cmds.pyrCreateCloth()
    assert cmds.getAttr(only("pyrSolver") + ".startFrame") == -10
    assert cmds.getAttr(only("pyrSolver") + ".endFrame") == -3
    # Maya expands a one-frame playback range. Solver attributes permit it.
    cmds.setAttr(only("pyrSolver") + ".startFrame", -3)
    assert cmds.getAttr(only("pyrSolver") + ".startFrame") == -3
    assert cmds.getAttr(only("pyrSolver") + ".endFrame") == -3
    other = cmds.polyPlane()[0]
    cmds.polyTriangulate(other)
    cmds.select(other)
    second = cmds.pyrCreateCloth()
    assert len(cmds.ls(type="pyrCloth")) == 2
    assert cmds.getAttr(only("pyrSolver") + ".endFrame") == -3
    assert cmds.pyrClothForSelection() == second
    cmds.undo()
    only("pyrCloth")


if __name__ == "__main__":
    run(test)
