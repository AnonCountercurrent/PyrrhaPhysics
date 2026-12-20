"""Exercise the preview-to-texture controller in an isolated Maya project."""
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

from maya import cmds

from clip_audit_test import issue, prepare, state
from fit_task import reject
from fixture import only, run
from tasks import wait_for


def protocol():
    from pyrrha_physics.map_meta import Timeline
    rows = [("validating", 0, 0, 0), ("mapping", 0, 2, -1), ("rasterizing", 0, 2, -1),
            ("checkingMotion", 0, 2, -1), ("checkingMotion", 1, 2, 0), ("checkingFit", 0, 2, -1),
            ("checkingFit", 1, 2, -1), ("checkingFit", 2, 2, 0), ("checkingFiles", 0, 2, -1),
            ("checkingFiles", 1, 2, 0), ("verifiedMotion", 2, 2, 0)]
    docs = [dict(phase=p, completed=c, total=n, frame=f) for p, c, n, f in rows]
    docs.append(dict(phase="complete", id="a"*32, verified=True, bytes=1,
                     batchSha256="a"*64, reviewSha256="b"*64))

    def validate(events):
        t = Timeline("verify", -1, 2)
        for record in events:
            t.feed(record)
        assert t.done

    validate(docs)
    for i, change in ((2, dict(total=1)), (3, dict(completed=False)), (5, dict(frame=0)),
                      (6, dict(phase="checkingFiles")), (9, dict(frame=1)), (10, dict(completed=1)),
                      (11, dict(verified=False)), (11, dict(batchSha256="abc"))):
        invalid = list(docs)
        invalid[i] = dict(docs[i], **change)
        reject(lambda:validate(invalid))
    reject(lambda:validate(docs[1:]))
    reject(lambda:validate(docs+docs))


def setup(project, split_uv=False):
    from pyrrha_physics import clip_meta, poses, tasks
    target, mesh, group, _ = prepare(project, split_uv=split_uv)
    snapshot = poses.capture(only("pyrCloth"), list(range(-1, 4)), target=target,
                             uv_set="second", denominator=2, width=64, height=64)
    opts = issue(snapshot, target)
    ref = clip_meta.Ref(project.resolve(), opts["clipId"], opts["manifestHash"])
    job = tasks.instance()
    return job, ref, target, mesh, group


def finish(job, phase):
    wait_for(job, 60000)
    assert job.phase == phase, (job.phase, job.message)
    assert not job.active


def preview(job, ref):
    job.verify_clip(ref)
    finish(job, "clipVerified")
    job.audit_clip(job.clip.token)
    finish(job, "clipReviewed")
    result = job.preview_clip(job.clip.approval)
    assert job.clip.verified() and not job.clip.ready()
    return result


