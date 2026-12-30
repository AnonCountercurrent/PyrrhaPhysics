"""Surface distance, downstream comparisons and independent time-context checks."""
from maya import cmds
from maya.api import OpenMaya as om
from fixture import only, run, swatch
from layer_task import rejected, state
from playback import diagnostic
from wrap import wrapped
from wrap_contacts import body


def snapshot():
    return (state(), cmds.undoInfo(q=True, undoName=True), cmds.undoInfo(q=True, redoName=True),
            cmds.file(q=True, modified=True), tuple(cmds.ls(long=True)))


def diagonal():
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(minTime=0, maxTime=1)
    cmds.currentTime(0)
    for name, x, faces in (("AC", -6, [(0,1,2),(0,2,3)]),
                           ("BD", 0, [(0,1,3),(1,2,3)]),
                           ("Quad", 6, [(0,1,2,3)])):
        vertices = [(x-2,.6,2), (x+2,0,2), (x+2,.6,-2), (x-2,0,-2)]
        mesh = om.MFnMesh().create(om.MPointArray(vertices), [len(f) for f in faces],
                                   [i for f in faces for i in f])
        shape = cmds.rename(om.MFnDagNode(mesh).fullPathName(), name)
        cmds.sets(shape, edit=True, forceElement="initialShadingGroup")
        probe = cmds.polyCube(name=name+"Probe", width=.6, height=.2, depth=.6, ch=False)[0]
        cmds.setAttr(probe+".tx", x)
        cmds.polyTriangulate(probe, ch=False)
    assert sum(cmds.polyEvaluate(s, triangle=True) for s in cmds.ls(type="mesh", allPaths=True)) == 42


def animate(plug, start=0, end=1, value=1.2):
    cmds.setKeyframe(plug, time=start, value=0.)
    cmds.setKeyframe(plug, time=end, value=value)
    cmds.keyTangent(plug, edit=True, lock=False)
    cmds.keyTangent(plug, edit=True, inTangentType="linear", outTangentType="linear")


def check_diagonals():
    from pyrrha_physics import display_scan as d
    diagonal()
    before = snapshot()
    pairs = {}
    for name in ("AC","BD","Quad"):
        data = d.scan(name, 0, 0, [name+"Probe"], self_check=True)
        stage = data["rows"][0]["stages"]["final"]
        assert stage["triangles"] == 2 and not stage["selfPairs"]
        pairs[name] = stage["nearest"]
    assert snapshot() == before
    assert abs(pairs["AC"]["mm"]-4.01075) < .001 and not pairs["AC"]["touching"]
    assert pairs["BD"]["touching"] == 2 and pairs["BD"]["touchingPairs"] > 2
    # Test the actual diagonal, independent of the Maya build's choice.
    fn = om.MFnMesh(om.MSelectionList().add(d.shape("Quad")).getDagPath(0))
    _, ids = fn.getTriangles()
    diagonal_ids = set(ids[:3]) & set(ids[3:])
    assert diagonal_ids in ({0,2},{1,3})
    assert abs(pairs["Quad"]["mm"]-pairs["AC" if 0 in diagonal_ids else "BD"]["mm"]) < .001
    assert pairs["Quad"]["face"] == 0
    animate("ACProbe.ty")
    cmds.currentTime(1)
    cmds.select("BD")
    before = snapshot()
    whole = d.scan("AC", 0, 1, ["ACProbe"])
    row = lambda r: [s["stages"]["final"]["nearest"]["touching"] for s in r["rows"]]
    assert row(whole) == [0, 0]
    half = d.scan("AC", 0, 1, ["ACProbe"], subdivisions=2)
    assert row(half) == [0, 2, 0] and d.worst(half,"final","nearest") == 1
    middle = d.scan("AC", 0, 1, ["ACProbe"], interval_percent=50)
    assert row(middle) == [2] and middle["rows"][0]["frame"] == .5
    for percent in (-1, 100, True, .5):
        rejected(lambda: d.scan("AC", 0, 1, interval_percent=percent))
    rejected(lambda: d.scan("AC", 1, 1, interval_percent=99))
    rejected(lambda: d.scan("AC", 1, 34, subdivisions=128, interval_percent=99))
    limit = d.scan("AC", -31, 1, subdivisions=128, interval_percent=99)
    assert len(limit["rows"]) == 4096
    # Maya stores evaluation times in ticks. Compare with those exact values.
    for index, t in ((0, -31+.99/128), (-1, 1-.01/128)):
        assert limit["rows"][index]["frame"] == om.MTime(t, om.MTime.uiUnit()).value
    assert before == snapshot()
    d.locate(half, 1, "final", "nearest")
    assert cmds.currentTime(q=True) == .5 and ".f[" in cmds.ls(sl=True)[0]
    cmds.setAttr("ACProbe.tx", 12.)
    before = snapshot()
    rejected(lambda: d.locate(half, 1, "final", "obstacle"))
    assert before == snapshot()
    transform = cmds.group("AC", name="Frame")
    animate(transform+".ry",value=140)
    animate(transform+".tx",value=3.)
    local = d.scan("AC", 0, 1, reference=transform, subdivisions=2)["rows"]
    assert local[1]["stages"]["final"]["jump"]["mm"] < .001
    assert not local[1]["stages"]["final"]["turns"]
    cmds.setAttr(transform+".sx", 1.1)
    before = snapshot()
    rejected(lambda: d.scan("AC", 0, 1, reference=transform))
    assert snapshot() == before


