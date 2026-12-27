"""Construct a rest scene or a posed example with the installed Maya module."""
import argparse
import json
import os
from pathlib import Path

from maya import cmds,standalone

from fixture import only
from meridian_model import build,relative_textures


def physics(substeps=8,strength=4000.,belt=True):
    from pyrrha_physics import scene
    cmds.currentTime(0)
    cmds.select("Jersey")
    cloth = cmds.rename(cmds.pyrCreateCloth(),"Jersey_Cloth")
    solver = cmds.rename(only("pyrSolver"),"Meridian_Solver")
    material = cmds.rename(only("pyrMaterial"),"Jersey_Material")
    cmds.rename(only("pyrCache"),"Jersey_Cache")
    for plug,value in (("substeps",substeps),("gravityY",-9.81),("femPreconditioner",1)):
        cmds.setAttr(solver+"."+plug,value)
    for plug,value in (("arealDensity",200),("stretch",100000),("shear",100),("bending",.00001)):
        cmds.setAttr(material+"."+plug,value)
    cmds.setAttr(cloth+".thicknessMm",1.)
    cmds.setAttr(cloth+".selfContact",True)
    pins = cmds.pyrBindRest(cloth=cloth,noFixed=True)
    if pins:
        raise ValueError("Unexpected fixed points")
    cmds.setAttr(cloth+".initialization",2)
    for name,label in (("UpperBody","Body_Contact"),("BeltProxy","Belt_Contact")):
        if not belt and name=="BeltProxy" and not cmds.objExists(name):
            continue
        cmds.select(name)
        node = cmds.rename(cmds.pyrCreateCollider(),label)
        cmds.setAttr(node+".radiusMm",.5)
        cmds.setAttr(node+".friction",.35)
        cmds.setAttr(node+".driveStrength",strength)
        if not belt and name=="BeltProxy":
            cmds.setAttr(node+".enabled",False)
    if not belt:
        if cmds.objExists("Waist"):
            cmds.setAttr("Waist.visibility",False)
    cmds.select("Jersey")
    return scene.validate(physics=True)


POSES = {
    "neutral":{},
    "flex":{"L_Elbow.rx":-68,"L_Forearm.ry":-9,"L_Clavicle.rz":3,"L_Shoulder.rz":8,
            "L_Shoulder.rx":-7,"L_Wrist.rz":-4},
    "lift":{"L_Clavicle.rz":9,"L_Shoulder.rz":49,"L_Shoulder.rx":-13,"L_Elbow.rx":-20},
    "twist":{"Spine.ry":8,"Thorax.ry":16,"NeckBase.ry":-7,"Skull.ry":-8},
    "fit":{"L_Shoulder.rz":18,"R_Shoulder.rz":-18},
    "nudge":{"Thorax.rx":.2,"L_Elbow.rx":-1.2},
}


def animate(pose,start=12,interval=48):
    cycles = ("flex","lift","twist") if pose=="sequence" else (pose,)
    for i,entry in enumerate(cycles):
        frame = start+i*(2*interval+12)
        for plug,target in POSES[entry].items():
            for t,v in ((0,0),(frame,0),(frame+interval,target),(frame+interval*2,0)):
                cmds.setKeyframe(plug,time=t,value=v,inTangentType="flat",outTangentType="flat")
    cmds.currentTime(0)
    return frame+2*interval


def save_scene(file):
    file.parent.mkdir(parents=True,exist_ok=True)
    if file.exists():
        raise FileExistsError(str(file))
    cmds.currentTime(0)
    cmds.select(clear=True)
    cmds.file(rename=file.as_posix())
    relative_textures()
    cmds.file(save=True,type="mayaBinary" if file.suffix==".mb" else "mayaAscii")
    if not file.is_file():
        raise RuntimeError("Unable to save "+file.as_posix())


def run(options):
    project = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
    package = options.package.resolve()
    out = project/"scenes"/options.scene
    if out.suffix not in (".mb",".ma"):
        raise ValueError("Pass a scene file relative to scenes/")
    cmds.workspace(project.as_posix(),openWorkspace=True)
    build(package,options.end,not options.omit_pattern,options.study)
    if options.pose!="neutral":
        stop = animate(options.pose,options.start,options.interval)
        if stop>options.end:
            raise ValueError("Increase the end frame to "+str(stop))
    if not options.model:
        if cmds.ls(cmds.listHistory("Jersey"),type="skinCluster"):
            raise ValueError("Build the posing copy with --model. Use an unskinned garment for simulation.")
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        status = physics(options.substeps,options.strength,not (options.no_belt or options.study))
        print(json.dumps(status),flush=True)
    save_scene(out)
    print("Saved",out,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("package",type=Path)
    parser.add_argument("scene")
    parser.add_argument("--pose",choices=list(POSES)+["sequence"],default="neutral")
    parser.add_argument("--start",type=int,default=12)
    parser.add_argument("--interval",type=int,default=48)
    parser.add_argument("--end",type=int,default=300)
    parser.add_argument("--substeps",type=int,default=8)
    parser.add_argument("--strength",type=float,default=4000.)
    parser.add_argument("--no-belt",action="store_true")
    parser.add_argument("--omit-pattern",action="store_true")
    parser.add_argument("--model",action="store_true")
    parser.add_argument("--study",action="store_true",help="Static, self-contained dress form")
    args = parser.parse_args()
    if args.study and args.pose!="neutral":
        parser.error("The static study has no skeleton")
    standalone.initialize(name="python")
    try:
        run(args)
    finally:
        cmds.file(new=True,force=True)
        standalone.uninitialize()
