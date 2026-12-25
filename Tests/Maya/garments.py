"""Disambiguate equal topology cloths by the graph and the submitted identity."""
from maya import cmds
from fixture import expect_error, height, only, run, swatch
from tasks import wait_for


def shape(cache):
    return cmds.listConnections(cache + ".resultShape", shapes=True, source=True, destination=False)[0]


def add_second():
    other = cmds.polyPlane(name="second", sx=1, sy=1, w=10, h=10)[0]
    cmds.polyTriangulate(other, constructionHistory=True)
    cmds.setAttr(other + ".translateY", 65)
    cmds.select(other)
    return other, cmds.pyrCreateCloth()


def test(project):
    from pyrrha_physics import scene, tasks, menu
    first, source = swatch()
    a = cmds.pyrCreateCloth()
    ca = scene.cache_for(a)
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".substeps", 6)
    cmds.playbackOptions(minTime=-1, maxTime=10)
    second, b = add_second()
    assert only("pyrSolver") == solver
    assert cmds.getAttr(solver + ".endFrame") == 3 and cmds.getAttr(solver + ".substeps") == 6
    cb = scene.cache_for(b)
    assert ca != cb
    sa, sb = shape(ca), shape(cb)
    assert cmds.pyrValidate(cloth=a)[3] == cmds.pyrValidate(cloth=b)[3]
    cmds.select(clear=True)
    expect_error(cmds.pyrValidate)
    expect_error(lambda: cmds.pyrValidate(cloth=solver))
    for garment, nodes in ((a, (a, ca, first, source, sa)), (b, (b, cb, second, sb))):
        for node in nodes:
            cmds.select(node)
            assert cmds.pyrClothForSelection() == garment, node
            assert cmds.pyrValidate()[7] == garment
    cmds.select([first, second])
    assert not cmds.pyrClothForSelection()
    expect_error(cmds.pyrValidate)
    cmds.currentTime(1)
    cmds.select([sa + ".vtx[1]", sb + ".vtx[2]"])
    expect_error(lambda: cmds.pyrBindRest(cloth=a))
    cmds.select(sa + ".vtx[0]")
    expect_error(lambda: cmds.pyrBindRest(cloth=b))
    assert cmds.pyrBindRest(cloth=a) == 1
    cmds.select(sb + ".vtx[2:3]")
    assert cmds.pyrBindRest() == 2
    expect_error(lambda: cmds.pyrSetFixedVertices(cloth=a))
    assert cmds.pyrBindRest(cloth=a, restOnly=True) == 1
    assert cmds.pyrSetFixedVertices(cloth=b, clear=True) == 0
    assert cmds.pyrSetFixedVertices(cloth=b) == 2
    assert cmds.getAttr(a + ".fixedVertices") == [0]
    assert cmds.getAttr(b + ".fixedVertices") == [2, 3]
    menu.select_related("Cache")
    assert cmds.ls(selection=True) == [cb]
    controller = tasks.instance()
    scene.choose(a)
    assert scene.current() == a
    assert scene.validate(physics=True)["cloth"] == a

    def change_target():
        if controller.phase == "starting":
            scene.choose(b)
            cmds.select(second)

    controller.changed.connect(change_target)
    controller.start()
    wait_for(controller)
    controller.changed.disconnect(change_target)
    assert controller.phase == "complete", controller.message
    assert controller.target == a and scene.current() == b
    pa = "cache/pyrrha/{}/result.json".format(controller.directory.name)
    expect_error(lambda: cmds.pyrAttachCache(pa, cloth=b))
    assert not cmds.getAttr(cb + ".enabled")
    cmds.pyrAttachCache(pa, cloth=a)
    assert abs(height(sa, 2) - 24) < 1e-4
    assert abs(height(sb, 2) - 65) < 1e-4
    controller.start()
    wait_for(controller)
    assert controller.phase == "complete", controller.message
    pb = "cache/pyrrha/{}/result.json".format(controller.directory.name)
    assert pa != pb
    cmds.pyrAttachCache(pb, cloth=b)
    cmds.undo()
    assert cmds.getAttr(ca + ".enabled") and not cmds.getAttr(cb + ".enabled")
    cmds.redo()
    expect_error(lambda: cmds.pyrAttachCache(pb, cloth=a))
    assert cmds.getAttr(ca + ".manifestPath") == pa
    b = cmds.rename(b, "renamedSecond")
    assert scene.current() == b
    cmds.rename(first, "firstGarment", ignoreShape=True)
    for mode in ("off", "parallel"):
        cmds.evaluationManager(mode=mode)
        assert abs(height(sa, 2) - 24) < 1e-4
        assert abs(height(sb, 2) - 66) < 1e-4
    for suffix, kind in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("garments." + suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind, force=True)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert abs(height(sa, 2) - 24) < 1e-4
        assert abs(height(sb, 2) - 66) < 1e-4
        assert cmds.getAttr(ca + ".manifestPath") == pa
        assert cmds.getAttr(cb + ".manifestPath") == pb
    cmds.createNode("pyrSolver")
    expect_error(lambda: cmds.pyrValidate(cloth=a))


if __name__ == "__main__":
    run(test)
