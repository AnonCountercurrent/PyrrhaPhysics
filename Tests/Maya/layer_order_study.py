"""Read-only captured-line preview. Focus one requested pair of local input faces and restore Maya."""
from contextlib import contextmanager
import hashlib
import json
import struct
import os
from pathlib import Path
import subprocess
import sys

from maya import cmds, standalone
from maya.api import OpenMaya as om

from fixture import maya_directory
from garments import shape
from tunic_rig import fixture, uid


@contextmanager
def focus(report, region, ray):
    """Select matching material faces on the current frame without moving time."""
    from pyrrha_physics import scene
    old = om.MGlobal.getActiveSelectionList()
    targets = []
    try:
        values = report["regions"][region]["lines"][ray]
        if values["state"] not in ("ordered", "reversed"):
            raise ValueError("No unique transverse intersection")
        for key in ("inner","outer"):
            value = values[key]
            cloth, = [n for n in cmds.ls(type="pyrCloth") if uid(n)==value["id"]]
            node = shape(scene.cache_for(cloth))
            selection = om.MSelectionList()
            selection.add(node)
            mesh = om.MFnMesh(selection.getDagPath(0))
            counts, ids = mesh.getTriangles()
            digest = hashlib.sha256(struct.pack("<I", mesh.numVertices))
            digest.update(struct.pack("<{}I".format(len(ids)), *ids))
            if value["id"] != report[key] or digest.hexdigest() != report[key+"Topology"]:
                raise ValueError("Garment identity or topology changed")
            hit, = value["hits"]
            index = hit["face"]
            if list(ids[3*index:3*index+3]) != hit["vertices"]:
                raise ValueError("Face topology changed")
            # Maya's triangulation order is face-local even on polygon meshes.
            offsets = 0
            for face,count in enumerate(counts):
                if offsets <= index < offsets+count:
                    targets.append(node+".f[{}]".format(face))
                    break
                offsets += count
            else:
                raise ValueError("Missing Maya polygon")
        chosen = om.MSelectionList()
        for name in targets:
            chosen.add(name)
        om.MGlobal.setActiveSelectionList(chosen)
        yield targets
    finally:
        om.MGlobal.setActiveSelectionList(old)


def exercise(value, region):
    before = cmds.ls(sl=True,long=True),cmds.currentTime(q=True),cmds.file(q=True,modified=True)
    with focus(value,region,0) as locators:
        assert len(locators)==2 and cmds.currentTime(q=True)==before[1]
        assert len(cmds.ls(sl=True))==2
    assert before == (cmds.ls(sl=True,long=True),cmds.currentTime(q=True),cmds.file(q=True,modified=True))
    try:
        with focus(value,region,0):
            raise InterruptedError("Interrupted focus")
    except InterruptedError:
        pass
    else:
        raise AssertionError("Cancellation missing")
    assert before == (cmds.ls(sl=True,long=True),cmds.currentTime(q=True),cmds.file(q=True,modified=True))
    for stale in (dict(value, outerTopology="outdated"), dict(value, inner="wrong garment")):
        try:
            with focus(stale,region,0):
                raise AssertionError("Stale result selected")
        except ValueError as error:
            assert "identity or topology" in str(error)
        assert before == (cmds.ls(sl=True,long=True),cmds.currentTime(q=True),cmds.file(q=True,modified=True))
    return locators


def capture(project, build):
    from pyrrha_physics import layer_capture
    scene = project/"scenes/layers.mb"
    dest = project.parent/"order.json"
    if scene.exists() or dest.exists():
        raise FileExistsError("Use a new test project")
    garments, info = fixture(end=12)
    assert info["clear"]
    ids = [uid(g["cloth"]) for g in garments]
    take = layer_capture.Capture(*(g["cloth"] for g in garments), compare=False)
    take.begin()
    try:
        while not take.advance():
            pass
        take.submit()
    except Exception:
        take.abort()
        raise
    cmds.currentTime(6)
    cmds.select(garments[1]["shape"],replace=True)
    cmds.file(rename=scene.as_posix())
    cmds.file(save=True,type="mayaBinary",force=True)
    paths = [project/"cache/pyrrha"/j/"job.json" for j in take.jobs]
    samples = []
    for y in (800,850,980,1190,1300,1430,1480):
        for side in (-1,1):
            samples.append(dict(centerMm=[6.,y,side*130.],normal=[0.,0.,side],axis=[1.,0.,0.],
                                halfLengthMm=80.,offsetMm=6.))
    doc = dict(schema="study.order.1",inner=ids[1],layers=[dict(job=str(p)) for p in paths],regions=samples)
    src = project.parent/"request.json"
    with src.open("x",encoding="utf8") as f:
        json.dump(doc,f)
    before = cmds.ls(sl=True,long=True),cmds.currentTime(q=True),cmds.file(q=True,modified=True)
    subprocess.run([str(build/"Release/PyrrhaLayerOrder.exe"),str(src),str(dest)],
                   creationflags=subprocess.CREATE_NO_WINDOW,check=True)
    assert before == (cmds.ls(sl=True,long=True),cmds.currentTime(q=True),cmds.file(q=True,modified=True))
    value = json.loads(dest.read_bytes())
    good = [i for i,r in enumerate(value["regions"]) if r["state"]=="ordered"]
    assert good and any(r["state"]=="uncertain" for r in value["regions"])
    marks = exercise(value,good[0])
    cmds.file(scene.as_posix(),open=True,force=True)
    assert marks == exercise(value,good[0])
    print("Restored selection, time and dirty state on focus and cancel, including reopen",marks)
    with (project.parent/"focus.json").open("x") as f:
        json.dump(dict(jobs=take.jobs,ids=ids,regions=good,polygons=marks),f,indent=2)


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        import pyrrha_physics as pp
        pp.load_plugin()
        capture(maya_directory(Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()),Path(sys.argv[1]).resolve())
    finally:
        standalone.uninitialize()
