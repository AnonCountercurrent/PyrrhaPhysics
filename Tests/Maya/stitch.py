"""Ordered stitches on a single garment and on two jointly solved cloths."""
import json
from pathlib import Path
import sys

from maya import cmds
from maya.api import OpenMaya as om

from constraints import key, uid
from fixture import expect_error, only, run
from physical import grid
from tasks import wait_for


def setup(joint=False, end=3, steps=4, pull=0.003, uneven=False):
    from pyrrha_physics import scene
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    cmds.playbackOptions(minTime=1, maxTime=end)
    cmds.currentTime(1)
    w, h = 8, (15 if uneven else 14)
    right = (5, 8, 2.5) if uneven else (w, h, 1.25)
    pieces = [grid(w, h, "left", spacing_cm=1.25), grid(right[0], right[1], "right", spacing_cm=right[2])]
    cmds.setAttr(pieces[1] + ".translateX", (w - 1)*1.25 + 2)
    if not joint:
        pieces = [cmds.polyUnite(pieces, constructionHistory=False)[0]]
    cloths, shapes = [], []
    for piece in pieces:
        cmds.select(piece)
        cloth = cmds.pyrCreateCloth()
        cmds.pyrBindRest(cloth=cloth, noFixed=True)
        if pull:
            cmds.pyrSetWeights(node=cloth, allVertices=True, value=1.)
            cmds.setAttr(cloth + ".followStrength", pull)
        cloths.append(cloth)
        shapes.append(scene.validation_info(cmds.pyrValidate(cloth=cloth))["result"])
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".substeps", steps)
    cmds.setAttr(solver + ".gravityY", 0)
    a = [w*i + w - 1 for i in range(h)]
    b = [right[0]*i + (0 if joint else w*h) for i in range(right[1])]
    scene.choose(cloths[0])
    return cloths, shapes, a, b


def create(cloths, a, b, by_length=False):
    return cmds.pyrCreateStitch(clothA=cloths[0], clothB=cloths[-1],
                                verticesA=",".join(map(str, a)), verticesB=",".join(map(str, b)),
                                autoReverse=True, byLength=by_length)


def capture(cloths, name=None):
    mode = {"begin": name} if name else {"compare": True}
    if len(cloths) == 2:
        mode["peer"] = cloths[1]
    cmds.pyrCapture(physics=True, cloth=cloths[0], **mode)
    while cmds.pyrCapture(sample=True) < 3:
        pass
    return cmds.pyrCapture(finish=True)


