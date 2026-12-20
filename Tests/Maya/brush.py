"""Exercise reproducible multi-dab weight strokes and undo in Maya 2022."""
import json
import statistics
import sys
from time import perf_counter

from maya import cmds
from fixture import expect_error, only, output, run
from physical import grid


def test(project):
    cmds.file(new=True, force=True)
    mesh = grid(7, 7)
    cloth = cmds.pyrCreateCloth()
    shape = output()
    cmds.select(shape + ".vtx[0]")
    a = cmds.pyrCreateConstraint(kind="grab")
    cmds.select(shape + ".vtx[6]")
    b = cmds.pyrCreateConstraint(kind="grab")
    cmds.setKeyframe(a + ".strength", time=4, value=0.75)
    before = cmds.getAttr(a + ".weights")
    other = cmds.getAttr(b + ".weights")
    undo_name = cmds.undoInfo(q=True, undoName=True)
    assert cmds.pyrBrushStroke(node=a, mode="replace", radiusCm=0.8, value=1, dabHit=(0,0,0)) == 0
    assert cmds.undoInfo(q=True, undoName=True) == undo_name
    assert cmds.pyrBrushStroke(node=a, mode="add", radiusCm=0.8, value=0.4,
                               dabHit=[(0,1,0),(0,0,1),(0,1,0)]) == 2
    after = cmds.getAttr(a + ".weights")
    assert after[0] == 1 and after[1] == after[7] == 0.4 and abs(sum(after) - 1.8) < 1e-9, after
    cmds.undo()
    assert cmds.getAttr(a + ".weights") == before
    cmds.redo()
    assert cmds.getAttr(a + ".weights") == after
    assert cmds.pyrBrushStroke(node=a, mode="smooth", radiusCm=1, dabHit=(0,0,0)) == 1
    assert abs(cmds.getAttr(a + ".weights")[0] - 0.4) < 1e-9
    cmds.undo()
    assert cmds.pyrBrushStroke(node=a, mode="add", radiusCm=1, value=-1, dabHit=(0,1,0)) == 1
    assert cmds.getAttr(a + ".weights")[7] == 0
    cmds.undo()
    cmds.select(shape + ".vtx[1]")
    selected = cmds.ls(sl=True)
    assert cmds.pyrBrushStroke(node=a, mode="replace", radiusCm=10, value=0.6,
                               selectedOnly=True, dabHit=(0,0,0)) == 1
    assert cmds.getAttr(a + ".weights")[1] == 0.6 and cmds.getAttr(a + ".weights")[7] == 0.4
    cmds.undo()
    assert cmds.ls(sl=True) == selected
    assert cmds.getAttr(a + ".weights") == after and cmds.getAttr(b + ".weights") == other
    assert cmds.keyframe(a + ".strength", q=True, valueChange=True) == [0.75]
    assert cmds.pyrBrushStroke(node=cloth, radiusCm=1, value=0.75, dabHit=(0,0,0)) == 1
    assert cmds.getAttr(cloth + ".followWeights")[0] == 0.75
    cmds.undo()
    assert not cmds.getAttr(cloth + ".followTopology")
    cmds.redo()
    assert not cmds.getAttr(only("pyrCache") + ".enabled")
    assert not (project / "cache").exists()
    for bad in [dict(mode="wrong"),dict(opacity=2),dict(radiusCm=0),dict(value=-0.4)]:
        expect_error(lambda: cmds.pyrBrushStroke(node=a, dabHit=(0,0,0), **bad))
    expect_error(lambda: cmds.pyrBrushStroke(node=a, dabHit=[(0,1,0),(100,0,0)]))
    expect_error(lambda: cmds.pyrBrushStroke(node=a, dabHit=(0,0.5,0.6)))
    cmds.select(clear=True)
    expect_error(lambda: cmds.pyrBrushStroke(node=a, selectedOnly=True, dabHit=(0,0,0)))
    assert cmds.getAttr(a + ".weights") == after
    cmds.setAttr(a + ".weights", lock=True)
    expect_error(lambda: cmds.pyrBrushStroke(node=a, dabHit=(0,1,0)))
    cmds.setAttr(a + ".weights", lock=False)
    cmds.setAttr(a + ".boundTopology", "wrong", type="string")
    expect_error(lambda: cmds.pyrBrushStroke(node=a, dabHit=(0,1,0)))
    cmds.undo()
    cmds.setAttr(mesh + ".scaleX", 10)
    cmds.pyrBrushStroke(node=b, radiusCm=4, hardness=1, dabHit=(0,0,0))
    values = cmds.getAttr(b + ".weights")
    assert values[0] == values[7] == 1 and values[1] == 0, values
    for ext, kind in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("stroke." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, force=True, type=kind)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert cmds.getAttr(a + ".weights") == after and cmds.getAttr(b + ".weights") == values


def benchmark(project):
    from benchmark import peak_mib
    cmds.file(new=True, force=True)
    mesh = cmds.polyPlane(sx=399, sy=249, w=79.8, h=49.8, ch=False)[0]
    cmds.polyTriangulate(mesh, constructionHistory=False)
    cmds.select(mesh)
    cloth = cmds.pyrCreateCloth()
    assert int(cmds.pyrValidate()[1]) == 100000
    timings = []
    dabs = [(2 * (100 * 399 + 20 + i), 0.25, 0.25) for i in range(150)]
    for i in range(12):
        before = perf_counter()
        count = cmds.pyrBrushStroke(node=cloth, dabHit=dabs, radiusCm=2.0, value=0.8)
        changed = perf_counter()
        cmds.undo()
        done = perf_counter()
        assert count > 300 and not cmds.getAttr(cloth + ".followTopology")
        timings.append(((changed-before)*1000, (done-changed)*1000))
    print(json.dumps(dict(vertices=100000, dabs=len(dabs), touched=count,
                          stroke_ms=statistics.median(t[0] for t in timings),
                          undo_ms=statistics.median(t[1] for t in timings),
                          peak_MiB=peak_mib(-1)), indent=2))


if __name__ == "__main__":
    run(benchmark if "--benchmark" in sys.argv else test)
