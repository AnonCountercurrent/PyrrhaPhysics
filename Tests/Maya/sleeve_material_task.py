"""Audit and apply the complete texture sequence on an isolated copy of the shot."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

from maya import cmds, standalone

from clip_preview_test import error_mm, expected, layout, read_samples, status
from sleeve_basis import checked, require
from sleeve_clip_audit import state
from sleeve_clip_task import timed


def traverse(scene, result, ref, report, samples, times):
    from pyrrha_physics import map_material
    error = []
    for t in times:
        cmds.currentTime(t)
        status(scene, "clip")
        check = map_material._verify(result, ref, report)
        require(check["fileFrame"] == int(t)-23, "Wrong image at "+str(t))
        error.append(error_mm(scene["shape"], expected(samples, t)))
    require(max(error) < .001, "Different sequence after assignment")
    return max(error)


def run(root, path, digest):
    from pyrrha_physics import clip_meta, map_meta, tasks
    task = json.loads(checked(path, digest))
    source = json.loads(checked(root/task["input"], task["sha256"]))
    capture = json.loads(checked(root/source["capture"], source["captureSha256"]))
    receipt = task["result"]
    report = receipt["report"]
    require(receipt["verified"] and report["count"] == 120, "Expected a verified full sleeve")
    ref = map_meta.Ref(root, receipt["id"], receipt["batchSha256"])
    ref.check()
    clip = clip_meta.Ref(root, report["clipId"], report["clipSha256"])
    clip.check()
    samples = read_samples(clip.folder)
    original = root/capture["scene"]
    checked(original, capture["sceneSha256"])
    cmds.file(original.as_posix(), open=True, force=True, prompt=False)
    scene = capture["preview"]
    shape = scene["shape"]
    cmds.currentTime(55.375)
    cmds.select("Knit.vtx[33:35]")
    before = state()
    old = layout(shape)
    template = layout(scene["receiver"])
    original_nodes = set(cmds.ls())
    job = tasks.instance()
    material = job.material
    timing = {}
    timing["verify"] = timed(job, "mapVerified", lambda:job.verify_maps(ref))
    require(job.maps.ready() and job.maps.result == receipt, "Different package")
    print("verified", timing["verify"], flush=True)
    timing["check"] = timed(job, "materialReview", lambda:job.check_material(ref))
    require(material.reviewed() and before == state(), "Live audit changed the scene")
    proof = material.proof
    print("checked", proof["capture"], flush=True)
    timing["apply"] = timed(job, "materialApplied", lambda:job.install_material(material.approval))
    result = material.result
    require(result["fileFrame"] == 32 and result["shape"] == shape
            and result["uvSet"] == "map1" and result["id"] == ref.id, "Wrong application")
    require(layout(scene["receiver"]) == template and state()[:3] == before[:3], "Changed original")
    require(set(layout(shape)[1]) == {result["group"]}, "Missing assignment")
    cmds.undo()
    require(set(cmds.ls()) == original_nodes and layout(shape) == old and
            layout(scene["receiver"]) == template, "Incomplete undo")
    cmds.redo()
    require(set(layout(shape)[1]) == {result["group"]}, "Incomplete redo")
    times = list(range(24,144))
    forward = traverse(scene, result, ref, report, samples, times)
    cmds.currentTime(55)
    cmds.select(clear=True)
    key = "SleeveMapped_"+uuid4().hex[:12]
    dest = root/"scenes"/key
    dest.mkdir()
    shot = dest/"Sequence.mb"
    cmds.file(rename=shot.as_posix())
    cmds.file(save=True, type="mayaBinary")
    stamped = sha256(shot.read_bytes()).hexdigest()
    cmds.file(new=True, force=True)
    cmds.file(shot.as_posix(), open=True, force=True, prompt=False)
    require(cmds.currentTime(q=True) == 55 and layout(scene["receiver"]) == template,
            "Unexpected saved shot")
    jumps = [55, 35, 143, 24.5, 54.75, 45.375, 55, 53.875, 142.5]
    back = traverse(scene, result, ref, report, samples, times[::-1]+jumps)
    for t in (23, 144):
        cmds.currentTime(t)
        status(scene, "outside")
    checked(shot, stamped)
    checked(original, capture["sceneSha256"])
    checked(path, digest)
    ref.check()
    proof = dict(version=1, task=path.relative_to(root).as_posix(), taskSha256=digest,
                 proof=proof, material=result, timing=timing, scene=shot.relative_to(root).as_posix(),
                 sceneSha256=stamped, preview=scene, frames=len(times), visits=len(times)*2+len(jumps),
                 forwardMm=forward, reopenedMm=back)
    store = root/"data"/key
    store.mkdir()
    raw = (json.dumps(proof, indent=2, allow_nan=False)+"\n").encode()
    with (store/"applied.json").open("xb") as stream:
        stream.write(raw)
    print(timing, forward, back)
    print(key, sha256(raw).hexdigest(), ref.id)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    args = p.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(project.as_posix(), openWorkspace=True)
        run(project, args.path.resolve(), args.digest)
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
