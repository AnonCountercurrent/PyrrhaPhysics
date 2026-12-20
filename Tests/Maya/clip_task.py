"""Continuous fit tasks in a disposable Maya project, no UI required."""
from dataclasses import replace
from uuid import uuid4

from maya import cmds

from clip_audit_test import issue, prepare, state
from clip_preview_test import status
from fit_task import reject
from fixture import only, run
from tasks import wait_for


def protocol():
    from pyrrha_physics.clip_meta import Timeline
    key, stamp = "a"*32, "b"*64
    rows = [dict(phase="checking"), dict(phase="targets"),
            dict(phase="fitting", total=2, completed=0, workers=1),
            dict(phase="fitting", total=2, completed=1, frame=-1, accepted=False),
            dict(phase="fitting", total=2, completed=2, frame=0, accepted=True),
            dict(phase="comparing"),
            dict(phase="complete", accepted=False, firstRejectedFrame=-1, verified=True,
                 id=key, snapshotSha256=stamp, manifestSha256="c"*64, firstFrame=-1, lastFrame=0)]

    def feed(records):
        t = Timeline(key, stamp, dict(firstFrame=-1, lastFrame=0), True)
        for event in records:
            t.feed(event)
        return t.next

    assert feed(rows) is None
    for index, fields in [(2, dict(workers=3)), (3, dict(frame=0)), (4, dict(frame=False)),
                          (3, dict(completed=True)), (4, dict(accepted=1)), (5, dict(phase="publishing")),
                          (6, dict(snapshotSha256="c"*64)), (6, dict(firstRejectedFrame=0)),
                          (6, dict(verified=False)), (6, dict(id="d"*32)), (6, dict(accepted=True))]:
        wrong = list(rows)
        wrong[index] = dict(rows[index], **fields)
        reject(lambda:feed(wrong))
    reject(lambda:feed(rows+rows))
    reject(lambda:feed(rows[1:]))


