"""Exercise asynchronous review and explicit navigation on a full-size sleeve."""
import json
import os

from pyrrha_physics._qt import QtCore, QtGui, QtWidgets
from maya import cmds
from maya.api import OpenMaya as om

from fixture import output,only
from sleeve_pattern import Pattern, ELBOW


def select_elbow():
    pat = Pattern(True)
    mesh = pat.refine(7)[0]
    levels = mesh.scalars([float(side==1 and abs(v-ELBOW)<=9) for side,v,i in pat.tags])
    ids = [i for i,v in enumerate(levels) if v>=.5]
    component = om.MFnSingleIndexedComponent()
    selected = component.create(om.MFn.kMeshVertComponent)
    component.addElements(ids)
    path = om.MSelectionList().add(output()).getDagPath(0)
    om.MGlobal.setActiveSelectionList(om.MSelectionList().add((path,selected)))
    assert len(ids)==8232


def checks(root,log):
    from pyrrha_physics import manager,motion_run,motion
    project = root.parents[1]
    take = os.environ["PYRRHA_GUI_DEMO"]
    info = json.loads((project/"data"/take/"solve.json").read_bytes())
    version = info["versions"]["Flex120"]
    assert version["verified"] and info["vertices"]==80806
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file((project/version["scene"]).as_posix(),open=True,force=True,prompt=False)
    yield 400
    ui = manager.show()
    ui.setFixedWidth(302)
    ui.setFixedHeight(780)
    ui.tabs.setCurrentIndex(ui.CACHE)
    yield 700
    panel = ui.versions
    assert panel.motion.isVisible() and panel.motion.isEnabled(),panel.info.text()
    assert ui.grab().save(str(root/"motion-page.png"))
    assert panel.items.horizontalScrollBar().maximum()==0
    panel.motion.click()
    yield 180
    dialog = panel.motion_dialog
    assert dialog is not None,panel.info.text()
    assert dialog.isVisible() and dialog.run.isEnabled(),dialog.note.text()
    dialog.first.setValue(72)
    dialog.selection.setChecked(True)
    cmds.select("Knit")
    dialog.run.click()
    assert dialog.job is None and "顶点" in dialog.note.text(),dialog.note.text()
    select_elbow()
    previous = cmds.ls(sl=True,long=True)
    time = cmds.currentTime(q=True)
    dialog.run.click()
    assert dialog.job,dialog.note.text()
    dialog.stop.click()
    while dialog.job:
        yield 50
    assert "取消" in dialog.note.text() and not dialog.report
    assert cmds.ls(sl=True,long=True)==previous and cmds.currentTime(q=True)==time
    dialog.run.click()
    ticks = 0
    while dialog.job:
        ticks+=1
        yield 40
    yield 190
    assert ticks>1 and dialog.report,dialog.note.text()
    assert dialog.report["jobId"]==version["job"]
    assert cmds.ls(sl=True,long=True)==previous and cmds.currentTime(q=True)==time
    assert not motion_run._live
    for col,label in enumerate(["whole","selection"],1):
        part = dialog.report[label]
        assert part["vertices"]==(80806 if col==1 else 8232)
        assert part["tail"]["passed"] and part["twoWindows"]
        assert part["passed"]==(143 if col==1 else 207)
        move = part["lastOverPeak"]
        assert move["frame"]==316 and move["vertex"]==(42645 if col==1 else 43786)
        dialog.table.setCurrentItem(dialog.table.topLevelItem(8),col)
        yield 180
        assert dialog.jump.isEnabled() and str(move["vertex"]) in dialog.detail.text(),dialog.detail.text()
        assert dialog.grab().save(str(root/("motion-"+label+".png")))
        dialog.jump.click()
        yield 180
        assert cmds.currentTime(q=True)==316,dialog.detail.text()
        assert motion._selected(dialog.source.verify(),80806)==[move["vertex"]]
    for key,expected in [(QtCore.Qt.Key_Left,42645),(QtCore.Qt.Key_Right,43786)]:
        QtWidgets.QApplication.sendEvent(dialog.table,QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress,key,QtCore.Qt.NoModifier))
        assert dialog.target[1]==expected,dialog.target
    log("Reviewed {} ticks, two scopes and both peak vertices".format(ticks))
    dialog.band.setCurrentIndex(1)
    dialog.band.activated[int].emit(1)
    dialog.jump.click()
    assert cmds.currentTime(q=True)==360 and motion._selected(dialog.source.verify(),80806)==[43786]
    dialog.thresholds[0].setValue(.1)
    assert not dialog.report and not dialog.jump.isEnabled()
    dialog.selection.setChecked(False)
    dialog.run.click()
    while dialog.job:
        yield 80
    assert dialog.report and dialog.report["selection"] is None,dialog.note.text()
    assert dialog.grab().save(str(root/"motion-limits.png"))
    cache = only("pyrCache")
    cmds.setAttr(cache+".enabled",False)
    yield 700
    assert dialog.stale and not dialog.jump.isEnabled() and not dialog.run.isEnabled()
    dialog.close()
    cmds.setAttr(cache+".enabled",True)
    yield 500
    panel.motion.click()
    yield 150
    dialog = panel.motion_dialog
    dialog.run.click()
    assert dialog.job
    dialog.close()
    yield 500
    assert not motion_run._live
    panel.motion.click()
    dialog = panel.motion_dialog
    dialog.run.click()
    cmds.file(new=True,force=True)
    yield 1000
    assert dialog.stale and not dialog.jump.isEnabled()
    while motion_run._live:
        yield 50
    dialog.close()
    manager.close()
    log("Read, cancel, inputs, region, location, invalidation and teardown passed")
    yield 150
