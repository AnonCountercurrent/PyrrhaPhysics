"""A sampled Maya time and the adjacent representable ticks must select the correct poses."""
import json
import struct

from maya import cmds
from maya.api import OpenMaya as om

from fixture import only, run
from physical import grid
from tasks import wait_for


def create(project, start, unit, rate):
    from pyrrha_physics import scene, tasks

    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time=unit)
    cmds.playbackOptions(minTime=start, maxTime=start+2)
    cmds.currentTime(start)
    grid(5, 5, "Sheet", 30., 1.)
    cloth = cmds.pyrCreateCloth()
    cmds.pyrBindRest(noFixed=True, cloth=cloth)
    cmds.pyrSetWeights(node=cloth, allVertices=True, value=1.)
    cmds.setAttr(cloth+".followStrength", .05)
    cmds.setAttr(only("pyrSolver")+".substeps", rate)
    scene.choose(cloth)
    task = tasks.instance()
    task.start(physics=True, record_substeps=True)
    wait_for(task, 120000)
    assert task.phase == "complete", task.message
    path = task.directory / "result.json"
    cmds.pyrAttachCache(path.relative_to(project).as_posix(), cloth=cloth)
    name = (project / ("ticks-{}.mb".format(rate))).as_posix()
    cmds.file(rename=name)
    cmds.file(save=True, type="mayaBinary", force=True)
    cmds.file(name, open=True, force=True, executeScriptNodes=False)
    return path


def inspect(path, start, rate):
    from pyrrha_physics import display_scan as audit, subframes

    cache = only("pyrCache")
    shape, = cmds.listConnections(cache+".resultShape", source=True, destination=False, shapes=True)
    doc = json.loads(path.read_bytes())
    assert doc["physics"]["substeps"] == rate
    assert doc["startFrame"] == start and doc["endFrame"] == start+2
    tick = doc["fps"] / om.MTime.ticksPerSecond()
    size = doc["vertexCount"] * 12
    full = (path.parent / "output/positions.bin").read_bytes()
    middle = (path.parent / "output/substeps.bin").read_bytes()
    report = audit.scan(shape, start, start+2, subdivisions=rate)
    subset = audit.scan(shape, start+1, start+2, subdivisions=rate)
    rows = report["rows"]
    assert len(rows) == 2*rate+1
    assert [r["frame"] for r in rows[rate:]] == [r["frame"] for r in subset["rows"]]

    def check_time(time, expected):
        cmds.currentTime(time)
        assert cmds.getAttr(cache+".outStatus") == "cache"
        actual = cmds.getAttr(cache+".outSampleFrame")
        assert abs(actual-expected) < 1.e-9, (time, expected, actual)

    for i, row in enumerate(rows):
        expected = (start*rate+i)/rate
        assert subframes.frame_at(start, i, rate) == expected
        assert row["playback"][0]["frame"] == expected
        assert row["frame"] == om.MTime(expected, om.MTime.uiUnit()).value
        if i:
            check_time(row["frame"]-tick, (start*rate+i-1)/rate)
        check_time(row["frame"]+tick, expected)
        check_time(expected, expected)
        frame, part = divmod(i, rate)
        if part:
            offset = 8 + frame*(rate-1)*(size+64) + (part-1)*size
            sample = middle[offset:offset+size]
        else:
            sample = full[frame*size:(frame+1)*size]
        points = om.MFnMesh(om.MSelectionList().add(shape).getDagPath(0)).getPoints(om.MSpace.kWorld)
        assert len(points) == doc["vertexCount"]
        for p, xyz in zip(points, struct.iter_unpack("<fff", sample)):
            assert max(abs(p[k]*10 - xyz[k]*1000) for k in range(3)) < .0002
        audit.verify(report, i)

    # Bind at an interior sample. Rebinding must validate against the same pose.
    cmds.currentTime((start*rate+1)/rate)
    cmds.select(shape+".vtx[0:1]")
    grab = cmds.pyrCreateConstraint(kind="grab", cloth=only("pyrCloth"))
    target = cmds.spaceLocator(name="Target")[0]
    cmds.pyrPickTarget(constraint=grab, target=target)
    plan = json.loads(cmds.pyrRebindConstraint(constraint=grab))
    assert plan["source"] == "cache" and plan["sampleFrame"] == (start*rate+1)/rate


