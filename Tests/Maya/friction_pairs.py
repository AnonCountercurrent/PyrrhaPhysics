"""Use a sliding table to distinguish uniform friction from each contact pair."""
from maya import cmds

from fixture import run
from layer_material import build, positions, compare
import slot_rig


def test(project):
    from pyrrha_physics import layer_capture, solver_options as options
    nodes, table = build()
    lower, upper = nodes
    solver, = cmds.ls(type="pyrSolver")
    slot_rig.animate("Table.tx", [0,10,18,28,40,48], [0,0,1.2,1.2,0,0])
    cmds.currentTime(0)

    def change(node, value, expected):
        options.set_friction(node, table, value)
        report = layer_capture.inspect(*nodes)
        assert [r["friction"] for r in report["contacts"]] == expected
        assert report["fabricFriction"] == .35 and cmds.getAttr(table+".friction") == .35

    def displacement(take):
        data, _ = positions(take, nodes)
        assert min(min(frame[1::3]) for frame in data) > .000999
        return (sum(data[18][-51::3])-sum(data[10][-51::3]))*1000/17

    change(upper, 0., [.35, 0.])
    cmds.undo()
    assert not options.find(upper, table)
    cmds.redo()
    assert options.find(upper, table)
    first = slot_rig.solve(nodes)
    assert displacement(first) > .7
    change(upper, None, [.35,.35])
    change(lower, 0., [0.,.35])
    assert not compare(first, nodes)
    second = slot_rig.solve(nodes[::-1])
    assert abs(displacement(second)) < .3
    assert compare(second, nodes)
    change(upper, .1, [0.,.1])
    cmds.setAttr(upper+".thicknessMm", .6)
    table = cmds.rename(table, "slidingTable")
    options.ribbon_preset(solver)

    def settings():
        return tuple(cmds.getAttr(solver+"."+attr)
                     for attr in ("strictConvergence", "femPreconditioner", "velocityPrediction"))
    assert settings() == (True, 1, 1)
    cmds.undo()
    assert settings() == (False, 0, 2)
    cmds.redo()
    assert settings() == (True, 1, 1)
    strict = slot_rig.solve(nodes)
    for doc, value in ((strict.result.doc, 0.), (strict.result.peer, .1)):
        assert doc["schemaVersion"] == 7 and doc["layers"]["memberSchema"] == 10
        assert doc["physics"]["solver"]["velocityTolerance"] == .00025
        assert doc["physics"]["colliders"][0]["friction"] == value
    assert abs(displacement(strict)) < .3
    assert cmds.pyrAttachLayers("cache/pyrrha/%s/result.json" % strict.jobs[0]) == strict.directory.name
    path = (project/"pairs.mb").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaBinary", force=True)
    cmds.file(path, open=True, force=True)
    assert settings() == (True, 1, 1) and compare(strict, nodes)
    cmds.setAttr(solver+".extendNewtonLimit", True)
    assert compare(strict, nodes)
    cmds.setAttr(solver+".strictConvergence", False)
    assert not compare(strict, nodes)
    extended = slot_rig.solve(nodes)
    for doc in (extended.result.doc, extended.result.peer):
        assert doc["layers"]["memberSchema"] == 6
        assert doc["physics"]["solver"]["newtonLimit"] == 320
        assert doc["physics"]["solver"]["velocityTolerance"] == .005
    assert compare(extended, nodes)
    cmds.setAttr(solver+".extendNewtonLimit", False)
    assert not compare(extended, nodes)
    change(upper, None, [0.,.35])
    cmds.undo()
    assert options.find(upper, table)
    cmds.delete(table)
    cmds.select("Table")
    table = cmds.pyrCreateCollider()
    assert not options.find(upper, table)
    assert [r["friction"] for r in layer_capture.inspect(*nodes)["contacts"]] == [.35,.35]


if __name__ == "__main__":
    run(test)
