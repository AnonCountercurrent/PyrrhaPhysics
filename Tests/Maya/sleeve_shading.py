"""Reopen, verify and light a static high/low sleeve pair in real Maya VP2."""
from hashlib import sha256
import json
import os

from maya import cmds

from fixture import only, output
from hem_preview import render
from lighting import panel, material, capture
from shading import checked, read, shape, attributes, reference, compare_group, set_mode
from sleeve_pattern import Pattern
from sleeve_preview import aim


def views(name):
    detail = ((42,129,6),(-51,-34,0),66) if name!="Neutral" else ((48,127,0),(-26,14,0),73)
    framing = {"Turn":("hem",((0,94,0),(-12,28,0),69)),
               "Raise":("shoulder",((22,137,0),(-20,27,0),61))}
    label,detail = framing.get(name,("elbow",detail))
    return {"front":((0,116,0),(-3,6,0),204),label:detail}


def checks(root,log):
    project = root.parents[1]
    key = os.environ["PYRRHA_GUI_SNAPSHOT"]
    stem = os.environ["PYRRHA_GUI_DEMO"]
    frame = int(os.environ["PYRRHA_GUI_FRAME"])
    folder,doc,image,batch = checked(project,key,frame,kind="mesh")
    saved = sha256(image.read_bytes()).hexdigest()
    meta = read(project/"data"/stem/"solve.json")
    name, = [k for k,v in meta["versions"].items() if v["job"]==doc["source"]["jobId"]]
    item = meta["versions"][name]
    assert item["verified"] and item["outputHash"]==doc["source"]["outputHash"]
    path = project/item["scene"]
    before = sha256(path.read_bytes()).digest()
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file(path.as_posix(),open=True,force=True)
    cmds.currentTime(frame)
    assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
    high = cmds.ls(output(),long=True)[0]
    low, = cmds.listRelatives(meta["target"],shapes=True,fullPath=True,noIntermediate=True)
    for part,mesh in [("source",high),("receiver",low)]:
        assert cmds.ls(mesh,uuid=True)==[doc[part]["shapeId"]]
    hi,lo = shape(high),shape(low)
    details = attributes(folder,doc,frame,hi,lo)
    n = doc["denominator"]
    weights = Pattern(True).refine(n)[0].barycentric
    ref,error = reference(dict(segments=n,parent=weights),details,hi,lo)
    log("Checked source, receiver and normal reference "+str(error))
    cmds.setAttr(meta["target"]+".visibility",True)
    # A reviewed scene opens on the low output with the high transform hidden.
    for obj in (high,low):
        for parent in cmds.listRelatives(obj,parent=True,fullPath=True) or []:
            cmds.setAttr(parent+".visibility",True)
    paths,modes = compare_group(high,low,ref,image)
    view,cam,light = panel("PoseProof",104,(0,116,0))
    yield 550
    data = root/"shading"
    data.mkdir()
    tests = {"side":(-22,-36,0),"grazing":(8,69,0),"top":(-61,12,0)}
    cameras = views(name)
    report = dict(snapshot=key,demo=stem,pose=name,frame=frame,batch=batch,reference=error,
                  view=cmds.colorManagementPrefs(query=True,viewTransformName=True),
                  width=view.portWidth(),height=view.portHeight(),files={},lights=tests,cameras=cameras)
    for p in paths:
        cmds.setAttr(p+".visibility",False)
    yield 200
    report["files"]["empty.png"] = capture(view,data/"empty.png")
    for mode,(obj,group) in modes.items():
        set_mode(paths,obj,group)
        assert cmds.ls(obj,visible=True), obj
        yield 350
        for camera,framing in cameras.items():
            aim(cam,*framing)
            for direction,rotation in tests.items():
                cmds.setAttr(light+".rotate",*rotation)
                yield 100
                file = "{}-{}-{}.png".format(camera,direction,mode)
                report["files"][file] = capture(view,data/file)
        log("Captured "+mode)
    dest = project/"images"/root.name
    dest.mkdir(parents=True)
    blue = (.055,.245,.315)
    plain = material("Sample",color=blue)
    mapped = material("Wrinkles",image,color=blue)
    cmds.setAttr(light+".rotate",-31,-38,0)
    cmds.setAttr(light+".intensity",1.12)
    for title,angle,value in [("Bounce",(6,65,0),.52),("Edge",(-32,167,0),1.2)]:
        shape_id = cmds.directionalLight(name=title,intensity=value)
        cmds.setAttr(cmds.listRelatives(shape_id,parent=True)[0]+".rotate",*angle)
    cmds.ambientLight(intensity=.14,ambientShade=0.)
    cmds.modelEditor("modelPanel4",edit=True,twoSidedLighting=True)
    for attr,value in [("multiSampleEnable",1),("multiSampleCount",4),("ssaoEnable",1),
                       ("ssaoRadius",2.),("ssaoAmount",1.4)]:
        cmds.setAttr("hardwareRenderingGlobals."+attr,value)
    cmds.displayRGBColor("background",.145,.165,.195)
    for mode,obj,group in [("high",high,plain),("skin",low,plain),("mapped",low,mapped)]:
        set_mode(paths,obj,group)
        yield 280
        for camera,framing in cameras.items():
            aim(cam,*framing)
            yield 160
            render(view,dest/(mode+"-"+camera+".png"),680)
    assert sha256(path.read_bytes()).digest()==before and sha256(image.read_bytes()).hexdigest()==saved
    (data/"measure.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    log("Recorded "+str(dest))
