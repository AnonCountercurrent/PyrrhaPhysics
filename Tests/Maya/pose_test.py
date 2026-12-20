"""Capture independent and wrapped receivers and check face corners against Maya."""
import json
from pathlib import Path
import struct
import subprocess
import sys
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om

from fixture import expect_error, only, output, run, swatch
from physical import grid, prepare
from playback import diagnostic
from sequence_test import same_scene
from tasks import wait_for
from wrap import shape, wrapped
from wrap_contacts import body


def target(name="Receiver", split_uv=False):
    tr = grid(9, 11, name=name, spacing_cm=4)
    mesh = cmds.listRelatives(tr, shapes=True, noIntermediate=True)[0]
    fn = shape(mesh)
    counts, ids = fn.getVertices()
    for uv, mirror in (("map1", False), ("second", True)):
        if uv not in fn.getUVSetNames():
            fn.createUVSet(uv)
        u = [(i%9) / 8. for i in range(99)]
        v = [(i//9) / 10. for i in range(99)]
        corners = list(ids)
        if mirror and split_uv:
            # Split only the second set on the panel's center column.
            # Each half has its own UVs, with more than two padding radii between them.
            u = [.03+.08*(i%9)+(.30 if i%9>4 else 0.) for i in range(99)]+[.65]*11
            v += [i/10. for i in range(11)]
            for start in range(0,len(corners),3):
                if max(i%9 for i in corners[start:start+3])>4:
                    for j in range(start,start+3):
                        if corners[j]%9==4:
                            corners[j]=99+corners[j]//9
        fn.setUVs([1-x if mirror else x for x in u], v, uv)
        fn.assignUVs(counts, corners, uv)
    fn.updateSurface()
    cmds.polyUVSet(mesh, currentUVSet=True, uvSet="map1")
    cmds.polySoftEdge(mesh + ".e[*]", angle=0, constructionHistory=True)
    for t, y in ((1, 0), (3, 1.2), (5, 2.5)):
        cmds.setKeyframe(mesh + ".pnts[12].pnty", time=t, value=y)
    group = cmds.group(tr, name="Parent")
    for t, angle, scale in ((1, 0, 1), (3, 27, 1.2), (5, -10, .7)):
        cmds.setKeyframe(group + ".rotateX", time=t, value=angle)
        cmds.setKeyframe(group + ".scaleX", time=t, value=scale)
    return tr, mesh, group


def solve(project):
    from pyrrha_physics import tasks

    prepare(end=5)
    controller = tasks.instance()
    controller.start(physics=True)
    wait_for(controller, 240000)
    assert controller.phase == "complete", controller.message
    path = controller.directory / "result.json"
    cmds.pyrAttachCache(path.resolve().relative_to(project.resolve()).as_posix())
    return path


def worker(path, fail=False):
    from pyrrha_physics import worker_path

    exe = worker_path().with_name("PyrrhaBakeWorker.exe")
    result = subprocess.run([str(exe), "inspect", "--input", str(path)],
                            capture_output=True, timeout=30)
    assert result.returncode == int(fail), (result.returncode, result.stderr)
    return json.loads(result.stdout.splitlines()[-1])


def corners(path, mesh, uv):
    """Evaluate each corner at normal scene time, independently of the capture."""
    doc = json.loads(path.read_bytes())
    data = (path.parent / "poses.bin").read_bytes()
    high, low = doc["source"], doc["receiver"]
    for k, t in enumerate(doc["frames"]):
        cmds.currentTime(t)
        fn = shape(mesh)
        world = om.MSpace.kWorld
        offset = k * doc["sampleBytes"]
        assert struct.unpack_from("<i", data, offset)[0] == t
        offset += 4 + 24*high["vertices"] + 36*high["triangles"]
        for point in fn.getPoints(world):
            xyz = struct.unpack_from("<3d", data, offset)
            assert max(abs(xyz[i]-point[i]*.01) for i in range(3)) < 1e-10
            offset += 24
        n = 3*low["triangles"]
        face_vertices = fn.getVertices()[1]
        for i, vertex in enumerate(face_vertices):
            expected = [fn.getFaceVertexNormal(i//3, vertex, world),
                        fn.getFaceVertexTangent(i//3, vertex, world, uv),
                        fn.getFaceVertexBinormal(i//3, vertex, world, uv)]
            for j, axis in enumerate(expected):
                value = struct.unpack_from("<3f", data, offset + 12*(i+j*n))
                error = (axis-om.MVector(*value)).length()
                assert error < 1e-5, (t, i, j, value, axis, error)
        assert offset + 36*n == (k+1)*doc["sampleBytes"]


def invalid():
    from pyrrha_physics import poses

    swatch()
    cloth = cmds.pyrCreateCloth()
    tr, mesh, _ = target()
    expect_error(lambda: poses.capture(cloth, [1], target=tr))
    cmds.pyrAttachCache(diagnostic("pose-test"))
    expect_error(lambda: poses.preview(cloth, [1], target=tr))
    for frames in ([], [2, 1], [1, 1], [1., 2], [True], [2**31]):
        try:
            poses.Capture(cloth, frames, target=mesh)
        except ValueError:
            continue
        raise AssertionError(frames)
    for bad in (dict(bits=10), dict(width=-1), dict(padding=65), dict(deviation_mm=float("nan")),
                dict(invert_green="yes"), dict(denominator=0)):
        try:
            poses.Capture(cloth, [1], target=mesh, **bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test(project):
    from pyrrha_physics import poses

    invalid()
    if "--gpu" not in sys.argv:
        return
    manifest = solve(project)
    cloth = only("pyrCloth")
    cache = only("pyrCache")
    before_cache = manifest.read_bytes()
    tr, mesh, group = target()
    root = project / "data" / "pyrrha" / "bakes"
    cmds.currentTime(2.5)
    cmds.select(mesh + ".vtx[3:5]")
    prior = same_scene()
    opts = dict(target=tr, uv_set="second", width=128, height=96, padding=3,
                bits=8, invert_green=True, deviation_mm=2)
    frames = [1, 3, 5]
    desc = poses.preview(cloth, frames, **opts)
    assert desc["denominator"] == 2
    assert desc["receiver"]["uvSet"] == "second"
    assert desc["texture"] == dict(width=128, height=96, bits=8, padding=3,
                                    invertGreen=True, deviationMm=2)
    assert not root.exists()
    owner = poses.Capture(cloth, frames, **opts)
    assert owner.begin() == dict(desc, id=owner.token)
    expect_error(lambda: cmds.pyrBakePose(sample=uuid4().hex))
    expect_error(lambda: poses.Capture(cloth, frames, **opts).begin())
    assert owner.step() == 1
    owner.cancel()
    owner.cancel()
    assert same_scene() == prior and not list(root.iterdir())
    job = poses.Capture(cloth, frames, **opts)
    job.begin()
    job.step()
    expect_error(job.finish)
    assert not list(root.iterdir())
    snapshot = poses.capture(cloth, frames, **opts)
    assert same_scene() == prior and snapshot.parent.parent.samefile(root)
    report = worker(snapshot)["report"]
    assert report["mapping"]["mirrored"] in (0, 160)
    assert report["mapping"]["missedSource"] == 0
    corners(snapshot, mesh, "second")
    base = poses.capture(cloth, [1], target=mesh, width=64, height=64)
    primary = worker(base)["report"]
    assert primary["capture"]["receiver"]["uvSet"] == "map1"
    assert primary["mapping"]["mirrored"] + report["mapping"]["mirrored"] == 160
    alternate = poses.capture(cloth, [1], target=tr, denominator=1, width=64, height=64)
    worker(alternate, fail=True)
    saved = set(root.iterdir())
    def clean():
        assert set(root.iterdir()) == saved, set(root.iterdir()) - saved

    for settings in (dict(target=output()), dict(target=tr, uv_set="bad"), {},
                     dict(target=tr, receive_input=True)):
        expect_error(lambda: poses.preview(cloth, frames, **settings))
    for chosen in ([0], [6]):
        expect_error(lambda: poses.capture(cloth, chosen, **opts))
    for node, attr, value in ((cache, ".enabled", False), (group, ".translateZ", 2)):
        p = poses.Capture(cloth, frames, **opts)
        p.begin()
        p.step()
        cmds.setAttr(node + attr, value)
        expect_error(p.step)
        cmds.undo()
        clean()
    p = poses.Capture(cloth, frames, **opts)
    p.begin()
    cmds.setKeyframe(group + ".rotateX", time=3, value=45)
    expect_error(p.step)
    cmds.undo()
    clean()
    duplicate = cmds.instance(tr)[0]
    expect_error(lambda: poses.capture(cloth, frames, **opts))
    cmds.delete(duplicate)
    clean()
    modifier = cmds.polyMoveUV(mesh + ".map[*]", translateU=0, constructionHistory=True)[0]
    for t, x in ((1, 0), (5, .003)):
        cmds.setKeyframe(modifier + ".translateU", time=t, value=x)
    expect_error(lambda: poses.capture(cloth, frames, target=mesh, uv_set="map1"))
    clean()

    cmds.currentTime(1)
    clean_tr, _, _ = target("WrappedReceiver")
    cmds.select(clean_tr)
    w = cmds.pyrBindWrap(cloth=cloth)
    expect_error(lambda: poses.capture(w, frames))
    expect_error(lambda: poses.capture(w, frames, target=tr))
    expect_error(lambda: poses.capture(cloth, frames, target=wrapped(w)))
    clean()
    far, _ = body("Ground", -2)
    cmds.pyrSetWrapContacts(node=w, mode="inspect", gapMm=1, surface=far)
    cmds.currentTime(2.5)
    settings = dict(width=64, height=64, uv_set="map1")
    checked = poses.capture(w, frames, **settings)
    assert all(p["contact"]["state"] == "clear" for p in worker(checked)["report"]["samples"])
    raw = poses.capture(w, frames, receive_input=True, **settings)
    assert all(p["contact"] is None for p in worker(raw)["report"]["samples"])
    assert manifest.read_bytes() == before_cache
    saved = set(root.iterdir())
    p = poses.Capture(w, frames, **settings)
    p.begin()
    p.step()
    cmds.file(new=True, force=True)
    clean()
    expect_error(p.step)
    clean()
    print("Pose tests passed", len(saved))


if __name__ == "__main__":
    run(test)