def test(project):
    from pyrrha_physics import map_meta
    protocol()
    job, ref, target, mesh, group = setup(project)
    maps = job.maps
    reject(lambda:job.inspect_maps(mesh))
    reject(lambda:job.render_maps(None))
    cmds.currentTime(-.375)
    cmds.select(target+".vtx[12]")
    scene = preview(job, ref)
    reject(lambda:job.inspect_maps(mesh))
    data = project/"data"/"pyrrha"
    initial = state(mesh)

    def inspect():
        job.inspect_maps(scene["transform"])
        assert job.active and job.mapping and not job.clipping
        reject(lambda:job.verify_clip(ref))
        finish(job, "mapReview")
        assert maps.reviewed() and not maps.ready()
        report = maps.inspection["report"]
        assert report["clipId"] == ref.id and report["template"]["uvSet"] == "second"
        assert report["count"] == 5 and report["firstFrame"] == -1
        assert maps.proof["midpoints"]["samples"] == 32
        return maps.approval

    def interrupt(stage, n, begin, action=None, phase="cancelled"):
        seen = []

        def check():
            if not seen and job.phase == stage and job.completed == n:
                seen.append(stage)
                (action or job.cancel)()

        job.changed.connect(check)
        try:
            begin()
            finish(job, phase)
        finally:
            job.changed.disconnect(check)
        assert seen == [stage] and not maps.ready() and not maps.reviewed()

    interrupt("mapCapture", 7, lambda:job.inspect_maps(scene["shape"]))
    assert not list((data/"clipReceivers").iterdir())
    interrupt("inspectingMotion", 2, lambda:job.inspect_maps(scene["shape"]))
    assert not (data/"clipMaps").exists() and initial == state(mesh)
    reject(lambda:job.inspect_maps(scene["shape"], seam_padding=1))
    job.inspect_maps(scene["shape"], seam_padding=True)
    finish(job, "failed")
    assert "No UV cuts" in maps.message and not maps.reviewed(), maps.message
    first = inspect()
    assert "seamPadding" not in maps.inspection["report"]
    assert state(mesh) == initial and not (data/"clipMaps").exists()
    reject(lambda:job.render_maps(uuid4().hex))
    assert maps.reviewed()
    maps.inspection["report"]["peaks"]["nonPositiveZ"]["frame"] = 100
    reject(lambda:job.render_maps(first))
    assert not maps.reviewed()
    key = inspect()
    reject(lambda:job.render_maps(first))
    cmds.setAttr(group+".translateZ", .2)
    cmds.undo()
    reject(lambda:job.render_maps(key))
    key = inspect()
    original = map_meta.signature
    try:
        map_meta.signature = lambda program:"f"*64
        reject(lambda:job.render_maps(key))
    finally:
        map_meta.signature = original
    assert not maps.reviewed()
    key = inspect()
    side = maps.directory/"receiver.sha256"
    sha = side.read_bytes()
    try:
        side.write_bytes(b"a"*64+b"\n")
        reject(lambda:job.render_maps(key))
    finally:
        side.write_bytes(sha)
    key = inspect()
    job.render_maps(key)
    finish(job, "mapVerified")
    assert maps.ready() and maps.result["verified"] and not maps.reviewed()
    reject(lambda:job.render_maps(key))
    package = maps.ref
    assert maps.result["report"]["source"]["jobId"] == job.clip.result["source"]["jobId"]
    assert map_meta.catalog() == ([package], 0) and job.directory == package.folder
    assert state(mesh) == initial and only("pyrFitClip") == scene["reader"]
    assert len(list(package.folder.iterdir())) == 17
    saved = maps.result
    check = lambda:job.verify_maps(package)
    reject(lambda:job.verify_maps(replace(package, stamp="0"*64)))
    interrupt("mapReading", 0, check)
    interrupt("checkingFit", 1, check)
    loader = map_meta.inspect_args
    try:
        map_meta.inspect_args = lambda chosen:loader(chosen)[:-1] + ["a"*64]
        check()
        finish(job, "failed")
        assert not maps.ready()
    finally:
        map_meta.inspect_args = loader
    check()
    finish(job, "mapVerified")
    assert saved == maps.result and maps.ready()
    image = package.folder/"normal.0004.png"
    raw = image.read_bytes()
    image.write_bytes(raw[:-1])
    check()
    finish(job, "failed")
    assert not maps.ready()
    image.write_bytes(raw)
    old = inspect()
    cmds.undo()
    assert not cmds.ls(type="pyrFitClip")
    reject(lambda:job.render_maps(old))
    cmds.redo()
    again = inspect()
    other = project.parent/"Other"
    other.mkdir()
    (other/"workspace.mel").write_bytes((project/"workspace.mel").read_bytes())
    cmds.workspace(other.as_posix(), openWorkspace=True)
    assert not maps.reviewed()
    cmds.workspace(project.as_posix(), openWorkspace=True)
    reject(lambda:job.render_maps(again))
    assert not job.clip.verified()
    check()
    finish(job, "mapVerified")
    assert maps.ready()
    cmds.file(new=True, force=True)
    assert not maps.ready()
    check()
    finish(job, "mapVerified")
    assert maps.ready() and maps.result == saved and not cmds.ls(type="pyrFitClip")
    assert sha256((package.folder/"motion.json").read_bytes()).hexdigest() == package.stamp
    print("Motion maps verified, cancelled, re-opened and independently replayed.")


if __name__ == "__main__":
    run(test)