def clearance_scene():
    """The left probe touches first. The right probe approaches later."""
    from pyrrha_physics import display_scan as d
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    sheet = cmds.polyPlane(name="Sheet", w=8, h=4, sx=2, sy=1, ch=False)[0]
    for name, x, values in (("Left", -2, (0, .35, .45)), ("Right", 2, (.08, .25, .05))):
        node = cmds.polyPlane(name=name, w=1, h=1, sx=1, sy=1, ch=False)[0]
        cmds.rename(d.shape(node), "ProbeShape")
        cmds.setAttr(node+".tx", x)
        for i, v in enumerate(values):
            cmds.setKeyframe(node+".ty", time=i, value=v, itt="linear", ott="linear")
    cmds.currentTime(1)
    cmds.select(sheet)
    return sheet, [d.shape(n) for n in ("Left", "Right")]


def check_obstacles():
    from pyrrha_physics import display_scan as d
    sheet, others = clearance_scene()
    assert others[0].split("|")[-1] == others[1].split("|")[-1]
    before = snapshot()
    both = d.scan(sheet, 0, 2, others)
    one = [d.scan(sheet, 0, 2, [name]) for name in others]
    assert d.worst(both, "final", "nearest") == d.worst(both, "final", "nearest", obstacle=0) == 0
    assert d.worst(both, "final", "nearest", obstacle=1) == 2
    first = both["rows"][0]["stages"]["final"]
    assert d.clearance(first)["touchingPairs"] and not d.clearance(first, 1)["touchingPairs"]
    assert d.clearance(first, 1)["nearPairs"] and abs(d.clearance(first, 1)["mm"]-.8) < .00001
    for i, row in enumerate(both["rows"]):
        for j, expected in enumerate(one):
            data = d.clearance(row["stages"]["final"], j)
            isolated = expected["rows"][i]["stages"]["final"]["nearest"]
            assert data == dict(isolated, obstacle=j)
    for bad in (-1, 2, True, .5, "Right"):
        rejected(lambda: d.worst(both, "final", "nearest", obstacle=bad))
        rejected(lambda: d.locate(both, 0, "final", "nearest", obstacle=bad))
    assert before == snapshot()
    assert d.locate(both, 0, "final", "nearest", obstacle=1) == [d.shape(sheet)+".f[1]"]
    assert d.locate(both, 0, "final", "obstacle", obstacle=1) == [others[1]+".f[0]"]
    assert d.locate(both, 0, "final", "obstacle") == [others[0]+".f[0]"]
    part = d.region(sheet, "faces", [1])
    rev = d.scan(sheet, 0, 2, others[::-1], region=part, subdivisions=2, interval_percent=99)
    assert d.worst(rev, "final", "nearest", obstacle=0) == 3
    assert d.locate(rev, 3, "final", "obstacle", obstacle=0) == [others[1]+".f[0]"]
    cmds.setAttr("Right.tx", 1.)
    before = snapshot()
    rejected(lambda: d.locate(both, 0, "final", "obstacle", obstacle=1))
    assert before == snapshot()


