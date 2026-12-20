"""Exercise one undoable publication of two independent Maya cache references."""
import json
from pathlib import Path
import struct
import subprocess
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om

from constraints import key
from contact_records import records
from fixture import expect_error, only, run
from garments import shape
from physical import grid


def read(path):
    return json.loads(path.read_bytes())


def setup():
    from pyrrha_physics import scene
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=0, maxTime=36)
    cmds.currentTime(0)
    garments = []
    for name, count, spacing, y, x, z, strength in (
            ("inner", 9, 1.2, 30, -4.8, -4.8, .35),
            ("outer", 7, 1, 32.4, -2.763, -3.183, .65)):
        transform = grid(count, count, name, y, spacing)
        cmds.setAttr(transform + ".translateX", x)
        cmds.setAttr(transform + ".translateZ", z)
        cmds.select(transform)
        cloth = cmds.pyrCreateCloth()
        cmds.pyrBindRest(noFixed=True, cloth=cloth)
        cmds.pyrSetWeights(node=cloth, allVertices=True, value=1.)
        cmds.setAttr(cloth + ".followStrength", strength)
        cache = scene.cache_for(cloth)
        result = shape(cache)
        source = cmds.listConnections(cache + ".inMesh", s=True, d=False, shapes=True)[0]
        garments.append(dict(cloth=cloth, transform=transform, result=result, source=source, cache=cache))
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".gravityY", 0)
    cmds.setAttr(solver + ".substeps", 6)
    key("outer.translateY", [(0, 0), (3, 0), (17, -3.6), (22, -3.6), (34, 0), (36, 0)])
    support = grid(5, 5, "support", 25, 5)
    cmds.setAttr(support + ".translateX", -10)
    cmds.setAttr(support + ".translateZ", -10)
    key(support + ".translateY", [(0, 0), (4, 0), (13, .2), (36, .2)])
    cmds.select(support)
    cmds.pyrCreateCollider()
    cmds.currentTime(22)
    cmds.select("outer", "inner")
    return garments


def capture(cloth, physics=True):
    cmds.pyrCapture(begin=uuid4().hex, physics=physics, cloth=cloth)
    while cmds.pyrCapture(sample=True) < 37:
        pass
    return Path(cmds.pyrCapture(finish=True))


def joint(garments):
    from pyrrha_physics import runtime
    for g in garments:
        job = capture(g["cloth"])
        g["folder"] = job.parent
        g["path"] = "cache/pyrrha/{}/result.json".format(job.parent.name)
    group = job.parent.parent / uuid4().hex
    group.mkdir()
    members = []
    for g in reversed(garments):
        doc = read(g["folder"] / "job.json")
        members.append({k: doc[k] for k in ("jobId", "clothId", "topologyHash", "inputHash")})
    with (group / "pair.json").open("x") as stream:
        json.dump(dict(schemaVersion=1, members=members, groupId=group.name), stream)
    worker, settings = runtime.environment()
    env = {key: settings.value(key) for key in settings.keys()}
    with (group / "engine.log").open("xb") as log:
        code = subprocess.call([str(worker), "layers", "--job", str(group / "pair.json")],
                               cwd=str(worker.parent), env=env, stdout=log, stderr=subprocess.STDOUT,
                               timeout=240, creationflags=subprocess.CREATE_NO_WINDOW)
    assert not code, (code, (group / "engine.log").read_bytes()[-800:],
                      (group / "status.json").read_bytes() if (group / "status.json").exists() else "")
    assert (group / "complete.json").exists()
    for g in garments:
        assert records(g["folder"], group / "simulation") > 0
        g["resultDoc"] = read(g["folder"] / "result.json")
    return group


def snapshot(garments):
    return [tuple(cmds.getAttr(g["cache"] + "." + key) for key in
                  ("manifestPath", "boundClothId", "boundOutputHash", "layerGroup", "enabled")) for g in garments]


def verify(garments, group):
    for g in garments:
        cache = g["cache"]
        assert cmds.getAttr(cache + ".manifestPath") == g["path"]
        assert cmds.getAttr(cache + ".layerGroup") == group.name
        assert cmds.getAttr(cache + ".boundOutputHash") == g["resultDoc"]["outputHash"]
        assert cmds.getAttr(cache + ".boundClothId") == cmds.ls(g["cloth"], uuid=True)[0]
    for moment in (0, 12, 22, 19.75, 36, 4, 35, 22):
        cmds.currentTime(moment)
        for g in garments:
            n = g["resultDoc"]["vertexCount"]
            stream = (g["folder"] / "output/positions.bin").read_bytes()
            selection = om.MSelectionList()
            selection.add(g["result"])
            actual = om.MFnMesh(selection.getDagPath(0)).getPoints(om.MSpace.kWorld)
            assert len(actual) == n
            assert cmds.getAttr(g["cache"] + ".outStatus") == "cache"
            for i, point in enumerate(actual):
                expected = struct.unpack_from("<3f", stream, 12*(n*int(moment)+i))
                assert max(abs(100*expected[k]-point[k]) for k in range(3)) < .00002
    top = cmds.pointPosition(garments[1]["result"] + ".vtx[24]", world=True)[1]
    base = cmds.pointPosition(garments[0]["result"] + ".vtx[40]", world=True)[1]
    assert base < 29.5 and top > base
    cmds.currentTime(37)
    assert all("range" in cmds.getAttr(g["cache"] + ".outStatus") for g in garments)
    cmds.currentTime(22)


