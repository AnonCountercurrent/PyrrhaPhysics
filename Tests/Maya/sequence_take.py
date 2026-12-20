"""Capture both an existing simulation and its checked display as portable sequences."""
import argparse
from array import array
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from maya import cmds, standalone

from fixture import only, output
from wrap import original, points, shape, wrapped


def snapshot():
    return [cmds.currentTime(q=True),cmds.ls(sl=True,long=True,flatten=True),
            cmds.undoInfo(q=True,undoName=True),cmds.file(q=True,modified=True),
            cmds.getAttr(only("pyrWrap")+".bindingHash"),
            cmds.getAttr(only("pyrCache")+".manifestPath"),
            sorted(cmds.ls(uuid=True))]


def world(path):
    return array("d",(p[k]*0.01 for p in points(path) for k in range(3)))


def run(project,checked):
    from pyrrha_physics import sequence
    info = json.loads((project/"data"/checked/"contact.json").read_bytes())
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file((project/info["scene"]).as_posix(),open=True,force=True)
    cloth = only("pyrCloth")
    wrap = only("pyrWrap")
    out = output()
    display = wrapped(wrap)
    raw = original(wrap)
    input_mesh = cmds.listConnections(cloth+".inMesh",shapes=True,s=True,d=False)[0]
    job = json.loads((project/cmds.getAttr(only("pyrCache")+".manifestPath")).read_bytes())
    assert job["backend"]=="uipc.cuda" and job["startFrame"]==0
    folder = project/"data"/("Sequence_"+uuid4().hex[:12])
    folder.mkdir()
    cmds.currentTime(50.375)
    cmds.select(display+".vtx[2:6]")
    sample = snapshot()
    report = dict(checked=checked,job=job["jobId"],targets={})
    for node,kind,space in ((cloth,"simulation","world"),(wrap,"wrap","object")):
        start = time.perf_counter()
        path = sequence.export(node,space=space,include_bind_pose=True)
        elapsed = time.perf_counter()-start
        assert snapshot()==sample
        data = json.loads(path.read_bytes())
        assert data["source"]["jobId"]==job["jobId"] and data["source"]["inputHash"]==job["inputHash"]
        assert data["sampleCount"]==job["endFrame"]+2
        assert data["target"]["kind"]==kind and data["mesh"]["missingUvCorners"]==0
        assert data["mesh"]["uvCount"]>data["mesh"]["vertexCount"]
        report["targets"][kind]=dict(path=path.relative_to(project).as_posix(),seconds=elapsed,
                                     bytes=sum(f.stat().st_size for f in path.parent.iterdir()))
        print(kind,path.parent.name,"seconds",elapsed,"vertices",data["mesh"]["vertexCount"],flush=True)
    # Reference values use Maya's normal current-time evaluation and world
    # points on the DAG. They do not use the exporter or its DG contexts.
    cmds.currentTime(0)
    with (folder/"maya.bin").open("xb") as file:
        world(input_mesh).tofile(file)
        world(raw).tofile(file)
        for t in range(job["endFrame"]+1):
            cmds.currentTime(t)
            world(out).tofile(file)
            world(display).tofile(file)
    for name,mesh in (("simulation",out),("wrap",display)):
        fn = shape(mesh)
        u,v = fn.getUVs()
        counts,ids = fn.getVertices()
        assignments = fn.getAssignedUVs()[1]
        with (folder/(name+"-uv.bin")).open("xb") as file:
            array("I",counts).tofile(file)
            array("I",ids).tofile(file)
            array("I",assignments).tofile(file)
            array("f",(x for pair in zip(u,v) for x in pair)).tofile(file)
    (folder/"take.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print("CAPTURED",folder.name,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checked")
    parser.add_argument("--project",default=os.environ.get("PYRRHA_TEST_PROJECT"))
    args = parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(Path(args.project).resolve(),args.checked)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