def samples(project):
    from pyrrha_physics import scene, stitches
    cloths, shapes, a, b = setup()
    shape = shapes[0]
    previous = capture(cloths)
    for bad in ([], b[:-1], b[:-1]+[-1], b[:-1]+[500], b[:-1]+[a[0]], b[:-1]+[b[0]]):
        expect_error(lambda: create(cloths, a, bad))
    assert not cmds.ls(type="pyrStitch")
    for edges in ([(0, 1), (1, 2), (2, 0)], [(0, 1), (1, 2), (1, 3)], [(1, 2), (3, 0)]):
        try:
            stitches.chain(range(4), edges)
        except ValueError:
            continue
        raise AssertionError(edges)
    # Feed edge IDs out of order, then pick the other side as vertices.
    path = om.MSelectionList().add(shape).getDagPath(0)
    mesh = om.MFnMesh(path)
    selected = set(a)
    edges = [i for i in range(mesh.numEdges) if set(mesh.getEdgeVertices(i)) <= selected]
    cmds.select([shape + ".e[{}]".format(i) for i in reversed(edges)])
    first = stitches.selection()
    assert first[2] == a
    cmds.select([shape + ".vtx[{}]".format(i) for i in b])
    node = stitches.pair(first, stitches.selection())
    assert scene.stitches(cloths[0]) == [node]
    cmds.undo()
    assert not cmds.objExists(node)
    cmds.redo()
    assert cmds.getAttr(node + ".verticesB") == b
    assert not cmds.getAttr(node + ".reverseB")
    first_hash = capture(cloths)
    assert previous != first_hash
    for attr, value in (("enabled", False), ("reverseB", True), ("stiffness", 50), ("gapMm", 1.25),
                        ("delayFrames", 3), ("closeFrames", 10), ("zipFrames", -7), ("holdFrames", 4)):
        cmds.setAttr(node + "." + attr, value)
        changed = capture(cloths)
        assert changed != first_hash and (changed == previous) == (attr == "enabled")
        cmds.undo()
        assert capture(cloths) == first_hash
    cmds.setAttr(node + ".reverseB", True)
    cmds.setAttr(node + ".gapMm", 1.75)
    doc = json.loads(Path(capture(cloths, "seam")).read_bytes())
    seam, = doc["physics"]["stitches"]
    assert seam["id"] == uid(node) and seam["peer"] == ""
    assert seam["a"] == a and seam["b"] == b[::-1] and seam["gapMetres"] == .00175
    for ext, mode in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("sewing." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=mode, force=True)
        cmds.file(path, open=True, force=True)
        assert capture(cloths) == doc["inputHash"]
    cmds.pyrCapture(physics=True, compare=True)
    cmds.pyrCapture(sample=True)
    cmds.setAttr(node + ".holdFrames", 5)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    cmds.pyrCapture(abort=True)
    cmds.undo()
    cmds.disconnectAttr(cloths[0]+".message", node+".clothA")
    expect_error(lambda: cmds.pyrValidate(physics=True, cloth=cloths[0]))
    cmds.undo()
    cmds.setAttr(node+".boundTopologyB", "changed", type="string")
    expect_error(lambda: cmds.pyrValidate(physics=True, cloth=cloths[0]))
    cloths, shapes, a, b = setup(joint=True, pull=0)
    node = create(cloths, a, b[::-1])
    assert cmds.getAttr(node + ".reverseB")
    assert scene.stitch_peers(cloths[0]) == {cloths[1]}
    for cloth in cloths:
        expect_error(lambda: cmds.pyrCapture(physics=True, cloth=cloth, compare=True))
        cmds.pyrCapture(abort=True)
    hashes = capture(cloths)
    assert capture(cloths[::-1]) == hashes[::-1]
    # A single vertex on each garment makes a tack with a stable identity.
    cmds.select(shapes[0] + ".vtx[0]")
    left = stitches.selection()
    cmds.select(shapes[1] + ".vtx[7]")
    tack = stitches.pair(left, stitches.selection())
    assert len(cmds.getAttr(tack + ".verticesA")) == 1
    assert all(x != y for x, y in zip(hashes, capture(cloths)))

    cloths, shapes, a, b = setup(uneven=True)
    expect_error(lambda: create(cloths, a, b))
    expect_error(lambda: create(cloths, a[:1], b, True))
    node = create(cloths, a, b[::-1], True)
    assert cmds.getAttr(node + ".reverseB")
    assert cmds.getAttr(node + ".boundArcA")[7] == 500000000
    signature = capture(cloths)
    for ext, mode in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
        path = (project / ("uneven." + ext)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=mode, force=True)
        cmds.file(path, open=True, force=True)
        assert capture(cloths) == signature
    cmds.setAttr(node + ".boundArcB", [0, 0, 500], type="Int32Array")
    expect_error(lambda: cmds.pyrValidate(physics=True, cloth=cloths[0]))


