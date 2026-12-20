"""Check reusable physical materials with separate per-garment caches."""
import math
import json
import sys

from maya import cmds
from fixture import expect_error, height, only, run, swatch
from garments import add_second, shape
from tasks import wait_for


def capture(cloth):
    cmds.pyrCapture(physics=True, compare=True, cloth=cloth)
    for _ in range(3):
        cmds.pyrCapture(sample=True)
    return cmds.pyrCapture(finish=True)


def test(project):
    from pyrrha_physics import materials, scene
    first, source = swatch()
    a = cmds.pyrCreateCloth()
    first_mat = scene.material_for(a)
    assert first_mat == only("pyrMaterial")
    cmds.undo()
    assert not cmds.ls(type="pyrMaterial")
    cmds.redo()
    second, b = add_second()
    other = scene.material_for(b)
    assert first_mat != other
    cmds.currentTime(1)
    for cloth in (a, b):
        cmds.select(shape(scene.cache_for(cloth)) + ".vtx[0]")
        assert cmds.pyrBindRest(cloth=cloth) == 1
    cmds.setAttr(b + ".thicknessMm", 3)
    cmds.setAttr(first_mat + ".arealDensity", 240)
    original = capture(b)
    assert cmds.pyrSetMaterial(cloth=b, useMaterial=first_mat) == first_mat
    assert materials.users(first_mat) == sorted((a, b))
    shared = (capture(a), capture(b))
    assert original != shared[1]
    cmds.undo()
    assert scene.material_for(b) == other and capture(b) == original
    cmds.redo()
    assert scene.material_for(b) == first_mat
    assert cmds.getAttr(b + ".thicknessMm") == 3 and cmds.getAttr(a + ".thicknessMm") == 1
    first_mat = cmds.rename(first_mat, "fitted")
    b = cmds.rename(b, "sleeve")
    assert materials.users(first_mat) == sorted((a, b))
    assert shared == (capture(a), capture(b))
    cmds.setAttr(first_mat + ".stretch", 60000)
    assert all(x != y for x, y in zip(shared, (capture(a), capture(b))))
    cmds.undo()
    saved = cmds.pyrSetMaterial(cloth=b, saveAs="savedMaterial")
    assert saved == "savedMaterial" and not materials.users(saved)
    assert materials.properties(saved) == materials.properties(first_mat)
    assert scene.material_for(b) == first_mat
    cmds.undo()
    assert not cmds.objExists(saved)
    copy = cmds.pyrSetMaterial(cloth=b, duplicateMaterial=True)
    assert materials.users(first_mat) == [a] and materials.users(copy) == [b]
    assert shared == (capture(a), capture(b))
    cmds.undo()
    assert not cmds.objExists(copy) and scene.material_for(b) == first_mat
    cmds.redo()
    assert scene.material_for(b) == copy
    cmds.setAttr(copy + ".shear", 300)
    assert capture(a) == shared[0] and capture(b) != shared[1]
    expect_error(lambda: cmds.pyrSetMaterial(cloth=a, useMaterial=b))
    expect_error(lambda: cmds.pyrSetMaterial(cloth=b, duplicateMaterial=True, useMaterial=first_mat))
    expect_error(lambda: cmds.pyrSetMaterial(cloth=a, values=(0, 1, 1, 1)))
    cmds.setAttr(b + ".material", lock=True)
    expect_error(lambda: cmds.pyrSetMaterial(cloth=b, duplicateMaterial=True))
    cmds.setAttr(b + ".material", lock=False)
    assert len(cmds.ls(type="pyrMaterial")) == 3
    assert scene.material_for(a) == first_mat and scene.material_for(b) == copy
    cmds.disconnectAttr(copy + ".message", b + ".material")
    expect_error(lambda: cmds.pyrValidate(cloth=b, physics=True))
    expect_error(lambda: cmds.pyrSetMaterial(cloth=b, duplicateMaterial=True))
    cmds.pyrValidate(cloth=b)
    cmds.connectAttr(only("pyrSolver") + ".message", b + ".material")
    expect_error(lambda: cmds.pyrValidate(cloth=b, physics=True))
    assert scene.material_for(b) is None
    preset = materials.PRESETS[1][1]
    mat = cmds.pyrSetMaterial(cloth=b, values=preset)
    assert materials.properties(mat) == preset and scene.material_for(b) == mat
    digests = (capture(a), capture(b))
    for suffix, kind in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("material." + suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind, force=True)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        assert digests == (capture(a), capture(b))
        assert scene.material_for(a) == first_mat and scene.material_for(b) == mat
    # Old embedded scenes migrate without losing custom values.
    cmds.disconnectAttr(mat + ".message", b + ".material")
    cmds.setAttr(b + ".requiresMaterial", False)
    cmds.setAttr(b + ".arealDensity", 275)
    old = capture(b)
    new = cmds.pyrSetMaterial(cloth=b, duplicateMaterial=True)
    assert cmds.getAttr(new + ".arealDensity") == 275
    assert old == capture(b)
    cmds.undo()
    assert not cmds.getAttr(b + ".requiresMaterial")
    assert not cmds.objExists(new) and old == capture(b)


def gpu_test(project):
    from physical import prepare, grid
    from pyrrha_physics import scene, tasks
    prepare()
    a = only("pyrCloth")
    first_mat = only("pyrMaterial")
    grid(name="second")
    b = cmds.pyrCreateCloth()
    cmds.pyrSetMaterial(cloth=b, useMaterial=first_mat)
    sb = shape(scene.cache_for(b))
    cmds.select(sb + ".vtx[0]", sb + ".vtx[16]")
    cmds.pyrBindRest(cloth=b)
    controller = tasks.instance()

    def simulate(cloth):
        scene.choose(cloth)
        controller.start(physics=True)
        wait_for(controller, 240000)
        assert controller.phase == "complete", controller.message
        relative = (controller.directory / "result.json").relative_to(project).as_posix()
        data = json.loads((controller.directory / "job.json").read_bytes())
        cmds.pyrAttachCache(relative, cloth=cloth)
        sample = height(shape(scene.cache_for(cloth)), 10, 348)
        assert math.isfinite(sample)
        return relative, sample, data["physics"]["material"]

    pa, ha, ma = simulate(a)
    pb, hb, mb = simulate(b)
    assert ma == mb and abs(ha - hb) < 1e-3
    mat = cmds.pyrSetMaterial(cloth=b, duplicateMaterial=True)
    cmds.setAttr(mat + ".bending", 0.002)
    pc, hc, mc = simulate(b)
    assert ma["bending"] != mc["bending"]
    assert abs(hc - hb) > 0.01, (ha, hb, hc)
    assert cmds.getAttr(scene.cache_for(a) + ".manifestPath") == pa
    for version, y in ((pb, hb), (pc, hc), (pb, hb)):
        cmds.pyrAttachCache(version, cloth=b)
        assert abs(height(sb, 10, 348) - y) < 1e-5
        assert abs(height(shape(scene.cache_for(a)), 10, 348) - ha) < 1e-5
    assert len(list((project / "cache/pyrrha").glob("*/result.json"))) == 3
    print("Free point Y (cm), shared A, shared B, stiffened B:", ha, hb, hc)


if __name__ == "__main__":
    run(gpu_test if "--gpu" in sys.argv else test)
