"""Exercise review actions on a real attached shot and a controlled CUDA failure."""
import json
import os

from maya import cmds

from contact import make_tray
from fixture import only
from physical import prepare


def checks(root,log):
    from pyrrha_physics import manager, tasks
    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    info = json.loads((project/"data"/demo/"demo.json").read_text(encoding="utf-8"))
    assert info["verified"]
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file((project/info["versions"]["lift"]["scene"]).as_posix(),open=True,force=True)
    yield 600
    view = manager.show()
    view.setFixedWidth(310)
    view.setFixedHeight(810)
    view.tabs.setCurrentIndex(view.CACHE)
    yield 700
    panel = view.versions
    for i in range(panel.items.count()):
        panel.items.setCurrentRow(i)
        if panel.selected()==panel.current:
            break
    assert panel.current and panel.current==panel.selected() and panel.metrics.isVisible()
    panel.metrics.click()
    yield 550
    window = panel.report
    assert window.table.topLevelItemCount()==5,window.note.text()
    for row in range(5):
        group = window.table.topLevelItem(row)
        if "Left_Grab" in group.text(0):
            break
    assert "Left_Grab" in group.text(0)
    children = [group.child(i) for i in range(group.childCount())]
    held = next(child for child in children if child.text(0)=="满强度单点峰值")
    window.table.setCurrentItem(held)
    initial = cmds.currentTime(q=True)
    version = panel.current
    assert 25 <= window.selected().frame <= 80
    window.first.setValue(60)
    window.last.setValue(80)
    window.apply_range.click()
    yield 430
    assert window.values and all(60 <= v.frame <= 80 for v in window.values)
    assert not any(v.label=="首次解除" and v.kind=="grab" for v in window.values)
    assert cmds.currentTime(q=True)==initial and panel.current == version
    window.whole.click()
    yield 430
    group = window.table.topLevelItem(row)
    children = [group.child(i) for i in range(group.childCount())]
    window.table.setCurrentItem(next(child for child in children if child.text(0)=="首次解除"))
    window.jump.click()
    assert cmds.currentTime(query=True)==85
    window.pick.click()
    yield 350
    assert cmds.ls(sl=True)==["Left_Grab"]
    assert cmds.getAttr(only("pyrCache")+".manifestPath")==panel.current
    assert window.grab().save(str(root/"21-report.png"))
    log("Report selected the linked Grab and jumped to frame 85")
    window.close()
    manager.close()
    yield 400
    cmds.workspace((root/"GUI Test").as_posix(),openWorkspace=True)
    prepare(end=17)
    tray = make_tray()
    collider = cmds.pyrCreateCollider()
    ctl = tasks.instance()
    ctl.start(physics=True)
    while ctl.active:
        yield 60
    assert ctl.phase=="complete",ctl.message
    prior = (ctl.directory/"result.json").relative_to(root/"GUI Test").as_posix()
    cmds.pyrAttachCache(prior)
    view = manager.show()
    view.tabs.setCurrentIndex(view.SIMULATION)
    view.setFixedWidth(280)
    view.setFixedHeight(760)
    yield 650
    view.mode.setCurrentIndex(1)
    assert view.quality.currentData()==4
    index = view.quality.findData(6)
    view.quality.setCurrentIndex(index)
    view.quality.activated[int].emit(index)
    assert cmds.getAttr(only("pyrSolver")+".substeps")==6
    cmds.undo()
    yield 500
    assert view.quality.currentData()==4
    cmds.setAttr(only("pyrSolver")+".substeps",7)
    yield 480
    assert view.quality.currentText()=="自定义"
    cmds.undo()
    yield 480
    assert view.substeps.value()==4
    log("Quality switch, custom value and undo OK")
    cmds.setAttr(collider+".driveStrength",1.0)
    view.run_button.click()
    assert ctl.active
    while ctl.active:
        yield 50
    yield 450
    assert ctl.phase=="failed" and "跟随偏差" in view.status.text(),(ctl.message,view.status.text())
    assert view.jump.isEnabled() and view.jump.isVisible()
    assert cmds.getAttr(only("pyrCache")+".manifestPath")==prior
    assert view.grab().save(str(root/"22-failure.png"))
    manager.close()
    yield 400
    tray = cmds.rename(tray,"RenamedTray")
    view = manager.show()
    yield 450
    assert view.jump.isEnabled() and view.pick_issue.isEnabled()
    view.pick_issue.click()
    assert cmds.ls(sl=True)==[tray]
    view.jump.click()
    yield 400
    assert abs(cmds.currentTime(query=True)-ctl.issue.frame)<0.001
    assert cmds.getAttr(only("pyrCache")+".manifestPath")==prior
    log("Real tracking failure -> {} retained {}".format(ctl.issue.frame,prior))
    cmds.delete(collider)
    cmds.select(tray)
    cmds.rename(cmds.pyrCreateCollider(),collider)
    yield 480
    assert not view.jump.isEnabled() and not view.pick_issue.isEnabled()
    cmds.file(new=True,force=True)
    yield 550
    assert not view.jump.isEnabled()
    manager.close()
    log("Replaced collider and closed scene cannot reuse the old action")