def simulate(project, joint=False, steps=4, gap=2, zipper=15, pull=0.003):
    from pyrrha_physics import tasks
    cloths, shapes, a, b = setup(joint, 80, steps, pull)
    node = create(cloths, a, b[::-1])
    for attr, value in (("delayFrames", 4), ("zipFrames", zipper), ("closeFrames", 8),
                        ("holdFrames", 9), ("gapMm", gap)):
        cmds.setAttr(node + "." + attr, value)
    task = tasks.instance()
    if joint:
        task.start_layers(*cloths)
    else:
        task.start(physics=True)
    wait_for(task, 180000)
    assert task.phase == "complete", task.message
    if joint:
        record = task.layers.result
        assert record.matches(task.layers.fingerprints)
        assert record.closest()["gapMm"] >= .999
        cmds.pyrAttachLayers("cache/pyrrha/{}/result.json".format(task.layers.jobs[0]))
    else:
        cmds.pyrAttachCache((task.directory / "result.json").relative_to(project).as_posix(), cloth=cloths[0])

    def sample(frame):
        cmds.currentTime(frame)
        def position(shape, vertex):
            return om.MVector(cmds.pointPosition(shape + ".vtx[{}]".format(vertex), world=True))
        return [(position(shapes[0], i) - position(shapes[-1], j)).length() * 10 for i, j in zip(a, b)]

    for frame in (1, 3, 5):
        assert max(abs(x-20) for x in sample(frame)) < .01
    if gap >= 20:
        # A slack thread never pushes panels apart, even with no pins or drives.
        for frame in (10, 22, 35, 54):
            assert max(abs(x-20) for x in sample(frame)) < .01
        return
    # The last active frame is 1+4+15+8+9. Check the instant of release
    # separately from the later damped response of Follow Input.
    mid, held, released = sample(12), sample(37), sample(80)
    first_free = sample(38)
    assert min(first_free) > 12 and min(sample(39)) > 20
    if zipper < 0:
        mid.reverse()
    print("Joint, steps, slack, zip", joint, steps, gap, zipper,
          "gap range (mm) by frame", [(frame, round(min(points), 5), round(max(points), 5))
          for frame, points in ((12, mid), (37, held), (38, first_free), (54, sample(54)), (80, released))])
    assert mid[0] < 5 and mid[-1] > 17
    assert min(held) >= .999 and max(held) < max(gap, 1) + .7
    assert max(abs(x-20) for x in released) < .1
    if joint:
        task.start_layers(*reversed(cloths), compare=True)
        wait_for(task, 60000)
        assert task.phase == "checked" and record.matches(task.layers.fingerprints)
        cmds.setAttr(node + ".zipFrames", 0)
        task.start_layers(*cloths, compare=True)
        wait_for(task, 60000)
        assert task.phase == "checked" and not record.matches(task.layers.fingerprints)
    return held


