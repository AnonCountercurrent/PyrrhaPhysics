"""Two skinned garments, one moving palm and a measured forearm pressure sweep."""
import argparse
import math
import re

from maya import cmds, standalone

from pressure_lift import horizontal_gap, OFFSET_CM
from pressure_rig import capsule, CLEAR_MM, HALF_LENGTH, location, motion, NORMAL, PHASES, POINT, RADIUS
from pressure_solve import stamp
from sleeve_solve import open_scene
from tunic_rig import fixture, grip, uid
from tunic_solve import Shot


def check_binding(shot):
    from pyrrha_physics import scene
    assert shot.report["grip"] == uid("Left_Grab")
    assert scene.target_for("Left_Grab").endswith("|Left_Grip")
    assert scene.constraints(shot.names()[0]) == ["Left_Grab"]
    assert not scene.constraints(shot.names()[1])
    assert {uid(n) for n in scene.colliders(True)} == set(shot.report["colliders"])
    for name in shot.names():
        node = scene.cache_for(name)
        assert cmds.getAttr(node+".outStatus") == "cache"
        assert cmds.getAttr(node+".layerGroup") == shot.report["drape"]


def setup(shot, args):
    from pyrrha_physics import layer_capture
    parts, _ = fixture(args.segments,args.substeps,120,True)
    arm = capsule()
    cmds.setAttr(arm+".translate",OFFSET_CM,*location(CLEAR_MM)[1:])
    cmds.setAttr("Palm.visibility", True)
    for node, strength in ((arm,args.strength), ("Palm",args.palm_strength)):
        cmds.select(node)
        contact = cmds.rename(cmds.pyrCreateCollider(),node+"_Contact")
        cmds.setAttr(contact+".driveStrength",strength)
        assert cmds.getAttr(contact+".driveStrength") == strength
        parts[0]["colliders"][node] = contact
    cmds.select(clear=True)
    x = horizontal_gap(args.substeps)
    goal = motion(CLEAR_MM,args.phases)
    check = layer_capture.inspect(*(g["cloth"] for g in parts))
    assert check["clear"] and check["colliders"] == 3
    shot.identify(parts,check)
    shot.report.update(originCm=POINT, axis=NORMAL, radiusCm=RADIUS, halfLengthCm=HALF_LENGTH,
                       openMm=CLEAR_MM, armXCm=OFFSET_CM, palmClearance=x)
    reference = shot.solve("Drape",20,gapMm=CLEAR_MM,grab=False,targetMm=goal)
    assert reference["phase"] == "complete", reference["message"]
    shot.report.update(grip=grip(parts[0]),drape=reference["job"],bound=shot.save("Bound",20))
    check_binding(shot)
    shot.checkpoint()


def reuse(shot, args):
    import json
    stem, digest = args.bound
    assert re.fullmatch("PressPair_[0-9a-f]{12}",stem) and re.fullmatch("[a-f0-9]{64}",digest)
    path = shot.project/"data"/stem/"shot.json"
    assert stamp(path)==digest
    data = json.loads(path.read_bytes())
    assert data["id"] == stem and data["complete"]
    workers = [data["workerSha256"], shot.report["workerSha256"]]
    if args.workers:
        assert args.workers == workers
    else:
        assert workers[0] == workers[1]
    shot.report.update(referenceWorkerSha256=workers[0])
    for key in ("segments","palm_strength"):
        assert data["settings"][key]==getattr(args,key)
    original = shot.project/"scenes"/stem/"Bound.mb"
    assert stamp(original)==data["bound"]["sceneSha256"]
    open_scene(original)
    for key in ("members", "colliders", "originCm", "axis", "radiusCm", "halfLengthCm",
                "openMm", "armXCm", "grip", "drape"):
        shot.report[key] = data[key]
    check_binding(shot)
    from pyrrha_physics import scene, layer_capture
    solver = scene.first("pyrSolver")
    cmds.setAttr(solver+".substeps",args.substeps)
    cmds.setAttr("Forearm_Contact.driveStrength",args.strength)
    x = horizontal_gap(args.substeps)
    check = layer_capture.inspect(*shot.names())
    assert check["clear"] and check["colliders"]==3
    assert [x["clothId"] for x in check["members"]] == [x["clothId"] for x in data["members"]]
    assert check["substeps"] == args.substeps
    shot.report.update(preflight=check, fromBound=data["bound"]["sceneSha256"], palmClearance=x,
                       bound=shot.save("Bound",20))
    check_binding(shot)
    shot.checkpoint()
    if args.replay_drape:
        # Re-solve the original rest input in its own job. The grab on
        # subsequent variants still refers to the verified old binding.
        base = data["versions"][0]
        assert base["name"] == "Drape" and base["job"] == shot.report["drape"]
        assert all(data["settings"][k] == getattr(args,k) for k in ("substeps","strength"))
        source = base["source"]
        path = original.parent / source["scene"]
        assert path.name == "Drape_Input.mb" and path.parent == original.parent
        assert stamp(path) == source["sceneSha256"]
        open_scene(path)
        original_ids = [v["inputHash"] for v in base["verification"]]
        replay = shot.solve("Drape",20,gapMm=base["gapMm"],grab=False,targetMm=base["targetMm"])
        assert replay["phase"] == "complete" and [v["inputHash"] for v in replay["verification"]] == original_ids
        replay["referenceJob"] = base["job"]
        shot.checkpoint()