def test(project):
    from pyrrha_physics import baking, clip_meta, tasks
    protocol()
    tr, mesh, parent, path = prepare(project)
    controller = tasks.instance()
    clip = controller.clip
    cloth = only("pyrCloth")
    other = project.parent/"Other"
    other.mkdir()
    (other/"workspace.mel").write_bytes((project/"workspace.mel").read_bytes())

    def switch():
        cmds.workspace(other.as_posix(), openWorkspace=True)
        cmds.workspace(project.as_posix(), openWorkspace=True)

    def finish(phase):
        wait_for(controller, 40000)
        assert controller.phase == phase, (controller.phase, controller.message)

    def capture(frames):
        req = baking.Request(cloth, frames, target=mesh, uv_set="second", denominator=2,
                             width=64, height=64)
        controller.inspect_poses(req)
        finish("reviewed")

    def fit(**settings):
        controller.fit_clip(**dict(dict(first=-1, last=3, maximum=15.), **settings))
        assert controller.active and controller.clipping and not controller.fitting

    def verify(ref, phase="clipVerified"):
        controller.verify_clip(ref)
        finish(phase)
        if phase == "clipVerified":
            assert clip.ready() and clip.ref == ref and not clip.reviewed()

    def audit():
        controller.audit_clip(clip.token)
        finish("clipReviewed")
        assert clip.reviewed() and clip.proof["total"] == 17
        assert clip.proof["midpoints"]["samples"] == 32 and not cmds.ls(type="pyrFitClip")
        return clip.approval

    def interrupt(phase, count, activity):
        hits = []

        def on_change():
            if not hits and controller.phase == phase and controller.completed == count:
                hits.append(clip.phase)
                activity()

        controller.changed.connect(on_change)
        return on_change, hits

    def stopped(pair, phase="cancelled"):
        callback, hits = pair
        finish(phase)
        controller.changed.disconnect(callback)
        assert len(hits) == 1
        assert not clip.reviewed() and not cmds.ls(type="pyrFitClip")

    cmds.currentTime(-.625)
    cmds.select(tr+".vtx[12]")
    cmds.flushUndo()
    reject(fit)
    capture([-1, 1, 3])
    reject(fit)
    capture([-1, 0, 1, 2, 3])
    before = state(mesh)
    for changes in (dict(first=3), dict(first=True), dict(last=1.5), dict(last=4), dict(budget=.0001),
                    dict(correction=0), dict(correction=1.501), dict(correction=True),
                    dict(clearance=.0009), dict(locked=[2, 0]), dict(locked=[99])):
        reject(lambda:fit(**changes))
    fit()
    reject(fit)
    reject(controller.start)
    reject(lambda:controller.render_poses(controller.bake.review))
    controller.cancel()
    finish("cancelled")
    assert not clip.ready() and state(mesh) == before
    fit(locked=[3, 4], budget=.01, maximum=.001)
    finish("clipRejected")
    rejected = clip.ref
    assert clip.result["request"]["lockedCount"] == 2 and not (clip.directory/"points.bin").exists()
    reject(lambda:controller.audit_clip(clip.token))
    reject(lambda:controller.preview_clip(clip.approval))
    verify(rejected, "clipRejected")
    assert not clip.ready() and state(mesh) == before
    fit(refine=True)
    finish("clipVerified")
    ref, previous = clip.ref, clip.token
    assert clip.result["request"]["refinement"] == "bind-area" and clip.ready()
    assert ref in clip_meta.catalog()[0] and state(mesh) == before
    clip.ref = rejected
    reject(lambda:controller.audit_clip(previous))
    clip.ref = ref
    reject(lambda:controller.preview_clip(previous))
    reject(lambda:controller.verify_clip(replace(ref, project=other)))
    reject(lambda:controller.verify_clip(replace(ref, id="../outside")))
    reject(lambda:controller.verify_clip(replace(ref, stamp="1"*64)))
    bad = ref.folder.parent/uuid4().hex
    bad.mkdir()
    (bad/"clip.sha256").write_bytes(b"0"*64)
    assert clip_meta.catalog()[1] == 1
    legacy = issue(path, tr, 1)
    verify(clip_meta.Ref(ref.project, legacy["clipId"], legacy["manifestHash"]), "failed")
    assert not clip.ready()
    from pyrrha_physics import fit_run
    program = fit_run.executable
    try:
        fit_run.executable = lambda:project/"missing.exe"
        verify(ref, "failed")
        assert not clip.ready()
    finally:
        fit_run.executable = program
    controller.verify_clip(ref)
    controller.cancel()
    finish("cancelled")
    assert not clip.ready()
    callback = interrupt("clipReplay", 0, controller.cancel)
    controller.verify_clip(ref)
    stopped(callback)
    assert (ref.folder/"points.bin").exists()
    verify(ref)
    reject(lambda:controller.audit_clip(previous))
    stream = ref.folder/"substeps.bin"
    raw = stream.read_bytes()
    stream.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    verify(ref, "failed")
    assert not clip.ready()
    stream.write_bytes(raw)
    verify(ref)
    callback = interrupt("clipAuditing", 5, controller.cancel)
    controller.audit_clip(clip.token)
    stopped(callback)
    assert clip.ready() and state(mesh) == before

    def edit():
        cmds.setAttr(parent+".translateX", .01)
        cmds.undo()

    callback = interrupt("clipAuditing", 7, edit)
    controller.audit_clip(clip.token)
    stopped(callback, "failed")
    assert clip.ready()
    expired = audit()
    edit()
    reject(lambda:controller.preview_clip(expired))
    assert not clip.reviewed() and not cmds.ls(type="pyrFitClip")
    later = audit()
    controller.release_clip()
    reject(lambda:controller.preview_clip(later))
    expired = audit()
    stream.write_bytes(raw[:-12])
    reject(lambda:controller.preview_clip(expired))
    stream.write_bytes(raw)
    assert not cmds.ls(type="pyrFitClip")

    def switch_early():
        controller.verify_clip(ref)
        switch()
        finish("failed")
        assert not clip.ready() and not cmds.ls(type="pyrFitClip")

    switch_early()
    verify(ref)
    expired = audit()
    switch()
    reject(lambda:controller.preview_clip(expired))
    assert not clip.ready()
    verify(ref)
    approval = audit()
    reject(lambda:controller.preview_clip(expired))
    result = controller.preview_clip(approval)
    status(result, "clip")
    assert result["reader"] == only("pyrFitClip")
    assert not clip.ready() and not clip.reviewed() and controller.phase == "clipPreview"
    reject(lambda:controller.preview_clip(approval))
    cmds.undo()
    assert not cmds.ls(type="pyrFitClip")
    cmds.redo()
    status(result, "clip")
    cmds.undo()
    capture([-1, 0, 1, 2, 3])
    fit()
    edit()
    finish("failed")
    assert not clip.ready()
    verify(ref)
    approval = audit()
    cmds.file(new=True, force=True)
    reject(lambda:controller.preview_clip(approval))
    assert not clip.ready() and not cmds.ls(type="pyrFitClip")
    verify(ref)
    reject(lambda:controller.audit_clip(clip.token))
    controller.verify_clip(ref)
    cmds.file(new=True, force=True)
    finish("failed")
    assert not clip.ready() and not cmds.ls(type="pyrFitClip")
    print("Clip tasks, cancellation, rejected fits, scene edits and explicit approval passed.")


if __name__ == "__main__":
    run(test)