def uneven_edges(project, joint):
    from pyrrha_physics import tasks
    cloths, shapes, a, b = setup(joint, 45, 5, uneven=True)
    node = create(cloths, a, b[::-1], True)
    for attr, value in (("zipFrames", 16), ("gapMm", 2), ("closeFrames", 10)):
        cmds.setAttr(node + "." + attr, value)
    task = tasks.instance()
    if joint:
        task.start_layers(*reversed(cloths))
    else:
        task.start(physics=True)
    wait_for(task, 180000)
    assert task.phase == "complete", task.message
    if joint:
        assert task.layers.result.closest()["gapMm"] >= .999
        cmds.pyrAttachLayers("cache/pyrrha/{}/result.json".format(task.layers.jobs[0]))
    else:
        cmds.pyrAttachCache((task.directory / "result.json").relative_to(project).as_posix(), cloth=cloths[0])
    for frame in (1, 10, 32, 45):
        cmds.currentTime(frame)
        def edge(shape, ids):
            return [om.MVector(cmds.pointPosition(shape+".vtx[{}]".format(i), world=True)) for i in ids]
        left, right = edge(shapes[0], a), edge(shapes[-1], b)
        gaps = [10*(p - (right[i//2]+right[(i+1)//2])*.5).length() for i, p in enumerate(left)]
        if frame == 1:
            assert max(abs(x-20) for x in gaps) < .01
        elif frame == 10:
            assert gaps[0] < 5 and gaps[-1] > 18
        else:
            assert min(gaps) > 1.99 and max(gaps) < 2.12
            assert min(p.x for p in left) > 9 and max(p.x for p in right) < 10.5
    print("Arc length 15 to 8, joint, held gap range (mm)", joint, min(gaps), max(gaps))
    return gaps


def mixed_controls():
    """Both sides use input follow. Each has its own extra drive and mesh resolution."""
    from pyrrha_physics import scene, tasks
    cloths, shapes, a, b = setup(True, 42, 5, uneven=True)
    seam = create(cloths, a, b[::-1], True)
    for attr, value in (("zipFrames", 8), ("gapMm", 2), ("closeFrames", 6), ("holdFrames", 10)):
        cmds.setAttr(seam + "." + attr, value)
    for material in {scene.material_for(cloth) for cloth in cloths}:
        cmds.setAttr(material + ".bendPlasticity", 6)
        cmds.setAttr(material + ".bendFlowSeconds", .75)

    def drive(side, kind, vertices, target, lift):
        cmds.select([shapes[side] + ".vtx[{}]".format(i) for i in vertices])
        node = cmds.pyrCreateConstraint(cloth=cloths[side], kind=kind)
        cmds.pyrPickTarget(constraint=node, target=target)
        cmds.setAttr(node + ".strength", .15)
        key(target + ".translateY", [(1, 0), (15, lift), (25, lift), (35, 0)])
        return node

    drive(0, "goal", [i-7 for i in a], grid(8, 15, "guide", spacing_cm=1.25), 1.5)
    rail = grid(2, 2, "rail", height_cm=29, spacing_cm=25)
    slide = drive(1, "surface", [i+4 for i in b], rail, -1.5)
    cmds.setAttr(slide + ".slideRadiusMm", 4)
    task = tasks.instance()
    task.start_layers(*cloths)
    wait_for(task, 120000)
    assert task.phase == "complete", task.message
    record = task.layers.result
    assert record.closest()["gapMm"] >= .999
    cmds.pyrAttachLayers("cache/pyrrha/{}/result.json".format(task.layers.jobs[0]))

    def position(side, vertex):
        return om.MVector(cmds.pointPosition(shapes[side] + ".vtx[{}]".format(vertex), world=True))

    # The far edges follow opposite motions, while the middle of the seam
    # stays together until the last active frame. Compare all quantities in cm.
    cmds.currentTime(25)
    assert position(0, 0).y > 31 and position(1, 4).y < 29
    assert (position(0, a[6]) - position(1, b[3])).length() < .32
    cmds.currentTime(42)
    assert (position(0, a[6]) - position(1, b[3])).length() > 1.5
    task.start_layers(*reversed(cloths), compare=True)
    wait_for(task, 60000)
    assert task.phase == "checked" and record.matches(task.layers.fingerprints)


def fixed_and_prestress(project):
    from pyrrha_physics import tasks, scene
    import sag_free
    task = tasks.instance()
    cloths, shapes, a, b = setup(False, 33, 5, 0)
    cmds.select([shapes[0]+".vtx[{}]".format(i) for i in a])
    cmds.pyrSetFixedVertices(cloth=cloths[0])
    node = create(cloths, a, b)
    cmds.setAttr(node + ".closeFrames", 12)
    cmds.setAttr(cloths[0] + ".selfContact", False)
    task.start(physics=True)
    wait_for(task, 120000)
    assert task.phase == "complete", task.message
    cmds.pyrAttachCache((task.directory / "result.json").relative_to(project).as_posix(), cloth=cloths[0])
    cmds.currentTime(33)
    for i in a+b:
        x = cmds.pointPosition(shapes[0]+".vtx[{}]".format(i), world=True)[0]
        assert abs(x-8.75) < .001
    # A slack stitch must not change the other harmonic terms used by sag-free.
    cloth, _, _ = sag_free.setup()
    scene.choose(cloth)
    cmds.setAttr(cloth + ".initialization", 2)
    node = create([cloth], [0], [5])
    cmds.setAttr(node + ".gapMm", 128)
    task.start(physics=True)
    wait_for(task, 120000)
    assert task.phase == "complete", task.message
    cmds.pyrAttachCache((task.directory / "result.json").relative_to(project).as_posix(), cloth=cloth)
    cmds.currentTime(6)
    shape = scene.validation_info(cmds.pyrValidate(cloth=cloth))["result"]
    assert abs(cmds.pointPosition(shape+".vtx[0]", world=True)[1]-30) < .002


def solve(project):
    held = simulate(project)
    joint = simulate(project, joint=True)
    assert max(abs(x-y) for x, y in zip(held, joint)) < .02
    simulate(project, steps=8, gap=0, zipper=-15)
    simulate(project, gap=30, zipper=0, pull=0)
    a, b = uneven_edges(project, False), uneven_edges(project, True)
    assert max(abs(x-y) for x, y in zip(a, b)) < .02
    mixed_controls()
    fixed_and_prestress(project)


if __name__ == "__main__":
    run(solve if "--gpu" in sys.argv else samples)
