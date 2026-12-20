"""Check independent preview geometry, shading, lifetime and stale data."""
from array import array
import json
from math import floor, sqrt
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from clip_audit_test import prepare, issue, sliced
from fixture import expect_error, only, run
from pose_fit_test import xyz
from wrap import shape


def read_samples(folder):
    meta = json.loads((folder/"clip.json").read_bytes())
    n = meta["bytesPerFrame"]//4
    steps = meta["trajectory"]["substeps"]
    keys = array("f", (folder/"points.bin").read_bytes())
    extra = array("f", (folder/"substeps.bin").read_bytes()) if steps > 1 else array("f")
    rows = []
    for k in range(len(meta["intervals"])+1):
        idx = k//steps
        source, start = (keys, n*idx) if not k%steps else (extra, n*(k-idx-1))
        rows.append(source[start:start+n])
    return meta["request"]["firstFrame"], steps, rows


def expected(samples, time):
    first, steps, rows = samples
    value = (time-first)*steps
    k = int(floor(value))
    t = value-k
    if not t:
        return rows[k]
    return [(1-t)*a+t*b for a, b in zip(rows[k], rows[k+1])]


def error_mm(mesh, row):
    live = shape(mesh).getPoints(om.MSpace.kWorld)
    assert 3*len(live) == len(row)
    return max(sqrt(sum((p[j]*10.-row[3*i+j]*1000.)**2 for j in range(3)))
               for i, p in enumerate(live))


def layout(mesh):
    fn = shape(mesh)
    shaders, indices = fn.getConnectedShaders(0)
    assignments = [om.MFnDependencyNode(shaders[i]).name() for i in indices]
    return (tuple(fn.getVertices()[1]), tuple(assignments),
            {name:(tuple(fn.getAssignedUVs(name)[1]), tuple(map(tuple, fn.getUVs(name))))
             for name in fn.getUVSetNames()})


def status(scene, code):
    node = scene["reader"]
    state = cmds.getAttr(node+".outStatus")
    assert state.startswith(code), (state, code)
    ok = code == "clip"
    assert cmds.getAttr(node+".outValid") == ok
    assert cmds.getAttr(scene["shape"]+".visibility") == ok
    if not ok:
        assert cmds.polyEvaluate(scene["shape"], vertex=True) == 0, state
        for name in (node+".outMesh", scene["shape"]+".inMesh", scene["shape"]+".outMesh"):
            obj = om.MSelectionList().add(name).getPlug(0).asMObject()
            assert om.MFnMesh(obj).numVertices == 0, (state, name)


def check(scene, samples, frames, painted=True):
    for frame in frames:
        cmds.currentTime(frame, update=True)
        if not samples[0] <= frame <= samples[0]+(len(samples[2])-1)/samples[1]:
            status(scene, "outside")
            continue
        status(scene, "clip")
        error = error_mm(scene["shape"], expected(samples, frame))
        assert error <= .001, (error, frame)
        assert cmds.getAttr(scene["reader"]+".outErrorMm") <= .001
        if painted:
            assert layout(scene["shape"]) == layout(scene["receiver"])


def install(options):
    key = sliced(options, False)
    return json.loads(cmds.pyrPreviewFitClip(audit=key))


