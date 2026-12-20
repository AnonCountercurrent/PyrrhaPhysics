"""Build and verify a four-version, animated garment demo in a disposable Maya project.

Run from Maya 2022 mayapy with a staged module and PYRRHA_TEST_PROJECT set.
Every invocation creates a new directory for its scenes, report and measurements.
"""
import argparse
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om

from fixture import only
from hem_rig import build, bind, brush_hits, dag
from hem_metrics import compare, xyz
from contact_records import records as check_surfaces
from tasks import wait_for
from performance import Timings

LABELS = dict(rest="00_Free", lift="01_Release85", later="02_Release90", wider="03_Wide")


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def stage_camera():
    cmds.setAttr("persp.translate", 90, 133, 346)
    cmds.setAttr("persp.rotate", -3.25, 14.58, 0)
    cmds.setAttr("persp.focalLength", 55)
    cmds.setAttr("front.translateY", 113)
    cmds.setAttr("front.orthographicWidth", 221)
    cmds.setAttr("Pelvis.visibility", False)
    cmds.setAttr("Left_Grip.visibility", False)
    cmds.setAttr("Right_Grip.visibility", False)


def verify_playback(path, rig, ctl, job, summary):
    from pyrrha_physics import scene
    cmds.file(new=True, force=True)
    cmds.file(path.as_posix(), open=True, force=True)
    if cmds.objExists("Left_Grab"):
        assert scene.target_for("Left_Grab").endswith("|Left_Grip")
        assert scene.target_for("Right_Grab").endswith("|Right_Grip")
    ctl.start(compare=True, physics=True)
    wait_for(ctl, 180000)
    doc = scene.read_json(job/"result.json")
    mas = cmds.getAttr(only("pyrSolver")+".femPreconditioner") == 1
    assert doc["schemaVersion"] == (6 if mas else 5)
    assert doc["physics"]["solver"].get("femPreconditioner","diag") == ("mas" if mas else "diag")
    fields = doc["physics"]
    assert fields["gravityY"] == -9.81 and fields["selfContact"] is True
    assert fields["solver"]["linearRelativeTolerance"] == 1e-7
    assert all(driver["friction"] == 0.35 for driver in fields["colliders"])
    assert ctl.phase == "checked" and ctl.fingerprint == doc["inputHash"], (ctl.phase,ctl.message,ctl.fingerprint)
    data = (job/doc["positions"]["path"]).read_bytes()
    n = doc["vertexCount"]
    mesh = dag(rig["shape"])
    cache = only("pyrCache")
    peak = 0
    for frame in list(range(121)) + [87,20,60,0,120,60]:
        cmds.currentTime(frame)
        points = om.MFnMesh(mesh).getPoints(om.MSpace.kWorld)
        assert len(points) == n and cmds.getAttr(cache+".outStatus") == "cache"
        for i,point in enumerate(points):
            x,y,z = xyz(data,frame*n+i)
            peak = max(peak, abs(x-point.x*0.01), abs(y-point.y*0.01), abs(z-point.z*0.01))
    assert peak < 1e-6, peak
    summary["max_playback_component_mm"] = 1000*peak
    summary["reopened_hash"] = ctl.fingerprint


