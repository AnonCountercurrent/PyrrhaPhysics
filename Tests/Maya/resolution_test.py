"""Check the actual start snapshot, current Maya units and selection lifetime."""
from maya import cmds
from maya.api import OpenMaya as om

from fixture import expect_error, only, output, run, swatch


def selection():
    items = om.MGlobal.getActiveSelectionList()
    assert items.length() == 1
    path, data = items.getComponent(0)
    assert data.hasFn(om.MFn.kMeshPolygonComponent)
    return path.fullPathName(), list(om.MFnSingleIndexedComponent(data).getElements())


def test(project):
    from pyrrha_physics import resolution, diagnostics, scene
    transform, source = swatch()
    for axis in ("scaleX", "scaleZ"):
        cmds.setKeyframe(transform+"."+axis, time=1, value=.012)
        cmds.setKeyframe(transform+"."+axis, time=2, value=1)
    cmds.pyrCreateCloth()
    cloth = only("pyrCloth")
    cmds.currentTime(1)
    cmds.select(output()+".vtx[0]")
    cmds.pyrBindRest()
    cmds.currentTime(2)
    cmds.currentUnit(linear="m")
    cmds.select(transform)
    initial = cmds.ls(sl=True)
    info = resolution.inspect()
    assert 0.848 < info["minimumMm"] < 0.849 and info["count"] == 2, info
    assert cmds.currentTime(q=True) == 2 and initial == cmds.ls(sl=True)
    assert info["source"].endswith("|" + source)
    assert "布厚" in resolution.summary(info)
    expect_error(lambda: cmds.pyrValidate(conflictFaces=True))
    expect_error(lambda: scene.validate(physics=True))
    scene.validate()
    cmds.pyrCapture(begin="too_dense", physics=True)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.pyrCapture(abort=True)
    assert not (project/"cache"/"pyrrha"/"too_dense"/"job.json").exists()
    assert cmds.currentTime(q=True) == 2 and cmds.ls(sl=True) == initial
    finding = resolution.Location(info)
    selection_info = finding.select()
    assert cmds.currentTime(q=True) == 1
    assert selection() == (selection_info["result"], [0, 1])
    cmds.undo()
    assert cmds.ls(sl=True) == initial
    cmds.setAttr(cloth+".selfContact", False)
    scene.validate(physics=True)
    assert not resolution.inspect()["count"]
    expect_error(finding.select)
    cmds.setAttr(cloth+".selfContact", True)
    cmds.setAttr(cloth+".thicknessMm", 0.7)
    scene.validate(physics=True)
    expect_error(finding.select)
    assert cmds.ls(sl=True) == initial
    cmds.setAttr(cloth+".thicknessMm", 1)
    cmds.currentTime(2)
    # Same file on disk can contain identical names and UUIDs.
    path = str(project/"thin.mb")
    cmds.file(rename=path)
    cmds.file(save=True,type="mayaBinary",force=True)
    cmds.file(new=True,force=True)
    cmds.file(path,open=True,force=True)
    expect_error(finding.select)
    assert cmds.currentTime(q=True) == 2
    assert diagnostics.problem("Invalid CUDA world at step 0 {}", {}, 1, 3, 4).frame == 1
    assert "engine.log" in diagnostics.problem("Invalid CUDA world at step 0 {}", {}, 1, 3, 4).text
    assert "过密" in diagnostics.problem("Rest self-contact: 2 faces", {}).text


if __name__=="__main__":
    run(test)
