"""Verify or regenerate the reviewed sleeve maps using only the Maya task controller."""
import argparse
from hashlib import sha256
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

from maya import cmds, standalone

from sleeve_basis import checked, require
from sleeve_clip_audit import state
from sleeve_clip_task import timed


def live_reference(report):
    # Query the prior sealed stream from the reopened DG before accepting a
    # new capture. Do not require bitwise repeatability of Maya float tangents.
    check = cmds.pyrCheckMapPreview
    key = uuid4().hex

    def find(uid):
        nodes = cmds.ls(uid, long=True)
        require(len(nodes) == 1, "Missing scene source")
        return nodes[0]

    data = json.loads(check(begin=key, cloth=find(report["source"]["clothId"]),
                            target=find(report["template"]["shapeId"]), preview=find(report["previewId"]),
                            clipId=report["clipId"], manifestHash=report["clipSha256"],
                            receiverId=report["receiverId"], receiverHash=report["receiverSha256"]))
    try:
        for i in range(data["total"]):
            require(check(sample=key) == i+1, "Missing live sample")
        result = json.loads(check(finish=key))
    except Exception:
        check(abort=key)
        raise
    live = result["capture"]
    require(result["sceneChecked"] and result["integerFrames"] == 120 and
            live["sha256"] == report["receiverSha256"] and live["maxPointDifferenceMm"] <= 1.e-6
            and live["maxAxisDifference"] <= 1.e-6, "Different live motion")
    return live


def independent(root, worker, inspection):
    doc = inspection["report"]
    args = [str(worker), "inspect-motion", "--project", str(root),
            "--receiver", doc["receiverId"], "--expect", doc["receiverSha256"]]
    replay = subprocess.run(args, capture_output=True, timeout=240, check=True)
    require(json.loads(replay.stdout.splitlines()[-1]) == inspection, "Sealed samples not repeatable")
    return doc["samplesSha256"]


def run(root, source, stamp, regenerate):
    from pyrrha_physics import clip_meta, fit_run, map_meta, tasks
    original = json.loads(checked(source, stamp))
    capture = json.loads(checked(root/original["capture"], original["captureSha256"]))
    receipt = original["verify"]
    require(receipt["verified"] and receipt["report"]["count"] == 120, "Require the full shot")
    report = receipt["report"]
    previous = map_meta.Ref(root, receipt["id"], receipt["batchSha256"])
    require(previous in map_meta.catalog()[0], "Missing package")
    ref = clip_meta.Ref(root, report["clipId"], report["clipSha256"])
    ref.check()
    scene = root/capture["scene"]
    checked(scene, capture["sceneSha256"])
    cmds.file(scene.as_posix(), open=True, force=True, prompt=False)
    cmds.currentTime(55.375)
    cmds.select("Knit.vtx[74:75]")
    before = state(), set(cmds.ls(type='file') or [])
    worker = map_meta.program()
    program = map_meta.signature(worker)
    fitting = fit_run.executable()
    fit_sha = map_meta.signature(fitting)
    job = tasks.instance()
    maps = job.maps
    timing = {}
    live = reopened_samples = None
    if regenerate:
        live = live_reference(report)
        print("prior comparison", live, flush=True)
        timing["replay"] = timed(job, "clipVerified", lambda:job.verify_clip(ref))
        require(job.clip.verified(), "Clip not approved")
        timing["inspect"] = timed(job, "mapReview", lambda:job.inspect_maps(capture["preview"]["shape"]))
        require(maps.reviewed() and not maps.ready(), "No review")
        observed = maps.inspection["report"]
        reopened_samples = independent(root, worker, maps.inspection)
        require(observed == dict(report, receiverId=observed["receiverId"],
                                 receiverSha256=observed["receiverSha256"], samplesSha256=reopened_samples),
                "New capture changes the motion")
        require(state() == before[0], "Inspection changed the scene")
        timing["render"] = timed(job, "mapVerified", lambda:job.render_maps(maps.approval))
        require(maps.ref != previous and maps.result["report"] == observed, "Unexpected output")
    else:
        timing["verify"] = timed(job, "mapVerified", lambda:job.verify_maps(previous))
        require(maps.ref == previous and maps.result == receipt, "Replay changed the result")
    require(maps.ready() and maps.result["verified"] and not job.active, "Verification not complete")
    require(state() == before[0], "Motion task changed the scene")
    require(set(cmds.ls(type="file") or []) == before[1], "Unexpected material installation")
    checked(scene, capture["sceneSha256"])
    checked(worker, program)
    checked(fitting, fit_sha)
    checked(source, stamp)
    maps.ref.check()
    doc = dict(version=1, input=source.relative_to(root).as_posix(), sha256=stamp,
               regenerate=regenerate, workerSha256=program, fitWorkerSha256=fit_sha,
               reopenedSamplesSha256=reopened_samples, liveReference=live,
               package=maps.ref.folder.relative_to(root).as_posix(), timing=timing,
               capture=maps.proof, inspection=maps.inspection, result=maps.result)
    out = root/"data"/("sleeve-maps-"+uuid4().hex[:8])
    out.mkdir()
    raw = (json.dumps(doc, indent=2, allow_nan=False)+"\n").encode()
    with (out/"task.json").open("xb") as fp:
        fp.write(raw)
    print(timing)
    print(out.name, sha256(raw).hexdigest(), maps.ref.id)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("stamp")
    p.add_argument("--regenerate", action="store_true")
    args = p.parse_args()
    args.source = args.source.resolve()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
        cmds.workspace(project.as_posix(), openWorkspace=True)
        run(project, **vars(args))
    finally:
        cmds.file(new=True, force=True)
        standalone.uninitialize()
