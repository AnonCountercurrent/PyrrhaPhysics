"""Read actual Maya face-varying normals and the original skinned receiver."""
from array import array
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from maya import cmds,standalone
from maya.api import OpenMaya as om

from fixture import only,output
from wrap import shape,original,wrapped


def save(folder,name,values,fields,kind="f"):
    path = folder/(name+".bin")
    raw = array(kind,(row[i] for row in values for i in range(fields)))
    if sys.byteorder!="little":
        raw.byteswap()
    data = raw.tobytes()
    path.write_bytes(data)
    return sha256(data).hexdigest()


def read_geometry(folder,key,mesh,layout,reference=None):
    fn = shape(mesh)
    world = om.MSpace.kWorld
    counts,ids = fn.getVertices()
    assert array("I",counts)==layout.counts and array("I",ids)==layout.corners
    assert min(counts)==max(counts)==3
    assert array("I",fn.getAssignedUVs(layout.uv_set)[1])==layout.uv_ids
    assert array("f",(x for uv in zip(*fn.getUVs(layout.uv_set)) for x in uv))==layout.uv
    positions = fn.getPoints(world)
    if reference is not None:
        assert array("I",fn.getTriangleOffsets()[1])==reference.triangles
        points = array("d",(p[i]*0.01 for p in positions for i in range(3)))
        assert points==reference.world(),mesh
    normal = fn.getNormals(world)
    normal_ids = fn.getNormalIds()[1]
    assert len(normal_ids)==len(ids)
    files = {
        "pointsCm":save(folder,key+"-pointsCm",positions,3,"d"),
        "normals":save(folder,key+"-normals",(normal[i] for i in normal_ids),3)}
    if key!="high":
        tangent = fn.getTangents(world,layout.uv_set)
        across = fn.getBinormals(world,layout.uv_set)
        assert len(tangent)==len(across)==len(ids)
        for i in range(0,len(ids),61):
            face = i//3
            assert (fn.getFaceVertexTangent(face,ids[i],world,layout.uv_set)-om.MVector(*tangent[i])).length()<1e-5
            assert (fn.getFaceVertexBinormal(face,ids[i],world,layout.uv_set)-om.MVector(*across[i])).length()<1e-5
            assert (fn.getFaceVertexNormal(face,ids[i],world)-om.MVector(*normal[normal_ids[i]])).length()<1e-5
        files["tangent"] = save(folder,key+"-tangent",tangent,3)
        files["across"] = save(folder,key+"-across",across,3)
    return files


def measure(project,args):
    from pyrrha_sequence import Sequence
    root = project/"data"
    high,low = [Sequence(root/"pyrrha"/"sequences"/uid) for uid in (args.high,args.low)]
    assert high.info["source"]==low.info["source"]
    assert high.info["target"]["kind"]=="simulation" and low.info["target"]["kind"]=="wrap"
    assert high.frames==low.frames
    scene = root/args.checked/"contact.json"
    meta = json.loads(scene.read_bytes())
    folder = root/("PoseAudit_"+uuid4().hex[:12])
    folder.mkdir()
    print("Report",folder,flush=True)
    cmds.workspace(project.as_posix(),openWorkspace=True)
    path = project/meta["scene"]
    prior = sha256(path.read_bytes()).hexdigest()
    cmds.file(path.as_posix(),open=True,force=True)
    node = only("pyrWrap")
    inputs = {"skin":original(node),"low":wrapped(node),"high":output()}
    for mesh,uid in zip(inputs.values(),[low.info["target"]["inputId"],
                                         low.info["target"]["resultId"],high.info["target"]["resultId"]]):
        assert cmds.ls(mesh,uuid=True)==[uid]
    assert cmds.ls(node,uuid=True)==[low.info["target"]["wrapId"]]
    assert cmds.getAttr(node+".bindingHash")==low.info["target"]["bindingHash"]
    assert Path(cmds.getAttr(only("pyrCache")+".manifestPath")).parent.name==high.info["source"]["jobId"]
    report = dict(high=args.high,low=args.low,checked=args.checked,job=high.info["source"]["jobId"],
                  bind=low.info["bindFrame"],fps=high.info["fps"],frames=[],files={})
    for t in args.frames:
        cmds.currentTime(t)
        assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
        assert cmds.getAttr(node+".outContact") in ("clear","adjusted")
        dest = folder/str(t)
        dest.mkdir()
        files = {}
        for key,name in inputs.items():
            layout = high if key=="high" else low
            sample = layout.frame(t) if key!="skin" else None
            files[key] = read_geometry(dest,key,name,layout.mesh,sample)
        report["files"][t] = files
        report["frames"].append(t)
    assert sha256(path.read_bytes()).hexdigest()==prior
    (folder/"reference.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print("PASS",folder.name,len(report["frames"]),"frames",flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checked")
    parser.add_argument("high")
    parser.add_argument("low")
    parser.add_argument("--project",default=os.environ.get("PYRRHA_TEST_PROJECT"))
    parser.add_argument("--frames",type=int,nargs="+",default=[0,20,25,40,55,60,80,85,87,90,96,120])
    config = parser.parse_args()
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        measure(Path(config.project).resolve(),config)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
