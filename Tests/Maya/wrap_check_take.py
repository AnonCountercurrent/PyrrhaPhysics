"""Verify contact on actual, independently skinned display surfaces in Maya."""
import argparse
from array import array
from collections import Counter
import json
import os
from pathlib import Path
import random
import statistics
import time
from uuid import uuid4

from maya import cmds, standalone

from fixture import only
from wrap import wrapped, points, properties, shape
from wrap_contacts import state


def write(path, data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")


def topology(mesh):
    fn = shape(mesh)
    return dict(id=cmds.ls(mesh,uuid=True)[0], vertices=fn.numVertices,
                indices=list(fn.getTriangles()[1]))


def positions(mesh):
    return array("d",(p[k]*0.01 for p in points(mesh) for k in range(3)))


def run(project,source,limit):
    verified = json.loads((project/"data"/source/"wrap.json").read_bytes())
    assert verified["verified"]
    cmds.workspace(project.as_posix(),openWorkspace=True)
    identifier = "Checked_"+uuid4().hex[:12]
    data = project/"data"/identifier
    scenes = project/"scenes"/identifier
    for folder in (data,scenes):
        folder.mkdir()
    print("Checking",identifier,flush=True)
    cmds.file((project/verified["scene"]).as_posix(),open=True,force=True)
    node = only("pyrWrap")
    target = wrapped(node)
    props = properties(target)
    frames = list(range(121))
    random.Random(3701).shuffle(frames)
    def configure(mode):
        return cmds.pyrSetWrapContacts(node=node,mode=mode,**({"limitMm":limit} if mode=="correct" else {}))

    assert configure("inspect")==2
    obstacles = [cmds.listConnections(node+".obstacleMesh[{}]".format(i),
                                       s=True,d=False,shapes=True)[0] for i in range(2)]
    meshes = [target]+obstacles
    metadata = [topology(mesh) for mesh in meshes]
    reports = {}
    raw = {}
    for t in frames:
        cmds.currentTime(t)
        reports[t] = {"original":state(node)}
        raw[t] = positions(target)
    print("Before",Counter(r["original"]["state"] for r in reports.values()),flush=True)
    configure("correct")
    cmds.currentTime(60)
    cmds.select(cmds.listRelatives(target,parent=True)[0])
    path = scenes/"Display.mb"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True,type="mayaBinary")
    cmds.file(new=True,force=True)
    cmds.file(path.as_posix(),open=True,force=True)
    assert cmds.getAttr(node+".bindingHash")==verified["binding"]
    assert properties(target)==props
    durations = []
    with (data/"actual.bin").open("xb") as stream:
        for t in frames:
            start = time.perf_counter()
            cmds.currentTime(t)
            xyz = positions(target)
            durations.append((time.perf_counter()-start)*1000)
            reports[t]["checked"] = check = state(node)
            assert [topology(mesh) for mesh in meshes]==metadata
            assert [m["id"] for m in metadata[1:]]==[r["id"] for r in check.get("bodies",[])],check
            assert check["state"] in ("clear","adjusted"),(t,check)
            assert check["maxMm"] <= limit
            if check["state"]=="clear":
                assert raw[t]==xyz
            for before,after in zip(reports[t]["original"]["bodies"],check["bodies"]):
                assert before["display"]==after["before"]
                assert after["display"]["lowerMm"]>=1
            for record in (raw[t],xyz,positions(meshes[1]),positions(meshes[2])):
                record.tofile(stream)
    configure("off")
    for t in [0,3,20,55,60,85,90,120]:
        cmds.currentTime(t)
        assert positions(target)==raw[t]
    result = dict(id=identifier,source=source,scene=path.relative_to(project).as_posix(),
                  order=frames,meshes=metadata,reports=reports,limit_mm=limit,
                  seek_ms=statistics.median(durations),p95_ms=sorted(durations)[int(len(durations)*0.95)])
    write(data/"contact.json",result)
    print("After",Counter(r["checked"]["state"] for r in reports.values()))
    print("PASS",data,result["seek_ms"],result["p95_ms"],flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--limit",type=float,default=5)
    parser.add_argument("--project",default=os.environ.get("PYRRHA_TEST_PROJECT"))
    args = parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(Path(args.project).resolve(),args.source,args.limit)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
