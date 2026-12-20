"""Render comparisons in a dedicated Maya GUI. Never alter the saved scene."""
import json
import os
from pathlib import Path

from maya import cmds, OpenMaya as om, OpenMayaUI as ui

from fixture import only


def open_panel(height=94):
    cam = cmds.camera(name="Hem_Review", orthographic=True)[0]
    # Oblique front view centered on the hem and shoulders.
    cmds.setAttr(cam+".translate", 61, 122, 198)
    cmds.setAttr(cam+".rotate", -3, 17, 0)
    panel = "modelPanel4"
    cmds.modelPanel(panel, edit=True, camera=cam)
    cmds.modelEditor(panel, edit=True, grid=False, headsUpDisplay=False,
                     selectionHiliteDisplay=False, displayAppearance="smoothShaded",
                     displayLights="default", manipulators=False, locators=False, joints=False,
                     cameras=False, wireframeOnShaded=False)
    cmds.displayPref(displayGradient=False)
    cmds.displayRGBColor("background",0.15,0.17,0.19)
    cmds.setFocus(panel)
    view = ui.M3dView()
    ui.M3dView.getM3dViewFromModelPanel(panel, view)
    cmds.setAttr(cam+".orthographicWidth", height * view.portWidth()/view.portHeight())
    for key, value in (("ssaoEnable", 1),("ssaoRadius",3),("ssaoAmount",1.45),
                       ("multiSampleEnable",1),("multiSampleCount",4)):
        if cmds.objExists("hardwareRenderingGlobals."+key):
            cmds.setAttr("hardwareRenderingGlobals."+key,value)
    cmds.select(clear=True)
    return view,cam


def render(view, path, height=720):
    cmds.refresh(force=True)
    image = om.MImage()
    view.readColorBuffer(image, True)
    image.resize(int(height*view.portWidth()/view.portHeight()), height, False)
    image.writeToFile(path.as_posix(), "png")
    assert path.stat().st_size > 5000


def preview(root,log):
    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    info = json.loads((project/"data"/demo/"demo.json").read_text(encoding="utf-8"))
    assert info["id"] == demo and info["verified"]
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file((project/info["versions"]["lift"]["scene"]).as_posix(), open=True, force=True)
    yield 550
    view,cam = open_panel()
    yield 900
    saved = root/"frames"
    saved.mkdir()
    for key, frames in (("lift", [0,20,25,40,60,80,85,87,90,100,120]),
                        ("later", [87,90,100]),("wider",[60,87]),("rest",[20,60])):
        if key not in info["versions"]:
            continue
        folder = "cache/pyrrha/" + info["versions"][key]["job"]
        cmds.pyrAttachCache(folder+"/result.json",cloth=info["cloth"])
        for t in frames:
            cmds.currentTime(t)
            assert cmds.getAttr(only("pyrCache")+".outStatus")=="cache"
            yield 55
            render(view, saved/("{}-{:03d}.png".format(key,t)))
        log("Captured {} {}".format(key,frames))
    cmds.pyrAttachCache("cache/pyrrha/"+info["versions"]["lift"]["job"]+"/result.json",cloth=info["cloth"])
    cmds.currentTime(60)
    cmds.setAttr(cam+".translate", 175,122,114)
    cmds.setAttr(cam+".rotate", -3,57,0)
    yield 350
    render(view, saved/"profile.png")
    cmds.setAttr(cam+".translate", 0,122,-200)
    cmds.setAttr(cam+".rotate", -3,180,0)
    yield 350
    render(view, saved/"back.png")
    log("Same camera, no resimulation. Back and side checks saved.")
