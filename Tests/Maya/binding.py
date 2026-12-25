"""Check binding, scene persistence, units, invalidation and physical snapshot hashes."""
import json
import math
from pathlib import Path

from maya import cmds
from fixture import expect_error, only, output, run, swatch


def capture(name=None):
    arguments = {"begin": name} if name else {"compare": True}
    cmds.pyrCapture(physics=True, **arguments)
    for i in range(3):
        assert cmds.pyrCapture(sample=True) == i + 1
    return cmds.pyrCapture(finish=True)


def independent_edits(project):
    swatch()
    cloth = cmds.pyrCreateCloth()
    shape = output()
    bind = lambda: cmds.pyrBindRest(cloth=cloth, restOnly=True)
    pins = lambda: cmds.getAttr(cloth + ".fixedVertices") or []
    rest = lambda: (cmds.getAttr(cloth + ".restFrame"), cmds.getAttr(cloth + ".restTopology"))
    cmds.select(shape + ".vtx[0]")
    expect_error(bind)  # not at the start frame
    expect_error(cmds.pyrSetFixedVertices)
    cmds.currentTime(1)
    expect_error(lambda: cmds.pyrBindRest(restOnly=True, noFixed=True))
    assert bind() == 1 and not pins() and cmds.getAttr(cloth + ".noFixed")
    initial = rest()
    assert initial[1]
    cmds.undo()
    assert not rest()[1]
    cmds.redo()
    assert rest() == initial
    expect_error(lambda: cmds.pyrValidate(physics=True))
    # An empty pin set survives Maya's omission of empty arrays in binary files.
    scene = (project / "restOnly.mb").as_posix()
    cmds.file(rename=scene)
    cmds.file(save=True, type="mayaBinary", force=True)
    cmds.file(new=True, force=True)
    cmds.file(scene, open=True, force=True)
    assert rest() == initial and cmds.getAttr(cloth + ".noFixed")
    cmds.currentTime(2)
    cmds.select(shape + ".vtx[0]", shape + ".vtx[3]")
    assert cmds.pyrSetFixedVertices(cloth=cloth) == 2
    assert rest() == initial and pins() == [0, 3] and not cmds.getAttr(cloth + ".noFixed")
    cmds.undo()
    assert rest() == initial and not pins() and cmds.getAttr(cloth + ".noFixed")
    cmds.redo()
    assert pins() == [0, 3]
    cmds.currentTime(1)
    for selection in ([], [shape + ".f[0]"], [shape + ".vtx[*]"]):
        cmds.select(selection, replace=True)
        expect_error(cmds.pyrSetFixedVertices)
        assert pins() == [0, 3]
    cmds.select(shape + ".vtx[1]")
    assert bind() == 1 and pins() == [0, 3]
    cmds.setAttr(only("pyrSolver") + ".startFrame", 2)
    cmds.currentTime(2)
    assert bind() == 2 and rest() == (2, initial[1]) and pins() == [0, 3]
    cmds.undo()
    assert rest() == initial and pins() == [0, 3]
    cmds.setAttr(only("pyrSolver") + ".startFrame", 1)
    cmds.currentTime(1)
    assert cmds.pyrSetFixedVertices() == 1 and pins() == [1]
    cmds.setAttr(cloth + ".noFixed", lock=True)
    expect_error(lambda: cmds.pyrSetFixedVertices(clear=True))
    cmds.setAttr(cloth + ".noFixed", lock=False)
    assert pins() == [1] and rest() == initial
    cmds.setAttr(cloth + ".restTopology", "changed", type="string")
    expect_error(bind)
    expect_error(cmds.pyrSetFixedVertices)
    assert pins() == [1] and rest()[1] == "changed"
    assert cmds.pyrSetFixedVertices(clear=True) == 0
    assert not pins() and rest()[1] == "changed"
    cmds.undo()
    assert pins() == [1] and not cmds.getAttr(cloth + ".noFixed")
    cmds.redo()
    cmds.select(clear=True)
    assert bind() == 1 and rest() == initial and not pins()


def test(project):
    independent_edits(project)
    transform, source = swatch()
    cmds.pyrCreateCloth()
    solver, cloth = only("pyrSolver"), only("pyrCloth")
    validate = lambda: cmds.pyrValidate(physics=True)
    expect_error(validate)
    cmds.select(output() + ".vtx[0]")
    expect_error(cmds.pyrBindRest)  # current frame is 2
    cmds.currentTime(1)
    for selection in ([], [output() + ".f[1]"], [output() + ".vtx[*]"]):
        cmds.select(selection, replace=True)
        expect_error(cmds.pyrBindRest)
    cmds.select(output() + ".vtx[3]", output() + ".vtx[0]", replace=True)
    assert cmds.pyrBindRest() == 2
    assert validate()[1] == "4"
    cmds.undo()
    expect_error(validate)
    cmds.redo()
    validate()
    cmds.setAttr(solver + ".startFrame", 0)
    expect_error(validate)
    cmds.undo()
    cmds.setAttr(solver + ".substeps", 5)
    material = only("pyrMaterial")
    cmds.setAttr(material + ".arealDensity", 235)
    cmds.setAttr(cloth + ".thicknessMm", 1.5)
    manifest = json.loads(Path(capture("physical")).read_bytes())
    assert manifest["schemaVersion"] == 5 and manifest["backend"] == "uipc.cuda"
    physics = manifest["physics"]
    assert physics["fixedWorldVertices"] == [0, 3]
    assert physics["restFrame"] == 1 and physics["substeps"] == 5
    assert math.isclose(physics["material"]["arealDensity"], 0.235)
    assert math.isclose(physics["material"]["thickness"], 0.0015)
    digest = manifest["inputHash"]
    assert digest == capture()
    for parameter in ("bending", "shear", "stretch", "arealDensity", "thicknessMm"):
        plug = (cloth if parameter == "thicknessMm" else material) + "." + parameter
        cmds.setAttr(plug, cmds.getAttr(plug) * 1.1)
        assert digest != capture(), plug
        cmds.undo()
        assert digest == capture(), plug
    cmds.pyrCapture(begin="edited", physics=True)
    cmds.pyrCapture(sample=True)
    cmds.setAttr(material + ".stretch", 8e4)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.undo()
    assert digest == capture()
    for extension, file_type in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        scene = (project / ("physics." + extension)).as_posix()
        cmds.file(rename=scene)
        cmds.file(save=True, type=file_type, force=True)
        cmds.file(new=True, force=True)
        cmds.file(scene, open=True, force=True)
        assert digest == capture()
    cmds.select(output() + ".vtx[2]", replace=True)
    assert cmds.pyrBindRest() == 1
    assert digest != capture()
    cmds.undo()
    assert digest == capture()
    cmds.setAttr(cloth + ".restTopology", "different", type="string")
    expect_error(validate)
    cmds.pyrValidate()  # still allow an independent diagnostic run


if __name__ == "__main__":
    run(test)
