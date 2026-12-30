"""Mounted geometry must agree with the recorded sample, including between frames."""
import struct

from maya import cmds

from fixture import run, only
from layer_cache import setup
from layer_task import rejected
from tasks import wait_for


def check(garment, project, fine):
    from pyrrha_physics import scene, subframes, display_scan
    cache = garment["cache"]
    path = project / cmds.getAttr(cache + ".manifestPath")
    doc = scene.result_summary(path, cmds.getAttr(cache + ".boundClothId"))
    grid = doc["physics"]["substeps"]
    assert grid == 6 and ("subframePositions" in doc) == fine
    whole = (path.parent / "output/positions.bin").read_bytes()
    size = 12 * doc["vertexCount"]
    if fine:
        record = doc["subframePositions"]
        assert cmds.getAttr(cache + ".boundSubstepHash") == record["indexHash"]
        extra = (path.parent / record["path"]).read_bytes()
        assert len(extra) == record["bytes"] == subframes.storage(doc["vertexCount"], 36, 6)
    else:
        assert not cmds.getAttr(cache + ".boundSubstepHash")
    for frame, part in [(0,0),(0,1),(3,4),(9,1),(9,2),(9,3),(9,5),(10,0),(35,5),(36,0)]:
        at = frame + part / grid
        if fine and part:
            pos = 8 + frame * (grid - 1) * (64 + size) + (part - 1) * size
            xyz = extra[pos:pos+size]
        else:
            xyz = whole[size*frame:size*(frame+1)]
        assert len(xyz) == size
        for t in (at, at + .04):
            cmds.currentTime(t)
            assert cmds.getAttr(cache + ".outStatus") == "cache"
            for i in (0,doc["vertexCount"]//2, doc["vertexCount"]-1):
                expected = struct.unpack_from("<fff", xyz, 12*i)
                actual = cmds.pointPosition("{}.vtx[{}]".format(garment["result"], i), world=True)
                assert max(abs(x*100-y) for x,y in zip(expected,actual)) < .00005, (i, t, actual, expected)
            assert cmds.getAttr(cache + ".outSamplesPerFrame") == (6 if fine else 1)
            sampled = cmds.getAttr(cache + ".outSampleFrame")
            assert abs(sampled - (at if fine else frame)) < 1.e-8
    result = garment["result"]
    assert display_scan.playback_grid(result, 0) == (6 if fine else 1)
    report = display_scan.scan(result, 1./6, 2./3, subdivisions=12)
    for i, row in enumerate(report["rows"]):
        entry, = row["playback"]
        assert entry["surface"] == -1 and entry["rate"] == (6 if fine else 1)
        assert abs(entry["frame"] - ((i//2+1)/6. if fine else 0)) < 1.e-8
    return doc


def test(project):
    from pyrrha_physics import scene, tasks, display_scan
    inner, outer = setup()
    task = tasks.instance()
    a, b = inner["cloth"], outer["cloth"]
    scene.choose(b)
    rejected(lambda: task.start(record_substeps=True))
    rejected(lambda: task.start(physics=True, compare=True, record_substeps=True))
    solver = only("pyrSolver")
    cmds.setAttr(solver+".substeps", 1)
    rejected(lambda: task.start(physics=True, record_substeps=True))
    assert not task.active
    cmds.setAttr(solver+".substeps", 6)

    def single(fine):
        task.start(physics=True, record_substeps=fine)
        wait_for(task, 90000)
        assert task.phase == "complete", task.message
        relative = (task.directory / "result.json").relative_to(project).as_posix()
        cmds.pyrAttachCache(relative, cloth=b)
        return check(outer, project, fine)

    classic = single(False)
    basic_path = cmds.getAttr(outer["cache"]+".manifestPath")
    rejected(lambda: cmds.pyrBlendSubsteps(True, cloth=b), "recorded substeps")
    dense = single(True)
    assert cmds.pyrBlendSubsteps(True, cloth=b) == 1
    assert cmds.getAttr(outer["cache"]+".blendSubsteps")
    cmds.pyrAttachCache(basic_path, cloth=b)
    assert not cmds.getAttr(outer["cache"]+".blendSubsteps")
    cmds.undo()
    assert cmds.getAttr(outer["cache"]+".blendSubsteps")
    assert classic["inputHash"] == dense["inputHash"]
    path = task.directory / "result.json"
    side = task.directory / "output/substeps.bin"
    buf = side.read_bytes()
    try:
        # Alter a single interior sample. Verify lazy reads and the full mount check.
        side.write_bytes(buf[:8] + bytes([buf[8] ^ 1]) + buf[9:])
        cmds.currentTime(1./12)  # Only the second member of this blend is damaged.
        assert "checksum" in cmds.getAttr(outer["cache"]+".outStatus")
        assert cmds.getAttr(outer["cache"]+".outSampleWeight") == 0.
        rejected(lambda: display_scan.scan(outer["result"], 0, 1, subdivisions=6, interval_percent=50))
        cmds.pyrBlendSubsteps(False, cloth=b)
        assert cmds.getAttr(outer["cache"]+".outStatus") == "cache"
        cmds.currentTime(1./6)
        assert "checksum" in cmds.getAttr(outer["cache"]+".outStatus")
        cmds.currentTime(0)
        assert cmds.getAttr(outer["cache"]+".outStatus") == "cache"
        # Neither a final surface nor a comparison may silently use fallback input.
        rejected(lambda: display_scan.scan(outer["result"], 0, 1, subdivisions=6), "0.166667")
        rejected(lambda: display_scan.scan(inner["result"], 0, 1, [outer["result"]], subdivisions=6),
                 outer["cache"])
        assert cmds.currentTime(q=True) == 0
        cmds.setAttr(outer["cache"]+".enabled", False)
        assert cmds.getAttr(outer["cache"]+".outSamplesPerFrame") == 0
        intentional = display_scan.scan(outer["result"], 0, 1, subdivisions=6)
        assert all(row["playback"] == [{"surface": -1, "input": True}] for row in intentional["rows"])
        rejected(lambda: display_scan.playback_grid(outer["result"], 0))
        cmds.setAttr(outer["cache"]+".enabled", True)
        rejected(lambda: cmds.pyrAttachCache(path.relative_to(project).as_posix(), cloth=b))
        side.write_bytes(buf[:-1])
        rejected(lambda: scene.result_summary(path, dense["clothId"]))
    finally:
        side.write_bytes(buf)
    # The solver settings in the scene are not the playback clock.
    cmds.setAttr(solver+".substeps", 4)
    check(outer,project,True)
    cmds.setAttr(solver+".substeps", 6)
    task.start_layers(a, b, record_substeps=True)
    wait_for(task, 90000)
    assert task.phase == "complete", task.message
    record = task.layers.result
    cmds.pyrAttachLayers(record.path.relative_to(project).as_posix(), cloth=a)
    cmds.undo()
    assert not cmds.getAttr(inner["cache"]+".boundSubstepHash")
    assert cmds.getAttr(outer["cache"]+".boundSubstepHash") == dense["subframePositions"]["indexHash"]
    cmds.redo()
    for garment in (inner, outer):
        check(garment, project, True)
    paired = display_scan.scan(inner["result"], 1, 2, [outer["result"]], subdivisions=6)
    for row in paired["rows"]:
        assert [v["surface"] for v in row["playback"]] == [-1, 0]
        assert all(v["rate"] == 6 and abs(v["frame"]-row["frame"]) < 1.e-8 for v in row["playback"])
    def modes():
        return [cmds.getAttr(g["cache"]+".blendSubsteps") for g in (inner, outer)]

    cmds.setAttr(outer["cache"]+".blendSubsteps", lock=True)
    rejected(lambda: cmds.pyrBlendSubsteps(True, cloth=a), "Unlock")
    assert modes() == [False, False]
    cmds.setAttr(outer["cache"]+".blendSubsteps", lock=False)
    cmds.setAttr(inner["cache"]+".enabled", False)
    rejected(lambda: cmds.pyrBlendSubsteps(True, cloth=b), "Enable")
    assert modes() == [False, False]
    cmds.setAttr(inner["cache"]+".enabled", True)
    assert cmds.pyrBlendSubsteps(True, cloth=b) == 2
    assert modes() == [True, True]
    cmds.undo()
    assert modes() == [False, False]
    cmds.redo()
    assert modes() == [True, True]
    half = display_scan.scan(inner["result"], 1, 2, [outer["result"]], subdivisions=6, interval_percent=50)
    for i, row in enumerate(half["rows"]):
        assert [v["surface"] for v in row["playback"]] == [-1, 0]
        for v in row["playback"]:
            assert (v["frame"], v["nextFrame"]) == ((6+i)/6., (7+i)/6.)
            assert abs(v["blend"]-.5) < .00001
    display_scan.verify(half, 3)
    cmds.pyrAttachLayers(record.path.relative_to(project).as_posix(), cloth=a)
    assert modes() == [False, False]
    rejected(lambda: display_scan.verify(half, 3))
    cmds.undo()
    assert modes() == [True, True]
    scene_path = (project/"substeps.mb").as_posix()
    cmds.file(rename=scene_path)
    cmds.file(save=True, type="mayaBinary", force=True)
    cmds.file(scene_path, open=True, force=True)
    assert modes() == [True, True]
    display_scan.verify(half, 3)
    assert cmds.pyrBlendSubsteps(False, cloth=a) == 2
    assert modes() == [False, False]
    for garment in (inner, outer):
        check(garment, project, True)


if __name__ == "__main__":
    run(test)