def check_stretch_baseline():
    from pyrrha_physics import display_scan as d
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="ntsc")
    # Keep the final three samples fixed. Only the denominators differ.
    mesh = om.MFnMesh().create(om.MPointArray([(0,0,0), (1,0,0), (0,1,0),
                                               (3,0,0), (4,0,0), (3,1,0)]),
                               [3,3], list(range(6)))
    sheet = cmds.rename(om.MFnDagNode(mesh).fullPathName(), "Sheet")
    shape = d.shape(sheet)

    def width(vertex, initial):
        plug = "{}.pnts[{}].pntx".format(shape, vertex)
        for t, value in ((0, initial-1), (1, 0), (4, 0)):
            cmds.setKeyframe(plug, time=t, value=value, itt="linear", ott="linear")

    for grid, percent, part in ((1, 0, None), (2, 50, None), (11, 99, d.region(sheet, "faces", [0,1]))):
        def read():
            return d.scan(sheet, 0, 4, subdivisions=grid, interval_percent=percent, region=part)
        width(1, .5)
        width(4, .75)
        cmds.currentTime(1)
        cmds.select(sheet)
        report = read()
        width(1, 1.)
        current = read()
        end = len(current["rows"])-1
        assert report["rows"][end]["stages"]["final"]["stretchFace"] == 0
        assert current["rows"][end]["stages"]["final"]["stretchFace"] == 1
        assert report["rows"][0]["sampleKey"] != current["rows"][0]["sampleKey"]
        assert all(a["sampleKey"] == b["sampleKey"]
                   for a,b in zip(report["rows"][-3:], current["rows"][-3:]))
        before = snapshot()
        rejected(lambda: d.locate(report, end, "final", "stretchFace"))
        rejected(lambda: d.verify(report, -1))
        assert before == snapshot()
        # Speed only depends on the local samples, which are still current.
        d.locate(report, end, "final", "speed")
        assert d.locate(current, -1, "final", "stretchFace") == [shape+".f[1]"]
        assert abs(cmds.currentTime(q=True)-current["rows"][end]["frame"]) < 1.e-6


