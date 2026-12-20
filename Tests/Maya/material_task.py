"""Check live comparison, cancellation, undo, UV selection, frame links and project relocation."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

from maya import cmds

from clip_audit_test import state
from clip_preview_test import layout, status
from fixture import expect_error, run
from fit_task import reject
from map_task import finish, preview, setup


def files(ref):
    return {path.name:sha256(path.read_bytes()).hexdigest() for path in ref.folder.iterdir()}


def traverse(ref, result, report, original, template, scene):
    from pyrrha_physics import map_material
    file = result["file"]
    for t in (-1, 0, 1, 2, 3, 1.5, 3, 2, 1, 0, -1, -.125, 2.999, .25):
        cmds.currentTime(t)
        status(scene, "clip")
        checked = map_material._verify(result, ref, report)
        assert checked["fileFrame"] == int(t+1)+1
        assert cmds.isConnected(result["placement"]+".pyrrhaMapPath", file+".fileTextureName")
        assert not Path(cmds.getAttr(file+".fileTextureName")).is_absolute()
        assert cmds.isConnected(file+".outAlpha", result["bump"]+".bumpValue")
        assert cmds.isConnected(result["bump"]+".outNormal", result["shader"]+".normalCamera")
        assert cmds.getAttr(result["bump"]+".bumpInterp") == 1
        assert cmds.getAttr(result["group"]+".pyrrhaMapSha256") == ref.stamp
        assert layout(template) == original
        assert set(layout(scene["shape"])[1]) == {result["group"]}
    for t in (-2, 4):
        cmds.currentTime(t)
        status(scene, "outside")
    cmds.currentTime(2.625)


def test(project):
    from pyrrha_physics import map_material, map_meta
    seams = "--seams" in sys.argv
    job, clip, tr, mesh, parent = setup(project, split_uv=seams)
    split = "--single" not in sys.argv
    if split:
        mid = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="Inset")
        cmds.sets(mesh+".f[2:19]", edit=True, forceElement=mid)
    cmds.currentTime(2.625)
    scene = preview(job, clip)
    shape = scene["shape"]
    cmds.select(mesh+".vtx[5:7]")
    look = job.material
    reject(lambda:job.check_material(None))
    reject(lambda:job.install_material(None))
    job.inspect_maps(shape)
    finish(job, "mapReview")
    expired = job.maps.approval
    reject(lambda:job.check_material(None))
    reject(lambda:job.render_maps(expired))
    if seams:
        assert "seamPadding" not in job.maps.inspection["report"]
        job.inspect_maps(shape, seam_padding=True)
        finish(job, "mapReview")
        stale = job.maps.approval
        job.maps.seam_padding = False
        reject(lambda:job.render_maps(stale))
        assert not job.maps.reviewed()
    job.inspect_maps(shape, seam_padding=seams)
    finish(job, "mapReview")
    assert job.maps.seam_padding is seams
    job.render_maps(job.maps.approval)
    finish(job, "mapVerified")
    ref = job.maps.ref
    expected = files(ref)
    report = job.maps.result["report"]
    assert ("seamPadding" in report) is seams
    if seams:
        field = report["seamPadding"]
        assert report["mapping"]["seams"] == 10 and field["pixels"] > 0, report
        for wrong in (None, {}, dict(field, version=True), dict(field, algorithm="new"),
                      dict(field, pixels=0), dict(field, pixels=999999), dict(field, extra=11)):
            reject(lambda:map_meta.report_check(dict(report, seamPadding=wrong)))
        job.verify_maps(ref)
        finish(job, "mapVerified")
        assert job.maps.seam_padding and job.maps.ready() and job.maps.result["report"] == report
    original = layout(mesh)
    previous = layout(shape)
    assert len(set(original[1])) == (2 if split else 1)
    old_slots = map_material._slots(shape)
    assert cmds.polyUVSet(shape, query=True, currentUVSet=True) == ["map1"]
    assert report["template"]["uvSet"] == "second"
    reject(lambda:map_material.target(dict(report, texture=dict(report["texture"], invertGreen=True))))
    data = project/"data"/"pyrrha"
    sources = list((data/"clipReceivers").iterdir())
    cmd = cmds.pyrCheckMapPreview
    opts = dict(cloth=cmds.ls(type="pyrCloth")[0], target=mesh, preview=shape, clipId=clip.id,
                manifestHash=clip.stamp, receiverId=report["receiverId"], receiverHash=report["receiverSha256"])
    for bad in (dict(receiverHash="0"*64), dict(receiverId=uuid4().hex), dict(preview=mesh)):
        expect_error(lambda:cmd(begin=uuid4().hex, **dict(opts, **bad)))
    token = uuid4().hex
    before = state(mesh)
    head = json.loads(cmd(begin=token, **opts))
    assert head["total"] == 17 and head["capture"]["id"] == report["receiverId"]
    for i in range(head["total"]):
        assert cmd(sample=token) == i+1
    proof = json.loads(cmd(review=token))
    assert proof == json.loads(cmd(finish=token)) and state(mesh) == before
    expect_error(lambda:cmd(finish=token))
    assert list((data/"clipReceivers").iterdir()) == sources
    receiver = data/"clipReceivers"/report["receiverId"]/"receiver.bin"
    raw = receiver.read_bytes()
    try:
        receiver.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        job.check_material(ref)
        finish(job, "failed")
        assert not look.reviewed()
    finally:
        receiver.write_bytes(raw)

    def check():
        job.check_material(ref)
        assert job.shading and job.active
        reject(lambda:job.verify_maps(ref))
        finish(job, "materialReview")
        assert look.reviewed() and look.proof["capture"]["maxAxisDifference"] <= 1.e-6
        return look.approval

    cmds.currentTime(-3)
    reject(lambda:job.check_material(ref))
    cmds.currentTime(2.625)
    job.check_material(ref)
    job.cancel()
    finish(job, "cancelled")
    assert not look.reviewed()
    approval = check()
    cmds.setAttr(parent+".translateX", .1)
    cmds.undo()
    reject(lambda:job.install_material(approval))
    assert not cmds.ls(type="file")
    approval = check()
    job.install_material(approval)
    job.cancel()
    finish(job, "cancelled")
    assert not cmds.ls(type="file")
    reject(lambda:job.install_material(approval))
    approval = check()
    other = ref.folder/"risk.0003.png"
    raw = other.read_bytes()
    try:
        other.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        job.install_material(approval)
        finish(job, "failed")
        assert not cmds.ls(type="file") and "risk.0003.png" in job.message
    finally:
        other.write_bytes(raw)
    approval = check()
    original_nodes = set(cmds.ls())
    verify = map_material._verify

    def fail(*args):
        raise ValueError("Simulate an unavailable texture after assignment")

    try:
        map_material._verify = fail
        job.install_material(approval)
        finish(job, "failed")
        assert "unavailable texture" in job.message, job.message
    finally:
        map_material._verify = verify
    assert layout(shape) == previous and set(cmds.ls()) == original_nodes
    assert map_material._slots(shape) == old_slots

    approval = check()
    reject(lambda:job.install_material(uuid4().hex))
    selected = cmds.ls(sl=True, long=True)
    job.install_material(approval)
    finish(job, "materialApplied")
    result = look.result
    assert result["fileFrame"] == 4 and cmds.isConnected("time1.outTime", result["curve"]+".input")
    assert result["uvSlot"] == 1 and result["uvSet"] == "second" and result["id"] == ref.id
    assert cmds.ls(sl=True, long=True) == selected
    assert layout(mesh) == original and set(layout(shape)[1]) == {result["group"]}
    assert cmds.undoInfo(query=True, undoName=True).startswith("Pyrrha motion material")
    reject(lambda:job.install_material(approval))
    reject(lambda:job.check_material(ref))
    cmds.undo()
    assert set(cmds.ls()) == original_nodes and layout(shape) == previous
    assert map_material._slots(shape) == old_slots
    assert cmds.ls(sl=True, long=True) == selected
    cmds.redo()
    assert set(layout(shape)[1]) == {result["group"]}
    traverse(ref, result, report, original, mesh, scene)
    path = project/"Motion.mb"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True, type="mayaBinary")
    cmds.file(new=True, force=True)
    assert not job.maps.ready()
    cmds.file(path.as_posix(), open=True, force=True, prompt=False)
    traverse(ref, result, report, original, mesh, scene)
    reject(lambda:map_material.target(report))
    cmds.file(new=True, force=True)
    assert expected == files(ref)
    other = project.parent/"Moved Project"
    shutil.copytree(str(project), str(other))
    cmds.workspace(other.as_posix(), openWorkspace=True)
    cmds.file((other/path.name).as_posix(), open=True, force=True, prompt=False)
    relocated = map_meta.Ref(other.resolve(), ref.id, ref.stamp)
    relocated.check()
    assert files(relocated) == expected
    traverse(relocated, result, report, original, mesh, scene)
    actual = Path(map_material.resolved(result["file"]))
    assert actual.parent.samefile(relocated.folder) and not actual.parent.samefile(ref.folder)
    print("Motion material, live proof, digest failures, undo, subframes and relocation passed.")


if __name__ == "__main__":
    run(test)
