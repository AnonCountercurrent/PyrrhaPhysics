"""Replace the stored cloth positions in the fast lift fixture and verify both capture hashes."""
import json
import os
import re

from maya import cmds
from pyrrha_physics._qt import QtWidgets

from fixture import only
from pressure_solve import stamp


def reference(project, name, digest):
    assert re.fullmatch("PressureLift_[a-f0-9]{12}",name)
    path = project/"data"/name/"lift.json"
    assert stamp(path)==digest
    doc = json.loads(path.read_bytes())
    assert doc["id"]==name
    return doc


def capture(cloth, substeps):
    cmds.pyrCapture(compare=True,physics=True,cloth=cloth)
    try:
        for i in range(120*substeps+1):
            cmds.pyrCapture(sample=True)
        return cmds.pyrCapture(finish=True)
    except BaseException:
        cmds.pyrCapture(abort=True)
        raise


def state(node):
    return (cmds.ls(node,uuid=True),cmds.getAttr(node+".bindInverse"),cmds.getAttr(node+".weights"),
            cmds.getAttr(node+".bindFrame"),cmds.listConnections(node+".targetMatrix"),
            cmds.keyframe(node+".strength",q=True,valueChange=True),
            cmds.keyframe(node+".strength",q=True,timeChange=True),
            cmds.getAttr("Right_Grab.bindPositions"),cmds.getAttr(only("pyrCache")+".manifestPath"),
            cmds.getAttr(only("pyrSolver")+".substeps"),cmds.currentTime(q=True),cmds.ls(sl=True))


def image(root, dialog, name, log):
    tbl = dialog.table
    assert dialog.isVisible() and QtWidgets.QApplication.activeModalWidget()==dialog
    assert dialog.grab().save(str(root/("rebind-"+name+".png")))
    log("{} size {}x{} scroll {} {} source {} status {}".format(
          name,dialog.width(),dialog.height(),tbl.horizontalScrollBar().maximum(),
          tbl.verticalScrollBar().maximum(),dialog.source.text(),dialog.status.text()))
    assert tbl.horizontalScrollBar().maximum()==tbl.verticalScrollBar().maximum()==0, (
        tbl.size(), tbl.maximumHeight(), tbl.viewport().size(), tbl.frameWidth(),
        tbl.verticalHeader().length(), tbl.horizontalHeader().height(), tbl.horizontalHeader().sizeHint())


def checks(root, log):
    from pyrrha_physics import manager
    project = root.parents[1]
    meta = reference(project,os.environ["PYRRHA_GUI_DEMO"],os.environ["PYRRHA_GUI_RECEIPT"])
    proof = meta["rebound"]
    original = reference(project,proof["source"],proof["receipt"])
    sub = meta["settings"]["substeps"]
    cmds.workspace(project.as_posix(),openWorkspace=True)
    control = project/"cache"/"pyrrha"/proof["job"]/"result.json"
    assert stamp(control)==proof["manifest"]
    node = "Left_Grab"
    issued = {}
    for row in reversed(meta["versions"]):
        base, = [r for r in original["versions"] if (r["gapMm"],r["grab"])==(row["gapMm"],row["grab"])]
        file = project/"scenes"/original["id"]/base["input"]
        assert stamp(file)==base["inputSha256"]
        cmds.file(file.as_posix(),open=True,force=True)
        cloth = only("pyrCloth")
        assert cmds.ls(node,uuid=True)==[meta["grip"]]
        cmds.pyrAttachCache(control.relative_to(project).as_posix(),cloth=cloth)
        cmds.select(node)
        view = manager.show()
        view.tabs.setCurrentIndex(view.CONSTRAINTS)
        yield 650
        view.refresh(force=True)
        panel = view.constraints
        assert panel.node==node and panel.inspect_bind.isVisible()
        panel.inspect_bind.click()
        assert "第 20 帧" in panel.notice.text() and cmds.currentTime(q=True)==66
        panel.go_bind.click()
        yield 250
        assert cmds.currentTime(q=True)==20
        old = cmds.getAttr(node+".bindPositions")
        prior = state(node)
        if row["grab"]:
            path = root/"Ready.mb"
            cmds.file(rename=path.as_posix())
            cmds.file(save=True,type="mayaBinary")
            issued["scene"] = stamp(path)
            assert view.grab().save(str(root/"rebind-panel.png"))
        panel.inspect_bind.click()
        yield 260
        window = panel.preview
        data = window.data
        assert data["source"]=="cache" and data["sampleFrame"]==20 and data["job"]==proof["job"]
        assert data["weighted"]["count"]==9 and data["full"]["count"]==2 and data["vertices"]==822
        assert abs(data["weighted"]["maxMm"]-max(proof["grabMm"].values()))<.001
        assert abs(data["all"]["maxMm"]-proof["shiftMm"])<.001
        assert data["proposedTargets"]["maxMm"]<.001 and window.apply.isEnabled()
        assert prior==state(node) and cmds.getAttr(node+".bindPositions")==old
        if row["grab"]:
            image(root,window,"preview",log)
            issued["preview"] = data
            window.cancel.click()
            yield 150
            assert prior==state(node) and cmds.getAttr(node+".bindPositions")==old
            panel.inspect_bind.click()
            yield 150
            window = panel.preview
            cmds.setAttr(only("pyrSolver")+".substeps",sub+1)
            window.apply.click()
            yield 180
            assert not window.apply.isEnabled() and "未更新" in window.status.text()
            image(root,window,"expired",log)
            window.cancel.click()
            cmds.setAttr(only("pyrSolver")+".substeps",sub)
            yield 180
            assert prior==state(node) and cmds.getAttr(node+".bindPositions")==old
            panel.inspect_bind.click()
            yield 150
            window = panel.preview
        window.apply.click()
        yield 240
        assert "已更新" in panel.notice.text(),panel.notice.text()
        after = cmds.getAttr(node+".bindPositions")
        assert prior==state(node) and after!=old
        cmds.undo()
        assert prior==state(node) and cmds.getAttr(node+".bindPositions")==old
        cmds.redo()
        assert prior==state(node) and cmds.getAttr(node+".bindPositions")==after
        panel.inspect_bind.click()
        yield 200
        window = panel.preview
        assert not window.data["changed"] and not window.apply.isEnabled()
        if row["grab"]:
            image(root,window,"updated",log)
        window.cancel.click()
        yield 150
        job = project/"cache"/"pyrrha"/row["job"]/"job.json"
        assert stamp(job)==row["captureSha256"]
        expected = json.loads(job.read_bytes())["inputHash"]
        got = capture(cloth,sub)
        assert got==expected,(got,expected)
        assert prior==state(node) and stamp(file)==base["inputSha256"] and stamp(control)==proof["manifest"]
        issued[row["name"]] = dict(job=row["job"],inputHash=got)
        log("Matched all input streams {} {} {}".format(row["name"],sub,got))
    with (root/"rebind.json").open("x") as stream:
        json.dump(issued,stream,indent=2,allow_nan=False)
    log("Binding checks "+stamp(root/"rebind.json"))
