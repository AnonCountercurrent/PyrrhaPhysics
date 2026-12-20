"""Full playback and reload check against the fitted points, including between knots."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from maya import cmds, standalone

from clip_preview_test import error_mm, expected, layout, read_samples, status
from sleeve_basis import checked, require
from sleeve_clip_audit import source, state


def load(project, evidence, digest):
    evidence = evidence.resolve()
    require(evidence.parent.parent == project/"data", "Wrong Maya project")
    approved = json.loads(checked(evidence, digest))
    scene = project/approved["scene"]
    checked(scene, approved["sceneSha256"])
    original, options, meta = source(project, project/approved["source"], approved["sha256"], scene.parent.name)
    require(scene == original and meta["id"] == approved["facts"]["id"], "Different preview inputs")
    return approved, options, meta


def create(options, evidence):
    key = uuid4().hex
    check = cmds.pyrCheckFitClip
    start = perf_counter()
    data = json.loads(check(begin=key, midpoints=True, **options))
    try:
        require(data["total"] == evidence["facts"]["total"], "Wrong motion length")
        for k in range(data["total"]):
            require(check(sample=key) == k+1, "Missing knot")
        ready = perf_counter()
        preview = json.loads(cmds.pyrPreviewFitClip(audit=key))
    except Exception:
        check(abort=key)
        raise
    require(preview["manifestSha256"] == options["manifestHash"], "Different installed clip")
    return preview, ready-start, perf_counter()-ready


def inspect(preview, samples, time):
    cmds.currentTime(time, update=True)
    require(abs(cmds.currentTime(q=True)-time) < 1e-8, "Unexpected evaluation time")
    status(preview, "clip")
    error = error_mm(preview["shape"], expected(samples, time))
    emitted = cmds.getAttr(preview["reader"]+".outErrorMm")
    require(error <= .001 and emitted <= .001, "Excessive point error at "+str(time))
    return dict(time=time, mm=error, reportedMm=emitted)

def run(project, path, digest):
    evidence, options, meta = load(project, path, digest)
    folder = project/"data"/"pyrrha"/"fitClips"/meta["id"]
    samples = read_samples(folder)
    first, steps, rows = samples
    last = first+(len(rows)-1)//steps
    require((first, last, steps, len(rows)) == (24, 143, 8, 953), "Unexpected sample layout")
    cmds.currentTime(600)
    cmds.select("Knit.vtx[1021]")
    cmds.flushUndo()
    before = state()
    expected_layout = layout(evidence["facts"]["receiver"])
    scene, audit_seconds, seconds = create(options, evidence)
    print(scene, audit_seconds, seconds, flush=True)
    status(scene, "outside")
    require(state()[:3] == before[:3], "Preview changed time, selection or skin")
    cmds.undo()
    require(not cmds.objExists(scene["transform"]) and not cmds.ls(type="pyrFitClip"), "Incomplete undo")
    cmds.redo()
    status(scene, "outside")
    require(state()[:3] == before[:3], "Redo changed source")
    chosen = [24, 37.5625, 45.375, 45.5, 54.9375, 72, 100.25, 143]
    reference = [inspect(scene, samples, t) for t in chosen]
    require(layout(scene["shape"]) == expected_layout, "Missing UVs, topology or face sets")
    stem = "SleevePreview_"+uuid4().hex[:12]
    result = project/"data"/stem
    scenes = project/"scenes"/stem
    result.mkdir()
    scenes.mkdir()
    # Display changes below apply only to this new disposable review copy.
    cmds.file(rename=(scenes/"Playback.mb").as_posix())
    for t in ("Knit", "Knit_Physical"):
        cmds.setAttr(t+".visibility", False)
    cmds.playbackOptions(minTime=first, maxTime=last, animationStartTime=first, animationEndTime=last)
    cmds.currentTime(45.375)
    cmds.select(clear=True)
    name = Path(cmds.file(save=True, type="mayaBinary"))
    print("Saved", stem, flush=True)
    cmds.file(new=True, force=True)
    cmds.file(name.as_posix(), open=True, force=True, prompt=False)
    require(cmds.getAttr(scene["reader"]+".manifestHash") == options["manifestHash"], "Lost receipt")
    require(layout(scene["shape"]) == expected_layout and layout(scene["receiver"]) == expected_layout,
            "Changed template or preview layout")
    require([inspect(scene, samples, t) for t in chosen] == reference, "Reloaded positions differ")
    for time in (first-.125, last+.125):
        cmds.currentTime(time)
        status(scene, "outside")
    read = perf_counter()
    checked_times = []
    for j in reversed(range(2*len(rows)-1)):
        time = first+j/(2.*steps)
        row = inspect(scene, samples, time)
        if j%16 == 0:
            require(layout(scene["shape"]) == expected_layout, "Layout changed at "+str(time))
        checked_times.append(row)
        if j%320 == 0:
            print("Remaining", j, "seconds", perf_counter()-read, flush=True)
    playback = perf_counter()-read
    peak = max(checked_times, key=lambda v:v["mm"])
    times = dict(audit=audit_seconds, installation=seconds, evaluateAndVerify=playback)
    checked(project/evidence["scene"], evidence["sceneSha256"])
    report = dict(version=1, audit=path.resolve().relative_to(project).as_posix(), digest=digest,
                  scene=name.relative_to(project).as_posix(), sceneSha256=sha256(name.read_bytes()).hexdigest(),
                  package=folder.relative_to(project).as_posix(), preview=scene, seconds=times,
                  beforeSave=reference, allSamples=checked_times, worst=peak)
    raw = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode()
    with (result/"playback.json").open("xb") as f:
        f.write(raw)
    print(len(checked_times), peak, times)
    print(stem, sha256(raw).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    args = p.parse_args()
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
