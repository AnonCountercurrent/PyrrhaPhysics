"""Motion audits against animated Maya targets without a solver dependency."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from maya import cmds

from fixture import expect_error, only, output, run
from physical import grid
from pose_fit_test import fixture


def pair(start):
    for name, level in (("Ground", 10), ("Ceiling", 62)):
        t = grid(3, 3, name=name, height_cm=level, spacing_cm=20)
        cmds.pyrCreateCollider()
        for j, amount in enumerate((0., 1., 3., 0., -1.)):
            cmds.setKeyframe(t+".rotateZ", time=start+j, value=amount,
                             inTangentType="linear", outTangentType="linear")


def prepare(project, bodies=True, split_uv=False):
    from pyrrha_physics import poses
    first = -1 if bodies else 1
    tr, mesh, group = fixture(project, first=first, setup=pair if bodies else None, split_uv=split_uv)
    frames = list(range(first, first+5))
    path = poses.capture(only("pyrCloth"), frames, target=tr, uv_set="second", denominator=2)
    return tr, mesh, group, path


def issue(snapshot, target, version=2, maximum=15.):
    from pyrrha_physics import worker_path
    worker = str(worker_path().with_name("PyrrhaFitWorker.exe"))
    raw = snapshot.read_bytes()
    times = json.loads(raw)["frames"]
    req = dict(schemaVersion=version, firstFrame=times[0], lastFrame=times[-1],
               clearanceMm=1., maximumP95Mm=maximum, budgetMm=120., refinement="none", locked=[])
    if version == 2:
        req["maxCorrectionMm"] = 1.5
    key = uuid4().hex
    source = ["--input", str(snapshot), "--expect", sha256(raw).hexdigest(), "--id", key]

    def execute(command, payload=None):
        result = subprocess.run([worker]+command, input=payload, capture_output=True, timeout=40)
        assert result.returncode == 0, (result.stdout, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    receipt = execute(["fit-clip"]+source, json.dumps(req).encode())
    stamp = receipt["manifestSha256"]
    assert execute(["verify-clip"]+source+["--manifest", stamp]) == dict(receipt, verified=True)
    assert receipt["accepted"] == (maximum >= 1.), receipt
    return dict(cloth=only("pyrCloth"), target=target, clipId=key, manifestHash=stamp)


def inspect(options, midpoints=True):
    return json.loads(cmds.pyrCheckFitClip(checkOnly=True, midpoints=midpoints, **options))


def sliced(options, finish=True):
    token = uuid4().hex
    info = json.loads(cmds.pyrCheckFitClip(begin=token, midpoints=True, **options))
    assert info["total"] == 17 and not info["completed"] and "sceneChecked" not in info
    for index in range(info["total"]):
        assert cmds.pyrCheckFitClip(sample=token) == index+1
    return json.loads(cmds.pyrCheckFitClip(finish=token)) if finish else token


def state(mesh):
    return (cmds.currentTime(q=True), cmds.ls(sl=True, long=True, flatten=True),
            cmds.listHistory(mesh), cmds.undoInfo(q=True, undoName=True),
            cmds.file(q=True, modified=True))


def test(project):
    tr, mesh, parent, path = prepare(project)
    options = issue(path, tr)
    legacy = issue(path, tr, 1)
    failed = issue(path, tr, maximum=.0001)
    cmds.currentTime(-.625)
    cmds.select(tr+".vtx[12]")
    cmds.flushUndo()
    before = state(mesh)
    proof = inspect(options)
    assert proof == sliced(options)
    assert proof["sceneChecked"] and proof["completed"] == proof["total"] == 17
    assert proof["integerFrames"] == 5 and proof["targets"] == 2 and proof["firstFrame"] == -1
    assert proof["timeErrorFrames"] < 1.e-7 and proof["targetLowerMm"] > 1
    assert proof["midpoints"]["samples"] == 32 and proof["midpoints"]["maxDeviationMm"] > 0
    assert state(mesh) == before and cmds.undoInfo(q=True, undoQueueEmpty=True)
    for bad in (legacy, failed, dict(options, manifestHash="f"*64), dict(options, clipId="../wrong"),
                dict(options, target=output()), dict(options, cloth=parent)):
        expect_error(lambda:inspect(bad))
        assert state(mesh) == before
    token = uuid4().hex
    cmd = cmds.pyrCheckFitClip
    expect_error(lambda:cmd(begin="?", **options))
    cmd(begin=token, **options)
    expect_error(lambda:cmd(begin=uuid4().hex, **options))
    expect_error(lambda:cmd(sample=uuid4().hex))
    expect_error(lambda:cmd(abort=uuid4().hex))
    assert cmd(sample=token) == 1
    cmd(abort=token)
    expect_error(lambda:cmd(sample=token))
    cmd(begin=token, **options)
    expect_error(lambda:cmd(finish=token))
    assert state(mesh) == before
    for plug, changed in ((only("pyrCache")+".enabled", False), (parent+".translateY", .1),
                          (only("pyrSolver")+".substeps", 3),
                          (cmds.ls(type="pyrCollider")[0]+".enabled", False)):
        original = cmds.getAttr(plug)
        cmds.setAttr(plug, changed)
        expect_error(lambda:inspect(options))
        cmds.setAttr(plug, original)
    cmds.currentUnit(time="film", updateAnimation=False)
    expect_error(lambda:inspect(options))
    cmds.currentUnit(time="ntsc", updateAnimation=False)

    # A change to one interior knot leaves the integer keys identical.
    plug = "Ground.translateX"
    for t, value in ((-1, 0), (-.75, .05), (-.5, 0)):
        cmds.setKeyframe(plug, time=t, value=value, inTangentType="linear", outTangentType="linear")
    expect_error(lambda:inspect(options, False))
    cmds.cutKey(plug, clear=True)
    cmds.setAttr(plug, 0)
    assert inspect(options) == proof

    # An excursion between knots preserves all target digests. The extra
    # midpoint test catches the transient body crossing at the start.
    plug = "Ground.translateY"
    for t, value in ((-1, 0), (-.875, 20.), (-.75, 0)):
        cmds.setKeyframe(plug, time=t, value=value, inTangentType="linear", outTangentType="linear")
    assert inspect(options, False)["sceneChecked"]
    expect_error(lambda:inspect(options))
    cmds.cutKey(plug, clear=True)
    cmds.setAttr(plug, 0)
    assert inspect(options) == proof

    folder = project/"data"/"pyrrha"/"fitClips"/options["clipId"]
    for stream in ((folder/"substeps.bin"), (folder/"original.bin"), (path.parent/"poses.bin")):
        data = stream.read_bytes()
        stream.write_bytes(data[:-1])
        expect_error(lambda:inspect(options))
        stream.write_bytes(data)
    token = sliced(options, False)
    stream = folder/"substeps.bin"
    raw = stream.read_bytes()
    stream.write_bytes(raw[:-1])
    expect_error(lambda:cmd(finish=token))
    stream.write_bytes(raw)

    token = sliced(options, False)
    grid(3, 3, name="Added", height_cm=-30)
    collider = cmds.pyrCreateCollider()
    expect_error(lambda:cmd(finish=token))
    cmds.setAttr(collider+".enabled", False)
    assert inspect(options) == proof
    cmd(begin=token, **options)
    cmd(sample=token)
    cmds.setAttr(parent+".translateX", .001)
    cmds.setAttr(parent+".translateX", 0)
    expect_error(lambda:cmd(sample=token))
    assert inspect(options) == proof
    cmd(begin=token, **options)
    cmds.file(new=True, force=True)
    expect_error(lambda:cmd(sample=token))
    tr, mesh, parent, path = prepare(project, False)
    empty = issue(path, tr)
    result = sliced(empty)
    assert result["targets"] == result["midpoints"]["samples"] == 0
    assert result["targetLowerMm"] is None and result["completed"] == 17
    print("Motion audit verified for two bodies, no bodies, negative time, midpoints and cancellation.")


if __name__ == "__main__":
    run(test)