def run(project, count, spacing, substeps, segments=1, pair=False, method="diag", minimum_mm=0):
    from pyrrha_physics import tasks, scene
    if not (project/"workspace.mel").is_file():
        raise ValueError("Specify a disposable Maya project.")
    cmds.workspace(project.as_posix(), openWorkspace=True)
    stem = "HemLift_" + uuid4().hex[:12]
    data = project/"data"/stem
    scenes = project/"scenes"/stem
    for folder in (data,scenes):
        folder.mkdir(parents=True)
    print("Demo",stem,flush=True)
    setup = time.perf_counter()
    rig = build(count=count, spacing=spacing, substeps=substeps, segments=segments, minimum_mm=minimum_mm)
    cmds.setAttr(rig["solver"]+".femPreconditioner", int(method=="mas"))
    stage_camera()
    meta = scene.validate(physics=True)
    meta.update(id=stem, substeps=substeps, hem=rig["hem"], opposite=rig["opposite"],
                count=count, spacing_cm=spacing, segments=segments, method=method, versions={},
                build_seconds=time.perf_counter()-setup, base_vertices=rig["refinement"].size)
    print(meta["vertices"], "vertices",meta["triangles"],"triangles",flush=True)
    ref = rig["refinement"]
    mapping = dict(segments=segments,parent=ref.barycentric)
    if minimum_mm:
        from graded import check_map, altitude
        check_map(ref)
        smallest = 10*min(altitude([rig["points"][i] for i in face]) for face in ref.faces)
        assert smallest>=minimum_mm-1e-6
        meta.update(minimum_mm=minimum_mm,measured_mm=smallest,refinement=ref.stats)
        mapping.update(base=ref.base_faces,cells=ref.cells)
        print("Smallest altitude",smallest,"mm, edges",ref.stats,flush=True)
    (data/"mapping.json").write_text(json.dumps(mapping,separators=(",",":")),encoding="ascii")
    names = {cmds.ls(node,uuid=True)[0]: name for name,node in rig["colliders"].items()}
    meta["colliders"] = names
    ctl = tasks.instance()
    jobs = {}
    paths = {}

    def mount(name):
        cmds.pyrAttachCache((jobs[name]/"result.json").relative_to(project).as_posix(),cloth=rig["cloth"])

    def solve(name, frame):
        old = cmds.getAttr(only("pyrCache")+".manifestPath")
        paths[name] = scenes/(LABELS[name]+".mb")
        info = dict(scene=paths[name].relative_to(project).as_posix())
        meta["versions"][name] = info
        (data/name).mkdir()
        with Timings(ctl, data/name, info):
            ctl.start(physics=True)
            jobs[name] = ctl.directory
            info["job"] = ctl.directory.name
            print(name, ctl.directory.name, flush=True)
            write(data/"demo.json",meta)
            wait_for(ctl,3600000)
        info["phase"] = ctl.phase
        info["message"] = ctl.message
        write(data/"demo.json",meta)
        assert ctl.phase == "complete",(ctl.phase,ctl.message)
        info["contact_bytes"] = check_surfaces(ctl.directory)
        assert cmds.getAttr(only("pyrCache")+".manifestPath")==old
        mount(name)
        cmds.currentTime(frame)
        cmds.select(clear=True)
        cmds.file(rename=paths[name].as_posix())
        cmds.file(save=True,type="mayaBinary",force=True)
        print("Saved",name,round(info["capture_and_solve_seconds"],3),flush=True)

    solve("rest",20)
    left,right = bind(rig)
    meta["grip"] = cmds.ls(left,uuid=True)[0]
    meta["other"] = cmds.ls(right,uuid=True)[0]
    original = cmds.getAttr(left+".weights")
    offsets = cmds.getAttr(left+".bindPositions")
    solve("lift",60)
    if not pair:
        cmds.keyframe(left+".strength", edit=True,relative=True,time=(80,85),timeChange=5)
        assert original == cmds.getAttr(left+".weights")
        solve("later",87)
        cmds.keyframe(left+".strength", edit=True,relative=True,time=(85,90), timeChange=-5)
        mount("lift")
        cmds.currentTime(20)
        cmds.pyrBrushStroke(node=left, mode="replace", radiusCm=10.5, value=1, hardness=0.36,
                            dabHit=brush_hits(rig["faces"],rig["hem"]))
        updated = cmds.getAttr(left+".weights")
        assert original != updated
        cmds.undo()
        assert cmds.getAttr(left+".weights") == original
        cmds.redo()
        assert cmds.getAttr(left+".weights") == updated and offsets == cmds.getAttr(left+".bindPositions")
        solve("wider",60)
    report = compare(jobs,meta["grip"],meta["other"],rig["hem"][0],names)
    write(data/"metrics.json",report)
    cmds.currentTime(87)
    cmds.select(left)
    for key in (("lift","rest","lift") if pair else ("lift","later","wider","lift")):
        mount(key)
        assert cmds.ls(sl=True)==[left] and cmds.currentTime(query=True)==87
        observed = cmds.pointPosition(rig["shape"]+".vtx[{}]".format(rig["hem"][0]),world=True)[1]
        assert abs(observed-report[key]["hem_y_cm"][87])<0.0001
    for key in jobs:
        verify_playback(paths[key], rig, ctl, jobs[key], meta["versions"][key])
        print("Verified",key,flush=True)
        write(data/"demo.json",meta)
    meta["verified"] = True
    write(data/"demo.json",meta)
    print("PASS",scenes,flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project",default=os.environ.get("PYRRHA_TEST_PROJECT"))
    parser.add_argument("--count", type=int, default=36)
    parser.add_argument("--spacing", type=float, default=3.2)
    parser.add_argument("--substeps", type=int, default=6)
    parser.add_argument("--segments", type=int, default=1)
    parser.add_argument("--method", choices=("diag","mas"), default="diag")
    parser.add_argument("--minimum-mm",type=float,default=0,
                        help="Use conforming midpoint splits and enforce this minimum triangle altitude")
    parser.add_argument("--pair", action="store_true", help="Only free fall and release at 85")
    args = parser.parse_args()
    if not args.project:
        parser.error("Set PYRRHA_TEST_PROJECT or pass --project")
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(Path(args.project).resolve(),args.count,args.spacing,args.substeps,args.segments,args.pair,args.method,args.minimum_mm)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