def test(project):
    tr, mesh, group, path = prepare(project)
    mat = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="Inset")
    cmds.sets(mesh+".f[8:29]", edit=True, forceElement=mat)
    options = issue(path, tr)
    folder = project/"data"/"pyrrha"/"fitClips"/options["clipId"]
    samples = read_samples(folder)
    create = cmds.pyrPreviewFitClip
    cmd = cmds.pyrCheckFitClip
    expect_error(lambda:create(audit=uuid4().hex))
    key = uuid4().hex
    cmd(begin=key, midpoints=True, **options)
    cmd(sample=key)
    expect_error(lambda:create(audit=key))
    cmd(begin=key, **options)
    for _ in range(17):
        cmd(sample=key)
    expect_error(lambda:create(audit=key))
    key = sliced(options, False)
    cmds.setAttr(group+".translateY", 3)
    expect_error(lambda:create(audit=key))
    cmds.setAttr(group+".translateY", 0)
    key = sliced(options, False)
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        expect_error(lambda:create(audit=key))
    finally:
        cmds.undoInfo(stateWithoutFlush=True)
    cmd(abort=key)
    assert not cmds.ls(type="pyrFitClip")
    cmds.currentTime(7)
    cmds.select(mesh+".vtx[3:6]", replace=True)
    selection = cmds.ls(sl=True, flatten=True, long=True)
    points, history, material = xyz(mesh), cmds.listHistory(mesh), layout(mesh)
    assert len(set(material[1])) == 2
    cmds.flushUndo()
    key = sliced(options, False)
    expect_error(lambda:create(audit=uuid4().hex))
    scene = json.loads(create(audit=key))
    assert scene["reader"] == only("pyrFitClip") and scene["status"] == "outside"
    status(scene, "outside")
    assert xyz(mesh) == points and layout(mesh) == material and cmds.listHistory(mesh) == history
    assert cmds.currentTime(q=True) == 7 and cmds.ls(sl=True, flatten=True, long=True) == selection
    expect_error(lambda:create(audit=key))
    for t in (-.375, 6.):
        cmds.undo()
        assert not cmds.ls(type="pyrFitClip") and not cmds.objExists(scene["transform"])
        assert cmds.listHistory(mesh) == history and layout(mesh) == material
        oma.MAnimControl.setCurrentTime(om.MTime(t, om.MTime.uiUnit()))
        cmds.redo()
        assert cmds.currentTime(q=True) == t
        status(scene, "clip" if t < 3 else "outside")
    expect_error(lambda:install(options))
    assert scene["reader"] == only("pyrFitClip")
    times = [3., 2.875, 1.375, -1., -1.01, 3.01, -.75, 0., .435, 2.5, 1.]
    check(scene, samples, times)
    node = scene["reader"]
    cmds.setAttr(node+".enabled", False)
    status(scene, "disabled")
    cmds.setAttr(node+".enabled", True)
    status(scene, "clip")
    cmds.setAttr(node+".manifestHash", "a"*64, type="string")
    status(scene, "invalid")
    cmds.setAttr(node+".manifestHash", options["manifestHash"], type="string")
    cmds.setAttr(scene["transform"]+".rotateZ", 23.)
    cmds.setAttr(scene["transform"]+".scaleY", .5)
    cmds.setAttr(scene["transform"]+".translateX", 2.)
    check(scene, samples, times)
    for part in ("clip.json", "clip.sha256", "points.bin", "substeps.bin"):
        f = folder/part
        raw = f.read_bytes()
        f.write_bytes(raw[:-1])
        cmds.currentTime(-.75)
        status(scene, "invalid")
        f.write_bytes(raw)
        cmds.currentTime(1.)
        status(scene, "clip")
    sub = folder/"substeps.bin"
    raw = sub.read_bytes()
    sub.write_bytes(bytes([raw[0]^1])+raw[1:])
    cmds.currentTime(-.875)
    status(scene, "invalid")
    sub.write_bytes(raw)
    cmds.currentTime(-.75)
    status(scene, "clip")

    elsewhere = project/"other"
    elsewhere.mkdir()
    (elsewhere/"workspace.mel").write_bytes((project/"workspace.mel").read_bytes())
    try:
        cmds.workspace(elsewhere.as_posix(), openWorkspace=True)
        status(scene, "invalid")
    finally:
        cmds.workspace(project.as_posix(), openWorkspace=True)
    status(scene, "clip")
    for extension, kind in (("mb", "mayaBinary"), ("ma", "mayaAscii")):
        file = (project/("Preview."+extension)).as_posix()
        cmds.file(rename=file)
        cmds.file(save=True, type=kind)
        cmds.file(new=True, force=True)
        cmds.file(file, open=True, force=True)
        assert cmds.getAttr(node+".manifestHash") == options["manifestHash"]
        assert scene["reader"] == only("pyrFitClip")
        check(scene, samples, times)

    other = cmds.polyPlane(sx=1, sy=2, constructionHistory=False)[0]
    wrong = cmds.listRelatives(other, shapes=True)[0]
    cmds.connectAttr(wrong+".outMesh", node+".inMesh", force=True)
    status(scene, "invalid")
    cmds.undo()
    status(scene, "clip")
    print("Passed checked preview playback, UVs, shaders, timing, invalidation, undo/redo and reopen.")


if __name__ == "__main__":
    run(test)
