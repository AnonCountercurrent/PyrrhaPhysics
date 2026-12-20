"""Exercise wrap authoring and contact review in a real Maya 2022 window."""
import json
import os
from pathlib import Path

from maya import cmds
from maya import mel
from fixture import only, swatch
from hem_preview import open_panel, render
from playback import diagnostic
from wrap import make_target, wrapped
from wrap_contacts import state


def checks(root,log,trigger):
    from pyrrha_physics import manager, menu, wrap_scene, scene, tasks
    tr,source = swatch()
    cmds.setAttr(tr+".scale",1.4,1,1.4)
    cloth = cmds.pyrCreateCloth()
    cmds.pyrAttachCache(diagnostic("quick"))
    _,model,mesh = make_target()
    cmds.select(model)
    trigger("Wrap Display Mesh…")
    view = manager.show()
    view.setFixedSize(320,850)
    page = view.wraps

    def grab(name):
        assert view.grab().save(str(root/("38-"+name+".png")))
        bar = view.tabs.currentWidget().horizontalScrollBar()
        assert bar.maximum()==0,(name,bar.maximum())

    yield 3400
    assert view.tabs.currentIndex()==view.WRAP and page.form.isVisible()
    assert page.cloth==cloth and model.split("|")[-1] in page.candidate.text(),page.candidate.text()
    page.direction.setCurrentIndex(page.direction.findData("opposed"))
    page.probe.click()
    yield 380
    assert "12" in page.message.text() and "朝向" in page.message.text(),page.message.text()
    assert not cmds.ls(type="pyrWrap")
    grab("problem")
    page.pick.click()
    yield 500
    assert len(cmds.ls(sl=True,flatten=True))==12
    cmds.select(model)
    page.direction.setCurrentIndex(0)
    page.distance.setValue(24)
    page.probe.click()
    assert "通过" in page.message.text(),page.message.text()
    page.commit.click()
    yield 480
    node = only("pyrWrap")
    assert page.node==node and page.panel.isVisible(),page.message.text()
    assert cmds.getAttr(node+".maxDistanceMm")==24
    assert "未检查" in page.state.text(),page.state.text()
    cmds.undo()
    yield 500
    assert not cmds.ls(type="pyrWrap") and page.form.isVisible()
    cmds.redo()
    yield 500
    assert page.node==node and page.panel.isVisible()
    page.amount.setValue(0.45)
    page.amount.editingFinished.emit()
    assert cmds.getAttr(node+".envelope")==0.45
    cmds.undo()
    yield 450
    assert page.amount.value()==1
    page.enabled.click()
    assert not cmds.getAttr(node+".enabled") and "原动画" in page.state.text()
    page.enabled.click()
    page.rebind.click()
    page.ambiguity.setValue(0.3)
    page.commit.click()
    assert cmds.getAttr(node+".ambiguityMm")==0.3
    node = cmds.rename(node,"FirstWrap")
    yield 500
    assert page.node==node
    page.original.click()
    assert cmds.ls(sl=True,o=True)==[mesh]
    page.result.click()
    assert cmds.ls(sl=True,o=True)==[wrapped(node)]
    page.ae.click()
    yield 700
    assert cmds.ls(sl=True)==[node]
    assert "AEpyrWrapTemplate" in mel.eval("whatIs AEpyrWrapTemplate")
    log("Diagnostic target, failed selection, edits, undo and native AE OK")
    view = manager.show()
    view.tabs.setCurrentIndex(view.WRAP)
    page = view.wraps
    _,more,_ = make_target("SecondDisplay")
    cmds.select(more)
    page.add.click()
    page.commit.click()
    other = page.node
    assert other!=node and len(cmds.ls(type="pyrWrap"))==2,page.message.text()
    cmds.select(wrapped(node)+".vtx[2:5]")
    yield 470
    assert page.node==node and len(cmds.ls(sl=True,fl=True))==4
    assert not cmds.pyrClothForSelection()
    i = page.items.findData(cmds.ls(other,uuid=True)[0])
    page.items.setCurrentIndex(i)
    page.items.activated[int].emit(i)
    yield 480
    assert page.node==other and len(cmds.ls(sl=True,fl=True))==4
    cmds.rename(other,"Previous")
    fresh = cmds.createNode("pyrWrap",name=other,skipSelect=True)
    page.enabled.click()
    assert cmds.getAttr(fresh+".enabled") and cmds.getAttr("Previous.enabled")
    yield 480
    assert page.node=="Previous"
    manager.close()
    yield 450
    log("Two independent results, component preservation, rename and stale edit OK")
    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    data = json.loads((project/"data"/demo/"contact.json").read_bytes())
    meta = json.loads((project/"data"/data["source"]/"wrap.json").read_bytes())
    cmds.workspace(project.as_posix(),openWorkspace=True)
    path = (project/data["scene"]).as_posix()
    cmds.file(path,open=True,force=True)
    node = only("pyrWrap")
    cmds.currentTime(60)
    cmds.select("Display")
    view = menu.wrap_page()
    page = view.wraps
    view.setFixedSize(320,850)
    ocular,cam = open_panel()
    yield 850
    assert page.node==node and "已修正" in page.state.text(),page.state.text()
    assert "2.103" in page.notes.text(),page.notes.text()
    assert page.obstacles.count()==2
    grab("corrected")
    render(ocular,root/"38-corrected-view.png",height=900)
    # Face 16 lies on the far side of the torso in the front view.
    # Show exactly the same 18 cm field before and after correction.
    def detail(name):
        attrs = ("translate","rotate","orthographicWidth")
        before = [cmds.getAttr(cam+"."+key) for key in attrs]
        cmds.setAttr(cam+".translate",-120,83.6,0.3)
        cmds.setAttr(cam+".rotate",0,-90,0)
        cmds.setAttr(cam+".orthographicWidth",18)
        render(ocular,root/("38-side-"+name+".png"),height=620)
        for key,value in zip(attrs,before):
            if isinstance(value,list):
                cmds.setAttr(cam+"."+key,*value[0])
            else:
                cmds.setAttr(cam+"."+key,value)
    detail("after")
    assert page.mode.currentData()=="known"
    page.inspect.click()
    yield 420
    report = state(node,"intersection")
    assert "相交" in page.state.text(),(page.state.text(),page.message.text())
    index = next(i for i,row in enumerate(report["bodies"]) if row["display"]["mm"]==0)
    page.obstacles.setCurrentIndex(index)
    page.obstacles.activated[int].emit(index)
    witness = report["bodies"][index]["display"]
    assert "0.0000" in page.gap_label.text()
    grab("raw")
    render(ocular,root/"38-raw-view.png",height=900)
    detail("before")
    page.target_face.click()
    yield 440
    picked = cmds.ls(sl=True,long=True)
    assert picked[0].endswith(".f[{}]".format(witness["polygon"])) and "Display" in picked[0],picked
    page.body_face.click()
    yield 470
    picked = cmds.ls(sl=True,long=True)
    assert picked[0].endswith(".f[{}]".format(witness["bodyFace"])) and "Body" in picked[0],picked
    cmds.modelEditor("modelPanel4",edit=True,selectionHiliteDisplay=True)
    render(ocular,root/"38-witness-view.png",height=900)
    detail("selected")
    page.limit.setValue(0.3)
    page.correct.click()
    assert "上限" in page.state.text(),(page.message.text(),page.state.text())
    assert not state(node,"limit")["maxMm"]
    page.limit.setValue(5)
    page.correct.click()
    assert "已修正" in page.state.text(),page.message.text()
    page.off.click()
    assert "未检查" in page.state.text()
    page.mode.setCurrentIndex(page.mode.findData("selection"))
    cmds.select("Palm")
    page.inspect.click()
    assert "通过" in page.state.text() and page.obstacles.count()==1,page.message.text()
    page.mode.setCurrentIndex(page.mode.findData("active"))
    page.correct.click()
    assert "已修正" in page.state.text() and page.obstacles.count()==2
    cmds.currentTime(0)
    yield 480
    assert "间隔通过" in page.state.text(),page.state.text()
    cmds.currentTime(60)
    for key in ("rest","lift"):
        cmds.pyrAttachCache("cache/pyrrha/"+meta[key]["job"]+"/result.json")
        yield 520
        assert page.node==node and page.obstacles.count()==2
        assert state(node)["state"] in ("clear","adjusted")
    task = tasks.instance()
    cmds.select(only("pyrCloth"))
    task.start(compare=True,physics=True)
    assert task.phase=="capture" and not page.isEnabled()
    task.cancel()
    while task.active:
        yield 70
    assert page.isEnabled()
    cmds.file(path,open=True,force=True)
    yield 700
    assert page.node==node and "已修正" in page.state.text()
    log("Checked frame 60, face witnesses, clearance, manual surfaces, cache changes and reopen OK")
