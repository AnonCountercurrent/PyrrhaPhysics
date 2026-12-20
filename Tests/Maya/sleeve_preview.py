"""Camera and lighting checks for shoulder, inner elbow and cuff in real VP2."""
from hashlib import sha256
import json
import math
import os

from maya import cmds
from maya.api import OpenMaya as om

from hem_preview import render
from lighting import panel


def aim(cam, center, angles, width):
    offset = om.MVector(0,0,330).rotateBy(om.MEulerRotation(*(math.radians(x) for x in angles)))
    eye = om.MPoint(*center)+offset
    cmds.setAttr(cam+".rotate",*angles)
    cmds.setAttr(cam+".translate",eye.x,eye.y,eye.z)
    cmds.setAttr(cam+".orthographicWidth",width)


def studio():
    view,cam,sun = panel("Sleeve",100, (0,115,0),(-6,13,0))
    cmds.setAttr(sun+".rotate",-30,-34,0)
    cmds.setAttr(sun+".intensity",1.32)
    for name,angles,value in (("Bounce",(6,65,0),.61),("Edge",(-32,167,0),1.4)):
        shape = cmds.directionalLight(name=name,intensity=value)
        cmds.setAttr(cmds.listRelatives(shape,parent=True)[0]+".rotate",*angles)
    cmds.ambientLight(intensity=.16,ambientShade=0.)
    cmds.modelEditor("modelPanel4",edit=True,twoSidedLighting=True)
    for attr,v in (("multiSampleEnable",1),("multiSampleCount",4),("ssaoEnable",1),
                   ("ssaoRadius",2.),("ssaoAmount",1.3)):
        cmds.setAttr("hardwareRenderingGlobals."+attr,v)
    cmds.displayRGBColor("background",.145,.165,.195)
    cmds.select(clear=True)
    return view,cam


def pose(cam,kind):
    if kind == "Front":
        aim(cam,(0,114,0),(-4,7,0),205)
    elif kind == "Underarm":
        aim(cam,(19,134,1),(18,27,0),58)
    elif kind == "Inner":
        aim(cam,(42,130,6),(-51,-34,0),51)
    elif kind == "Side":
        aim(cam,(42,130,8),(-37,38,0),60)
    elif kind == "Above":
        aim(cam,(20,131,10),(-50,10,0),108)
    elif kind == "Back":
        aim(cam,(1,115,0),(-5,177,0),200)
    else:
        raise ValueError(kind)


def checks(root, log):
    project = root.parents[1]
    stem = os.environ["PYRRHA_GUI_DEMO"]
    doc = json.loads((project/"data"/stem/"rig.json").read_bytes())
    assert doc["id"] == stem and doc["verified"]
    cmds.workspace(project.as_posix(),openWorkspace=True)
    dest = project/"images"/root.name
    dest.mkdir(parents=True)
    for name in ("Dual","Linear"):
        path = project/"scenes"/stem/(name+".mb")
        original = sha256(path.read_bytes()).digest()
        cmds.file(path.as_posix(),open=True,force=True)
        yield 300
        view,cam = studio()
        yield 700
        shots = [("Inner",98),("Side",98)]
        if name == "Dual":
            shots += [("Front",0),("Front",78),("Front",98),("Above",98),("Inner",78),
                      ("Underarm",192),("Front",256),("Front",336),("Back",336)]
        for angle,t in shots:
            cmds.currentTime(t)
            pose(cam,angle)
            yield 200
            render(view,dest/("{}-{}-{}.png".format(name,angle,t)),660)
        assert sha256(path.read_bytes()).digest() == original
        log("Verified "+name+" at "+str(shots))
    log("Captured to "+str(dest))


def simulation(root,log):
    from fixture import only,output
    project = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    doc = json.loads((project/"data"/name/"solve.json").read_bytes())
    assert doc["id"] == name
    cmds.workspace(project.as_posix(),openWorkspace=True)
    dest = project/"images"/root.name
    dest.mkdir(parents=True)
    t = doc["end"]
    for label,record in doc["versions"].items():
        if not record.get("verified"):
            continue
        path = project/record["scene"]
        expected = sha256(path.read_bytes()).digest()
        cmds.file(path.as_posix(),open=True,force=True)
        yield 350
        view,cam = studio()
        yield 700
        high = cmds.ls(output(),long=True)[0]
        assert cmds.getAttr(high+".visibility")
        assert cmds.getAttr(only("pyrCache")+".manifestPath").endswith(record["job"]+"/result.json")
        for angle,frame in (("Front",0),("Front",t),("Above",t),("Inner",t),("Side",t),
                            ("Underarm",t),("Inner",doc["settings"]["arrival"]),("Back",t)):
            cmds.currentTime(frame)
            assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
            pose(cam,angle)
            yield 160
            render(view,dest/("{}-{}-{}.png".format(label,angle,frame)),660)
        if doc["target"] != doc["input"]:
            cmds.setAttr(doc["input"]+".visibility",False)
            cmds.setAttr(doc["target"]+".visibility",True)
            for angle in ("Inner","Side","Above"):
                pose(cam,angle)
                yield 160
                render(view,dest/("{}-{}-skin.png".format(label,angle)),660)
        assert sha256(path.read_bytes()).digest()==expected
        log("Checked "+label+" "+record["job"])
    assert list(dest.glob("*-Front-0.png"))
    log("Saved to "+str(dest))
