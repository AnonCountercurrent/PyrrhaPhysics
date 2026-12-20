"""Unbind an animated test plane and the legacy skinned hem, including undo."""
import json
import os
from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from fixture import only, expect_error
from wrap import original, wrapped, properties, points, close
from wrap_contacts import state
from wrap_paint import setup
from wrap_remove import inventory, mesh_names


def checks(root,log):
    from pyrrha_physics import manager, menu, paint
    tr,cloth,w = setup()
    result = wrapped(w)
    raw = original(w)
    model = cmds.listRelatives(raw,parent=True,fullPath=True)[0]
    for t,v in ((1,0.7),(3,1)):
        cmds.setKeyframe(w+".envelope",time=t,value=v)
    curve = cmds.listConnections(w+".envelope",s=True,d=False)[0]
    cmds.select(result+".vtx[6]")
    view = menu.wrap_page()
    view.setFixedSize(320,850)
    page = view.wraps
    yield 3150

    def grab(name):
        assert view.grab().save(str(root/("40-"+name+".png")))
        bar = view.tabs.currentWidget().horizontalScrollBar()
        assert bar.maximum()==0,(name,bar.maximum())

    assert page.node==w
    page.palette.begin.click()
    yield 400
    assert paint.current()==w
    expect_error(lambda:cmds.pyrUnbindWrap(node=w))
    assert cmds.objExists(w) and paint.current()==w
    page.palette.finish.click()
    yield 400
    page.detach.click()
    yield 490
    assert page.removal.isVisible(),page.message.text()
    assert curve in page.removal.notes.text()
    grab("curves")
    page.removal.cancel.click()
    assert cmds.objExists(w) and not page.removal.isVisible()
    page.detach.click()
    cmds.select(tr)
    page.removal.confirm.click()
    assert cmds.objExists(w) and "选择" in page.message.text(),page.message.text()
    cmds.select(result)
    yield 460
    page.detach.click()
    old = cmds.rename(w,"OldWrap")
    new = cmds.createNode("pyrWrap",name=w,skipSelect=True)
    page.removal.confirm.click()
    assert cmds.objExists(new) and cmds.objExists(old) and cmds.objExists(result)
    cmds.undo()
    cmds.undo()
    yield 440
    assert page.node==w,page.node
    cmds.move(0,1,0,result+".vtx[3]",r=True)
    page.detach.click()
    assert not page.removal.isVisible() and "顶点偏移" in page.message.text(),page.message.text()
    cmds.undo()
    cmds.select(result+".vtx[6]")
    selected = cmds.ls(sl=True,long=True,flatten=True)
    yield 490
    page.detach.click()
    yield 410
    page.removal.confirm.click()
    yield 550
    assert not cmds.objExists(w) and not cmds.objExists(result),page.message.text()
    assert cmds.objExists(curve) and page.form.isVisible()
    assert cmds.ls(sl=True)==[raw] and mesh_names(model)==cmds.ls(raw,long=True)
    cmds.undo()
    yield 520
    assert cmds.isConnected(curve+".output",w+".envelope")
    assert page.node==w and cmds.ls(sl=True,long=True,flatten=True)==selected,(page.node,selected,cmds.ls(sl=True))
    cmds.redo()
    yield 420
    assert not cmds.objExists(w)
    log("Removed multi-material output, retained curve, protected edited and stale targets")
    manager.close()
    yield 350

    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    metadata = json.loads((project/"data"/demo/"contact.json").read_bytes())
    cmds.workspace(project.as_posix(),openWorkspace=True)
    source = project/metadata["scene"]
    cmds.file(source.as_posix(),open=True,force=True)
    copy = root/"Recovery.mb"
    cmds.file(rename=copy.as_posix())
    cmds.file(save=True,type="mayaBinary")
    cmds.file(copy.as_posix(),open=True,force=True)
    w = only("pyrWrap")
    result = wrapped(w)
    raw = original(w)
    cache = only("pyrCache")
    relative = cmds.getAttr(cache+".manifestPath")
    group = cmds.listRelatives(raw,parent=True,fullPath=True)[0]
    props = properties(raw)
    poses = {}
    display = {}
    for frame in (0,20,85,120,60):
        cmds.currentTime(frame)
        poses[frame] = points(raw)
        display[frame] = (points(result),state(w))
    assert len(poses[0])==822 and display[60][1]["state"]=="adjusted"
    history = cmds.listHistory(raw)
    assert any(cmds.nodeType(x)=="skinCluster" for x in history)
    cmds.select(group)
    view = menu.wrap_page()
    view.setFixedSize(320,850)
    page = view.wraps
    yield 740
    page.detach.click()
    yield 490
    assert page.removal.isVisible() and "早期" in page.removal.notes.text(),page.message.text()
    assert raw in page.removal.paths.text()
    grab("legacy")
    before = inventory()
    page.removal.confirm.click()
    yield 470
    assert not cmds.objExists(w) and not cmds.objExists(result),page.message.text()
    assert len(before-inventory())==2 and not inventory()-before
    assert properties(raw)==props and cmds.listHistory(raw)==history
    undo_before = cmds.undoInfo(query=True,undoName=True)
    for frame,stored in poses.items():
        oma.MAnimControl.setCurrentTime(om.MTime(frame,om.MTime.uiUnit()))
        close(points(raw),stored)
        assert cmds.getAttr(cache+".manifestPath")==relative
        assert cmds.getAttr(cache+".outStatus")=="cache"
    assert cmds.undoInfo(query=True,undoName=True)==undo_before
    cmds.undo()
    yield 610
    assert page.node==w and inventory()==before and not paint.current(),page.node
    for frame,(expected,report) in display.items():
        cmds.currentTime(frame)
        close(points(result),expected)
        assert state(w)==report
    assert properties(result)==props and cmds.listHistory(raw)==history
    grab("restored")
    log("Legacy skinned hem and input, binding pose, grab, release, end, contact reports and cache restored")
