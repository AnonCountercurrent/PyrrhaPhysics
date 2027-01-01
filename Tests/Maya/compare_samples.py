"""Compare verified substep recordings through the Maya cache review worker."""
import copy
import json
import math
import struct

from maya import cmds

from fixture import only, run
from physical import grid
from tasks import wait_for


def prepare(project):
    from pyrrha_physics import scene, tasks

    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(minTime=-2, maxTime=2)
    cmds.currentTime(-2)
    grid(5, 5, "TestSheet", 30., 1.)
    cloth = cmds.pyrCreateCloth()
    cmds.pyrBindRest(noFixed=True, cloth=cloth)
    cmds.pyrSetWeights(node=cloth, allVertices=True, value=1.)
    scene.choose(cloth)
    task = tasks.instance()
    paths = []
    for rate, strength, save in [(11, .05, True), (22, .8, True), (6, .1, True), (11, .05, False)]:
        cmds.setAttr(cloth + ".followStrength", strength)
        cmds.setAttr(only("pyrSolver") + ".substeps", rate)
        task.start(physics=True, record_substeps=save)
        wait_for(task, 90000)
        assert task.phase == "complete", task.message
        paths.append(task.directory / "result.json")
    cmds.pyrAttachCache(paths[0].relative_to(project).as_posix(), cloth=cloth)
    return cloth, paths


def positions(path):
    doc = json.loads(path.read_bytes())
    n = doc["physics"]["substeps"]
    item = struct.Struct("<{}f".format(3*doc["vertexCount"]))
    whole = (path.parent/"output/positions.bin").read_bytes()
    sub = (path.parent/"output/substeps.bin").read_bytes()
    out = []
    for i in range(doc["endFrame"]-doc["startFrame"]):
        out.append(item.unpack_from(whole, item.size*i))
        for k in range(n-1):
            index = 8 + i*(n-1)*(64+item.size) + k*item.size
            out.append(item.unpack_from(sub, index))
    out.append(item.unpack_from(whole, len(whole)-item.size))
    return out


def verify(job, left, right):
    a, b = positions(left), positions(right)
    assert len(a) == len(job.peak) == 45
    assert len(b) == 89 and job.source.rate == 11
    for i, (u, v) in enumerate(zip(a, b[::2])):
        # Compare the stored metre coordinates before conversion. Rounding
        # each component to mm first can turn adjacent floats into a tie.
        d = [x-y for x,y in zip(u,v)]
        mm = [1000*math.sqrt(sum(z*z for z in d[j:j+3])) for j in range(0,len(d),3)]
        assert job.index(job.time(i)) == i and job.time(i) == (i-22)/11
        vertices = job.source.vertices or tuple(range(len(mm)))
        mm = [mm[v] for v in vertices]
        assert job.source.count == len(mm)
        assert job.vertex[i] == vertices[mm.index(max(mm))], (i, job.vertex[i], vertices, mm)
        assert abs(job.peak[i]-max(mm)) < 1.e-10
        assert job.over[i] == sum(x > job.threshold for x in mm)
        assert abs(job.rms[i]-math.sqrt(sum(x*x for x in mm)/len(mm))) < 1.e-10
        rank = .95*(len(mm)-1)
        ordered = sorted(mm)
        lo, hi = ordered[int(rank)], ordered[math.ceil(rank)]
        assert abs(job.p95[i]-(lo+(hi-lo)*(rank-int(rank)))) < 1.e-10
    if job.source.vertices is not None:
        assert job.final["schemaVersion"] == 3
        reject(job.validate, dict(job.final, selectedCount=True))
        reject(job.validate, dict(job.final, selectionSha256="a"*64))
        assert job.first == next((job.time(i) for i, n in enumerate(job.over) if n), None)
    for key in ("firstOverIndex", "samplesPerFrame", "samplesOver"):
        reject(job.validate, dict(job.final, **{key: True}))
    altered = copy.deepcopy(job.final)
    altered["worst"]["index"] += 1
    reject(job.validate, altered)


def reject(action, *args, **kwargs):
    try:
        action(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError("Accepted an incompatible grid or report")


def compare(pair):
    from pyrrha_physics._qt import QtCore
    from pyrrha_physics.compare_run import Review
    job = Review(pair, 0.)
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    job.finished.connect(loop.quit)
    timer.start(60000)
    job.start()
    if job.active:
        loop.exec_()
    assert not job.active and not job.error and job.final["phase"] == "complete", job.error
    return job


def test(project):
    from pyrrha_physics import scene, motion
    from pyrrha_physics.compare_run import Pair, Version

    cloth, paths = prepare(project)
    src = motion.Source()
    a,b,c,d = [Version(scene.result_summary(p, src.identity)) for p in paths]
    for other in (c,d):
        reject(Pair, src, a, other, substeps=True)
    assert compare(Pair(src, a, d)).source.rate == 1
    cache = scene.cache_for(cloth)
    current = cmds.currentTime(q=True)
    pair = Pair(src, a, b, substeps=True)
    job = compare(pair)
    verify(job, paths[0], paths[1])
    shape = src.verify()
    for ids in ((), (-1,), (2,1), (True,), (1.,), (src.count,), (2,2)):
        reject(Pair, src, a, b, vertices=ids)
    for value in (shape, shape+".f[0]", scene.validate()["source"]+".vtx[0]"):
        cmds.select(value, replace=True)
        reject(src.selected_vertices)
    cmds.select(clear=True)
    reject(src.selected_vertices)
    for ids in ((7,), (1,4,9,15,21)):
        cmds.select([shape+".vtx[{}]".format(v) for v in reversed(ids)], replace=True)
        captured = src.selected_vertices()
        assert captured == ids
        local = Pair(src, a, b, substeps=True, vertices=captured)
        cmds.select(clear=True)
        local_job = compare(local)
        verify(local_job, paths[0], paths[1])
        assert not cmds.ls(selection=True)
        reject(local.locate, -2, 0)
        reject(local_job.append, [0., 0, 0., 0., 0])
        reject(local_job.append, [1., ids[0], 1., 1., len(ids)+1])
        single = compare(Pair(src,a,b,vertices=captured))
        assert single.final["schemaVersion"] == 3 and single.final["samplesPerFrame"] == 1
        assert single.peak == local_job.peak[::11] and single.vertex == local_job.vertex[::11]
        assert single.rms == local_job.rms[::11] and single.p95 == local_job.p95[::11]
        reject(single.validate, dict(single.final, samplesPerFrame=True))
    assert cmds.currentTime(q=True) == current
    for blend in (False, True):
        if blend:
            assert cmds.pyrBlendSubsteps(True, cloth=cloth) == 1
        for i, v in enumerate(job.vertex):
            pair.locate(job.time(i), v)
            assert abs(cmds.getAttr(cache+".outSampleFrame")-job.time(i)) < 1.e-8
            assert cmds.getAttr(cache+".outSampleWeight") == 0.
            assert cmds.ls(selection=True)[0].endswith(".vtx[{}]".format(v))
    bad = paths[1].parent/"output/substeps.bin"
    before = bad.read_bytes()
    try:
        bad.write_bytes(before[:-1])
        assert not pair.current()
        reject(pair.locate, 0, 1)
    finally:
        bad.write_bytes(before)


if __name__ == "__main__":
    run(test)