def check_regions():
    from pyrrha_physics import display_scan as d
    diagonal()
    cmds.select("BD.f[1]")
    before = snapshot()
    part = d.selected_region("BD")
    assert part == d.region("BD", "faces", [1])
    one = d.scan("BD", 0, 1, ["BDProbe"], region=part, subdivisions=2)
    hit = one["rows"][0]["stages"]["final"]
    assert hit["nearest"]["touching"] == 1 and hit["nearest"]["face"] == 1
    assert hit["triangles"] == 1 and hit["vertices"] == 3 and hit["totalVertices"] == 4
    assert hit["stretchFace"] == 1 and before == snapshot()
    d.locate(one, 1, "final", "nearest")
    assert cmds.currentTime(q=True) == .5 and ".f[1]" in cmds.ls(sl=True)[0]
    rejected(lambda: d.scan("AC", 0, 1, region=part))
    for bad in ([], [-1], [True], [2], [1.]):
        rejected(lambda: d.region("BD", "faces", bad))
    for invalid in (dict(part, topology="0"*64), dict(part, ids=[]), dict(part, identity="other")):
        rejected(lambda: d.scan("BD", 0, 1, region=invalid))
    cmds.select("AC.f[0]", "BD.f[1]")
    rejected(lambda: d.selected_region("AC"))
    cmds.select("BD.e[0]")
    rejected(lambda: d.selected_region("BD"))
    cmds.select("BD")
    rejected(lambda: d.selected_region("BD"))
    cmds.select(clear=True)
    rejected(lambda: d.selected_region("BD"))
    live = d.region("Quad", "faces", [0])
    assert d.scan("Quad", 0, 0, region=live)["rows"][0]["stages"]["final"]["triangles"] == 2
    cmds.polyTriangulate("Quad", ch=False)
    rejected(lambda: d.scan("Quad", 0, 0, region=live))
    # Same name and topology on a different node must not revive old component IDs.
    old = cmds.rename("BD", "OldBD")
    cmds.duplicate(old, name="BD")
    rejected(lambda: d.scan("BD", 0, 0, region=part))

    cmds.file(new=True, force=True)
    points = [(0,0,0),(3,0,0),(0,3,0), (6,0,0),(9,0,0),(6,3,0),
              (.5,.5,-1.),(.5,1.,1.),(1.,.5,1.)]
    mesh = om.MFnMesh().create(om.MPointArray(points), [3,3,3], list(range(9)))
    name = cmds.rename(om.MFnDagNode(mesh).fullPathName(), "Peaks")
    node = d.shape(name)
    for vertex, frame, distance in ((0,2,.8),(5,5,.2)):
        plug = "{}.pnts[{}].pntz".format(node,vertex)
        for t,v in [(0,0.),(frame-1,0.),(frame,distance),(frame+1,0.),(7,0.)]:
            cmds.setKeyframe(plug,time=t,value=v)
    cmds.currentTime(1)
    cmds.select("Peaks.vtx[5]")
    before = snapshot()
    chosen = d.selected_region(name)
    assert chosen["kind"] == "vertices" and chosen["ids"] == [5]
    whole = d.scan(name, 0, 7, self_check=True)
    sub = d.scan(name, 0, 7, region=chosen, self_check=True)
    assert d.worst(whole,"final","jump") == 2 and d.worst(sub,"final","jump") == 5
    at5 = sub["rows"][5]["stages"]["final"]
    assert at5["jump"]["vertex"] == 5 and abs(at5["jump"]["mm"]-4.) < .001
    assert at5["jump"]["count"] == 1 and at5["selfPairs"] == 0
    cross = d.scan(name, 0, 0, region=d.region(name,"faces",[2]), self_check=True)
    root = cross["rows"][0]["stages"]["final"]
    assert root["selfPair"] == [2,0] and root["selfPairs"] == 1 and root["selfFaces"] == 2
    assert before == snapshot()
    d.locate(sub,5,"final","jump")
    assert cmds.currentTime(q=True) == 5 and ".vtx[5]" in cmds.ls(sl=True)[0]


def wrapped_scene():
    swatch()
    cloth = cmds.pyrCreateCloth()
    target = cmds.polyPlane(n="Skinned", sx=2, sy=1, width=8, height=8)[0]
    cmds.setAttr(target+".translateY", 10)
    cmds.select(target)
    wrap = cmds.pyrBindWrap(cloth=cloth)
    a, src = body("Floor", 31.96)
    cmds.pyrSetWrapContacts(node=wrap, mode="correct", surface=a, gapMm=1, limitMm=3)
    from uuid import uuid4
    cmds.pyrAttachCache(diagnostic(uuid4().hex))
    return cloth, target, wrap, wrapped(wrap), src