def attach(g):
    return cmds.pyrAttachLayers(g["path"], cloth=g["cloth"])


def test(project):
    import pyrrha_physics
    parts = setup()
    first, second = parts
    group = joint(parts)
    prior = capture(first["cloth"], False)
    subprocess.run([str(pyrrha_physics.worker_path()), "run", "--job", str(prior)],
                   check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    old = "cache/pyrrha/{}/result.json".format(prior.parent.name)
    cmds.pyrAttachCache(old, cloth=first["cloth"])
    before = snapshot(parts)
    assert before[0][-1] and not before[1][-1]
    expect_error(lambda: cmds.pyrAttachLayers(old))
    expect_error(lambda: cmds.pyrAttachCache(first["path"], cloth=first["cloth"]))
    expect_error(lambda: cmds.pyrAttachLayers(first["path"], cloth=second["cloth"]))
    expect_error(lambda: cmds.pyrAttachLayers("../" + first["path"]))
    assert snapshot(parts) == before
    second["cloth"] = cmds.rename(second["cloth"], "JacketRenamed")
    cmds.select("outer", "inner")
    marker = (cmds.currentTime(query=True), cmds.ls(sl=True), cmds.getAttr("persp.worldMatrix"))
    assert attach(second) == group.name
    assert marker == (cmds.currentTime(query=True), cmds.ls(sl=True), cmds.getAttr("persp.worldMatrix"))
    together = snapshot(parts)
    cmds.undo()
    assert snapshot(parts) == before, snapshot(parts)
    cmds.redo()
    assert snapshot(parts) == together
    expect_error(lambda: cmds.pyrAttachCache(old, cloth=first["cloth"]))
    assert snapshot(parts) == together
    for mode in ("off", "parallel"):
        cmds.evaluationManager(mode=mode)
        verify(parts, group)
    assert cmds.pyrDetachLayers(cloth=second["cloth"]) == group.name
    assert all(not any(values) for values in snapshot(parts))
    cmds.undo()
    assert snapshot(parts) == together
    cmds.redo()
    assert all(not any(values) for values in snapshot(parts))
    cmds.pyrAttachCache(old, cloth=first["cloth"])
    single = snapshot(parts)
    cmds.setAttr(second["cache"] + ".enabled", lock=True)
    expect_error(lambda: attach(first))
    assert snapshot(parts) == single
    cmds.setAttr(second["cache"] + ".enabled", lock=False)
    cmds.lockNode(second["cache"], lock=True)
    expect_error(lambda: attach(first))
    assert snapshot(parts) == single
    cmds.lockNode(second["cache"], lock=False)
    cmds.polyNormal(second["source"], normalMode=0, constructionHistory=True)
    expect_error(lambda: attach(first))
    assert snapshot(parts) == single
    cmds.undo()
    assert attach(first) == group.name
    cmds.undo()
    assert snapshot(parts) == single
    peer = second["folder"] / "output/positions.bin"
    data = peer.read_bytes()
    peer.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    try:
        cmds.redo()
    except RuntimeError:
        pass
    assert snapshot(parts) == single
    expect_error(lambda: attach(first))
    assert snapshot(parts) == single
    peer.write_bytes(data)
    assert cmds.pyrAttachLayers(second["path"]) == group.name
    for ext, kind in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("paired." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind, force=True)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        verify(parts, group)
    # New inputs can coexist with a deliberately selected older result.
    cmds.setAttr(only("pyrSolver") + ".gravityY", -.1)
    assert attach(second) == group.name
    verify(parts, group)
    receipt = group / "complete.json"
    saved = receipt.read_bytes()
    receipt.unlink()
    cmds.currentTime(12)
    assert all(cmds.getAttr(g["cache"] + ".outStatus").startswith("input:") for g in parts)
    expect_error(lambda: attach(first))
    assert cmds.pyrDetachLayers(cloth=first["cloth"]) == group.name
    assert all(not any(values) for values in snapshot(parts))
    receipt.write_bytes(saved)
    assert attach(first) == group.name
    cmds.delete(second["cloth"])
    expect_error(lambda: attach(first))
    assert cmds.pyrDetachLayers(cloth=first["cloth"]) == group.name
    assert not any(snapshot(parts[:1])[0])
    cmds.pyrAttachCache(old, cloth=first["cloth"])
    print("Joint cache verified with two captures, shared collider, old version and undo/redo")


if __name__ == "__main__":
    run(test)