def run(args):
    shot = Shot(args,"PressPair")
    if args.bound:
        reuse(shot,args)
    else:
        setup(shot,args)
    for i,gap in enumerate(args.gaps):
        for active in {"both":(False, True), "free":(False,), "lift":(True,)}[args.takes]:
            shot.reopen(shot.report["bound"])
            check_binding(shot)
            if not active:
                cmds.keyframe("Left_Grab.strength",edit=True,absolute=True,valueChange=0.)
            assert cmds.getAttr("Left_Grab.strength",time=60)==int(active)
            assert cmds.getAttr("Left_Grab.strength",time=85)==0
            goal = motion(gap,args.phases)
            name = ("Lift" if active else "Free")+"%02d"%i
            row = shot.solve(name,args.phases[1],grab=active,gapMm=gap,targetMm=goal)
            if row["phase"] == "failed":
                check_binding(shot)
                row["unpublished"] = list(shot.task.layers.jobs)
                for child in row["unpublished"]:
                    directory = shot.jobs/child
                    assert not (directory/"result.json").exists()
                    assert (directory/"job.json").is_file()
                row["fallbackRestored"] = True
                shot.checkpoint()
    shot.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--segments",type=int,choices=(1,2,3,4),default=1)
    parser.add_argument("--substeps",type=int,default=6)
    parser.add_argument("--strength",type=float,default=64000.)
    parser.add_argument("--palm-strength",type=float,default=1000.)
    parser.add_argument("--gaps",type=float,nargs="+",default=(96.,12.,6.,4.,2.5))
    parser.add_argument("--phases",type=int,nargs=4,default=PHASES)
    parser.add_argument("--bound",nargs=2,metavar=("STEM","SHA256"))
    parser.add_argument("--takes", choices=("both","free","lift"), default="both")
    parser.add_argument("--workers", nargs=2, metavar=("REFERENCE_SHA256","CURRENT_SHA256"))
    parser.add_argument("--replay-drape", action="store_true")
    opts = parser.parse_args()
    if (opts.workers or opts.replay_drape) and not opts.bound:
        parser.error("Worker comparisons require the original bound scene and its receipt")
    if opts.workers and not all(re.fullmatch("[0-9a-f]{64}", digest) for digest in opts.workers):
        parser.error("Expected two SHA-256 digests")
    if (not all(.1<=g<=CLEAR_MM for g in opts.gaps) or len(opts.gaps)>50 or not 1<=opts.substeps<=128
            or not all(math.isfinite(s) and s>0 for s in (opts.strength,opts.palm_strength))
            or not 20<opts.phases[0]<opts.phases[1]<opts.phases[2]<opts.phases[3]<=120):
        parser.error("Invalid clearance or sampling")
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        run(opts)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
