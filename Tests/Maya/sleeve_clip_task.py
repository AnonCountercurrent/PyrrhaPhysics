"""Test background replay, scene approval and timing on a pinned sleeve shot."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone

from clip_preview_test import error_mm, expected, read_samples, status
from sleeve_basis import require, checked
from sleeve_clip_audit import state
from tasks import wait_for


def timed(controller, phase, start):
    from pyrrha_physics._qt import QtCore
    ticks = []
    progress = []
    timer = QtCore.QTimer()

    def tick():
        ticks.append(perf_counter())

    def observe():
        progress.append((controller.phase, controller.completed, controller.total))

    controller.changed.connect(observe)
    timer.timeout.connect(tick)
    timer.start(20)
    try:
        tick()
        start()
        wait_for(controller, 1800000)
        tick()
        require(controller.phase == phase, controller.message)
    finally:
        timer.stop()
        controller.changed.disconnect(observe)
    stages = list(dict.fromkeys(p for p, _, _ in progress))
    for step in ("clipFitting", "clipReplay", "clipAuditing"):
        if step in stages:
            observed = [(n, end) for s, n, end in progress if s == step]
            n = observed[0][1]
            require(list(dict.fromkeys(observed)) == [(i, n) for i in range(n+1)], "Wrong progress "+step)
    return dict(seconds=ticks[-1]-ticks[0], ticks=len(ticks)-2, phases=stages,
                maxGap=max(b-a for a, b in zip(ticks, ticks[1:])))


def run(project, path, digest, short):
    from pyrrha_physics import baking, clip_meta, fit_run, tasks
    audit = json.loads(checked(path, digest))
    original = json.loads(checked(project/audit["source"], audit["sha256"]))
    receipt = original["proof"]
    require(audit["facts"]["manifestSha256"] == receipt["manifestSha256"], "Unexpected audit")
    ref = clip_meta.Ref(project, receipt["id"], receipt["manifestSha256"])
    require(ref in clip_meta.catalog()[0], "Clip not found")
    scene = project/audit["scene"]
    checked(scene, audit["sceneSha256"])
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    cmds.currentTime(45.375)
    cmds.select("Knit.vtx[1021]")
    initial = state()
    worker = fit_run.executable()
    sha = sha256(worker.read_bytes()).hexdigest()
    controller = tasks.instance()
    clip = controller.clip
    stats = {}
    if short:
        cloth = cmds.ls(type="pyrCloth")
        require(len(cloth) == 1, "Choose a single garment")
        req = baking.Request(cloth[0], [44, 45, 46], target="Knit", uv_set="map1",
                             width=128, height=128, denominator=7)
        stats["capture"] = timed(controller, "reviewed", lambda:controller.inspect_poses(req))
        stats["publish"] = timed(controller, "clipVerified", lambda:controller.fit_clip(
            first=44, last=46, budget=120., refine=True))
    else:
        stats["verify"] = timed(controller, "clipVerified", lambda:controller.verify_clip(ref))
    require(state() == initial and clip.ready(), "Replay changed the Maya scene")
    stats["audit"] = timed(controller, "clipReviewed", lambda:controller.audit_clip(clip.token))
    require(state() == initial and clip.reviewed(), "Audit changed the Maya scene")
    facts = clip.proof
    if not short:
        require(facts == audit["facts"], "Different scene proof")
    compare = read_samples(ref.folder)
    ready = read_samples(clip.ref.folder)
    for k, row in enumerate(ready[2]):
        require(row == expected(compare, ready[0]+k/ready[1]), "Preview differs from full motion")
    t = perf_counter()
    result = controller.preview_clip(clip.approval)
    stats["preview"] = perf_counter()-t
    status(result, "clip")
    deviation = error_mm(result["shape"], expected(compare, 45.375))
    require(deviation < .001, "Different preview geometry")
    cmds.undo()
    require(not cmds.objExists(result["shape"]), "Preview survived undo")
    cmds.redo()
    status(result, "clip")
    cmds.undo()
    checked(scene, audit["sceneSha256"])
    checked(worker, sha)
    doc = dict(version=1, audit=path.relative_to(project).as_posix(), auditSha256=digest,
               previousWorkerSha256=original["workerSha256"], workerSha256=sha, short=short,
               proof=clip_meta.receipt(clip.result, True), summary=clip.result, facts=facts,
               package=clip.ref.folder.relative_to(project).as_posix(), compared=len(ready[2]),
               timing=stats, previewErrorMm=deviation)
    folder = project/"data"/("sleeve-task-"+uuid4().hex[:8])
    folder.mkdir()
    raw = (json.dumps(doc, indent=2, allow_nan=False)+"\n").encode()
    with (folder/"task.json").open("xb") as stream:
        stream.write(raw)
    print(stats, deviation)
    print(folder.name, sha256(raw).hexdigest(), clip.ref.id)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    p.add_argument("--short", action="store_true")
    args = p.parse_args()
    args.path = args.path.resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        root = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(root.as_posix(), openWorkspace=True)
        run(root, **vars(args))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