def test(project):
    from pyrrha_physics import display_scan as d
    check_diagonals()
    check_stretch_baseline()
    check_obstacles()
    check_regions()
    cloth, target, wrap, result, floor = wrapped_scene()
    def read():
        return (snapshot(), cmds.getAttr(wrap+".contactMode"), cmds.getAttr(wrap+".weights"),
                cmds.getAttr(only("pyrCache")+".manifestPath"), cmds.getAttr(wrap+".outStatus"))
    before = read()
    data = d.scan(result, 1, 3, [floor], wrap=wrap, self_check=True)
    at3 = data["rows"][2]["stages"]
    assert data["rows"][2]["correction"] == "adjusted"
    assert all(r["playback"][0]["frame"] == r["frame"] for r in data["rows"])
    assert d.playback_grid(result, 1) == 1
    fine = d.scan(result, 1, 2, subdivisions=128)
    assert len(fine["rows"]) == 129 and fine["rows"][127]["playback"][0]["frame"] == 1
    assert fine["rows"][128]["playback"][0]["frame"] == 2
    rejected(lambda: d.scan(result, 1, 2, subdivisions=129))
    rejected(lambda: d.scan(result, 1, 33, subdivisions=128))
    tail = d.scan(result, 1, 3, [floor], wrap=wrap, subdivisions=6, interval_percent=99)
    assert len(tail["rows"]) == 12
    for i, r in enumerate(tail["rows"]):
        assert abs(r["frame"] - (1 + (i+.99)/6)) < 1.e-8
        assert r["playback"][0]["frame"] == 1 + i//6
    d.verify(tail, 11)
    assert at3["raw"]["nearest"]["near"] == 4 and at3["corrected"]["nearest"]["near"] == 0
    assert at3["final"]["nearest"]["mm"] >= 1.
    assert .6 < at3["corrected"]["offset"]["mm"] < .61
    assert at3["final"]["offset"]["mm"] < .001
    assert .6 < data["rows"][1]["stages"]["corrected"]["added"]["mm"] < .61
    assert data["rows"][2]["surfaceChecks"] < 5
    region = d.region(result, "faces", [1])
    part = d.scan(result, 1, 3, [floor], wrap=wrap, region=region)
    sections = part["rows"][2]["stages"]
    assert set(sections) == {"input","raw","corrected","final"}
    assert sections["raw"]["nearest"]["near"] == 2 and sections["raw"]["nearest"]["face"] == 1
    assert sections["corrected"]["nearest"]["near"] == 0
    assert all(s["vertices"] == 4 and s["totalVertices"] == 6 for s in sections.values())
    d.verify(part, 2)
    assert before == read()
    for stage in ("sim","input","raw","corrected","final"):
        assert d.point_source(wrap, result, stage)
        d.verify(data, 2)
    other = cmds.polyPlane(n="Second",sx=3,sy=1,width=8,height=8)[0]
    cmds.setAttr(other+".translateY", 10)
    cmds.select(other)
    peer = wrapped(cmds.pyrBindWrap(cloth=cloth))
    group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="PatchSG")
    cmds.sets(peer+".f[0]", edit=True, forceElement=group)
    assert cmds.listConnections(peer+".inMesh", source=True, destination=False, type="groupParts")
    rejected(lambda: cmds.pyrSetWrapContacts(node=wrap, mode="inspect", surface=peer))
    before = read()
    pair = d.scan(result, 1, 3, [peer], wrap=wrap)
    assert pair["rows"][0]["stages"]["final"]["nearest"]["touching"] == 4
    assert [[s["surface"],s["frame"]] for s in pair["rows"][0]["playback"]] == [[-1,1],[0,1]]
    assert before == read()
    cmds.setAttr(wrap+".weights", [0,1,1,1,1,1], type="doubleArray")
    cmds.setAttr("Floor.ty", 9.96)
    locked = d.scan(result, 1, 1, [floor], wrap=wrap)
    assert locked["rows"][0]["correction"] == "locked"
    assert locked["rows"][0]["stages"]["final"]["locked"]["mm"] == 0
    cmds.pyrSetWrapContacts(node=wrap, mode="off")
    animate(target+".tx", 1, 3, 3.)
    animate(target+".ry", 1, 3, 12.)
    before = read()
    moving = d.scan(result, 1, 3, wrap=wrap, subdivisions=2)
    for r in moving["rows"]:
        assert r["stages"]["final"]["locked"]["mm"] < .01
    for index in (0,1):
        part = d.scan(result, 1, 3, wrap=wrap, subdivisions=2, region=d.region(result, "vertices", [index]))
        for row in part["rows"]:
            locked = row["stages"]["final"]["locked"]
            if index:
                assert locked is None
            else:
                assert locked["count"] == 1 and locked["vertex"] == 0 and locked["mm"] < .01
    assert before == read()


if __name__ == "__main__":
    run(test)