def inspect_blend(path, start, rate):
    """Check the endpoints, Maya ticks, position bytes and an off-grid Grab."""
    from pyrrha_physics import display_scan

    cloth = only("pyrCloth")
    cache = only("pyrCache")
    shape, = cmds.listConnections(cache+".resultShape", source=True, destination=False, shapes=True)
    doc = json.loads(path.read_bytes())
    size = doc["vertexCount"]*12
    tick = doc["fps"]/om.MTime.ticksPerSecond()
    full = (path.parent / "output/positions.bin").read_bytes()
    sub = (path.parent / "output/substeps.bin").read_bytes()

    def sample(i):
        frame, part = divmod(i, rate)
        if part:
            offset = 8 + frame*(rate-1)*(size+64) + (part-1)*size
            buf = sub[offset:offset+size]
        else:
            buf = full[frame*size:(frame+1)*size]
        return list(struct.iter_unpack("<fff", buf))

    assert cmds.pyrBlendSubsteps(True, cloth=cloth) == 1
    name = om.MSelectionList().add(shape).getDagPath(0)
    exact = display_scan.scan(shape, start, start+2, subdivisions=rate)["rows"]
    assert all("blend" not in r["playback"][0] for r in exact)
    mid = display_scan.scan(shape, start, start+2, subdivisions=rate, interval_percent=50)
    for i, row in enumerate(mid["rows"]):
        a, b = exact[i]["frame"], exact[i+1]["frame"]
        left, right = (start*rate+i)/rate, (start*rate+i+1)/rate
        entry, = row["playback"]
        assert (entry["frame"], entry["nextFrame"]) == (left, right)
        assert abs(entry["blend"] - (row["frame"]-a)/(b-a)) < 1.e-8
        first, last = sample(i), sample(i+1)
        for time in (a, a+tick, row["frame"], b-tick):
            cmds.currentTime(time)
            weight = (cmds.currentTime(q=True)-a)/(b-a)
            assert cmds.getAttr(cache+".outStatus") == "cache"
            assert cmds.getAttr(cache+".outSampleFrame") == left
            assert cmds.getAttr(cache+".outNextSampleFrame") == (left if time == a else right)
            assert abs(cmds.getAttr(cache+".outSampleWeight")-weight) < 1.e-8
            pts = om.MFnMesh(name).getPoints(om.MSpace.kWorld)
            assert len(pts) == len(first) == len(last) == doc["vertexCount"]
            for pt, x, y in zip(pts, first, last):
                assert max(abs(pt[k]*10-(x[k]+weight*(y[k]-x[k]))*1000) for k in range(3)) < .0002
    cmds.currentTime(start+2+tick)
    assert cmds.getAttr(cache+".outNextSampleFrame") == start+2
    assert cmds.getAttr(cache+".outSampleWeight") == 0.
    cmds.currentTime(mid["rows"][0]["frame"])
    cmds.select(shape+".vtx[0:1]")
    grab = cmds.pyrCreateConstraint(kind="grab", cloth=cloth)
    target = cmds.spaceLocator(name="Midpoint")[0]
    cmds.pyrPickTarget(constraint=grab, target=target)
    plan = json.loads(cmds.pyrRebindConstraint(constraint=grab))
    entry = mid["rows"][0]["playback"][0]
    assert plan["sampleFrame"] == entry["frame"] and plan["nextFrame"] == entry["nextFrame"]
    assert abs(plan["blend"] - entry["blend"]) < 1.e-8
    display_scan.verify(mid, 0)


def test(project):
    for start, unit, rate in ((1, "film", 11), (-1, "film", 128), (1, "59.94fps", 96)):
        path = create(project, start, unit, rate)
        inspect(path, start, rate)
        inspect_blend(path, start, rate)


if __name__ == "__main__":
    run(test)
