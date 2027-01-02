"""Disposable single- and two-piece seams in the installed inspection window."""
import json
import sys
from maya import cmds
from inspection_fixture import run, state, tick, languages
import stitch


def select(shape, vertices):
    cmds.select([shape+".vtx[{}]".format(v) for v in vertices])


def loaded(dialog):
    tick(lambda: dialog.task is None)
    assert dialog.report, (dialog.notice.text(), dialog.notice.toolTip())
    return dialog.report


def pending(joint, project):
    from pyrrha_physics import stitches
    from pyrrha_physics._qt import QtCore, QtGui
    from pyrrha_physics.review_process import ReadOnlyReview
    from pyrrha_physics.seam_dialog import SeamDialog

    cloths, shapes, a, b = stitch.setup(joint,45,6,uneven=True)
    panel = stitches.Stitches(lambda **kw: None)
    panel.show()
    panel.by_length.setChecked(True)
    select(shapes[0], a)
    panel.record()
    select(shapes[-1], b)
    before = state()
    panel.inspect(False)
    dialog = panel.dialog
    assert dialog, panel.notice.text()
    original = loaded(dialog)
    assert not original["trial"] and len(original["lines"])==15
    assert before==state()
    dialog.landmark.setChecked(True)
    dialog.points["a"].setValue(a[2])
    dialog.points["b"].setValue(b[4])
    dialog.submit()
    r = loaded(dialog)
    assert r["trial"] and not panel.join.isEnabled() and "gaps" not in r
    assert not cmds.ls(type="pyrStitch")
    assert any(t[1]==a[2] and t[2]==b[4]==t[3] and not t[5] for t in r["lines"])
    assert state()==before

    def check():
        assert dialog.report is r and dialog.task is None and not panel.join.isEnabled()
        assert dialog.points["a"].value()==a[2] and dialog.points["b"].value()==b[4] and state()==before
    languages(dialog,check)
    for col in (1, 2):
        dialog.table.sortByColumn(col, QtCore.Qt.AscendingOrder)
        key = dialog.table.rows.columns[col][1]
        values = [key(t) for t in dialog.table.rows.records]
        assert values == sorted(values) and isinstance(values[0][0], int)
    dialog.goto_line(2)
    bold = dialog.table.font()
    bold.setBold(True)
    metrics = QtGui.QFontMetrics(bold)
    row = dialog.table.currentIndex().row()
    for col in range(len(dialog.table.rows.columns)):
        text = dialog.table.rows.index(row, col).data(QtCore.Qt.DisplayRole)
        assert metrics.horizontalAdvance(str(text)) < dialog.table.columnWidth(col)
    assert state() == before
    dialog.locate_picked()
    assert cmds.ls(sl=True,long=True)!=before[1]
    dialog.side.setCurrentIndex(1)
    assert state()==before
    dialog.locate_picked()
    dialog.focus.restore()
    assert state()==before
    dialog.points["a"].setValue(a[-1])
    dialog.submit()
    assert dialog.report is original and not dialog.trial_open() and panel.join.isEnabled()
    dialog.flip.setChecked(True)
    dialog.submit()
    assert loaded(dialog)["reverse"] != original["reverse"]
    dialog.reset_trial()
    assert dialog.report is original and state()==before
    dialog.mode.setCurrentIndex(dialog.mode.findData("locked"))
    dialog.submit()
    choices = loaded(dialog)["choices"]
    assert all(c["same"] and c["addedA"]+c["addedB"]==44 for c in choices)
    dialog.select_choice(choices[2])
    dialog.locate_picked()
    assert cmds.ls(sl=True,fl=True)
    dialog.focus.restore()
    assert state()==before
    dialog.open_mesh()
    patch = dialog.patch
    assert len(patch.locked)==(7 if joint else 21)
    patch.all.setChecked(True)
    patch.submit()
    tick(lambda: patch.task is None)
    assert patch.candidate["locked"]==len(patch.locked) and state()==before
    patch.close()
    tick()
    dialog.submit()
    dialog.stop()
    tick(lambda: not ReadOnlyReview.live)
    assert dialog.report is None and state()==before
    dialog.close()
    assert panel.join.isEnabled()
    panel.create()
    n, = cmds.ls(type="pyrStitch")
    assert list(cmds.getAttr(n+".boundArcA")) == original["arcA"]
    cmds.undo()
    assert not cmds.ls(type="pyrStitch")
    cmds.redo()
    assert cmds.ls(type="pyrStitch")==[n]
    n2 = json.loads(cmds.pyrPreviewStitch(stitch=n))
    assert n2["saved"] and n2["a"]["arc"]==original["arcA"]
    panel.refresh(cloths[0],n)
    panel.inspect(True)
    stored = loaded(panel.dialog)
    assert stored["saved"] and stored["lines"]==original["lines"]
    cmds.setAttr(n+".reverseB",True)
    changed = state()
    panel.dialog.locate_picked()
    assert not panel.dialog.report and state()==changed
    panel.close_preview()
    cmds.setAttr(n+".enabled",False)
    cmds.file(rename=str(project/("pair-{}.mb".format(int(joint)))))
    path = cmds.file(save=True,type="mayaBinary")
    cmds.file(path,open=True,force=True)
    dlg = SeamDialog(panel,dict(stitch=n))
    disabled = loaded(dlg)
    assert dlg.flip.isChecked() and not dlg.trial_open()
    dlg.flip.setChecked(False)
    dlg.submit()
    assert not loaded(dlg)["reverse"] and cmds.getAttr(n+".reverseB")
    assert not disabled["enabled"] and disabled["reverse"] and dlg.mode.findData("gaps")==-1
    cmds.file(new=True,force=True)
    dlg.check()
    assert dlg.report is None and not dlg.locate.isEnabled()
    dlg.close()
    panel.close()
    tick()


def solved(project):
    from pyrrha_physics import scene
    from pyrrha_physics.seam_dialog import SeamDialog
    from pyrrha_physics._qt import QtWidgets
    from maya.api import OpenMaya as om
    for joint in (False,True):
        held = stitch.uneven_edges(project,joint)
        node, = cmds.ls(type="pyrStitch")
        settings = json.loads(cmds.pyrPreviewStitch(stitch=node))
        owners = [settings[k]["cloth"] for k in "ab"]
        shapes = [scene.validation_info(cmds.pyrValidate(cloth=c))["result"] for c in owners]
        parent = QtWidgets.QWidget()
        for cloth in dict.fromkeys(owners):
            scene.choose(cloth)
            dlg = SeamDialog(parent,dict(stitch=node))
            dlg.show()
            r = loaded(dlg)
            assert "gaps" not in r
            dlg.mode.setCurrentIndex(dlg.mode.findData("gaps"))
            dlg.first.setValue(45)
            before = state()
            dlg.submit()
            got = loaded(dlg)["gaps"]
            assert got["frame"] == [45]*15 and state()==before
            assert max(abs(x-y) for x,y in zip(got["maxMm"],held)) < .0001
            dlg.first.setValue(1)
            dlg.submit()
            g = loaded(dlg)["gaps"]
            assert state()==before
            if joint:
                peer = next(c for c in owners if c != cloth)
                cache = scene.cache_for(peer)
                for attr, bad in ((".boundOutputHash", "d"*64), (".boundSubstepHash", "e"*64),
                                  (".manifestPath", "wrong/"+cmds.getAttr(cache+".manifestPath"))):
                    cmds.setAttr(cache+attr,bad,type="string")
                    assert not dlg.source.current()
                    from pyrrha_physics import seam_review
                    try:
                        seam_review.Source(dict(stitch=node)).mounted(1,45)
                    except (ValueError, RuntimeError):
                        pass
                    else:
                        raise AssertionError("Mismatched peer accepted: "+attr)
                    cmds.undo()
                    dlg.source.verify()
            dlg.close()
            tick()
            measured = []
            for f in range(1,46):
                cmds.currentTime(f)
                def edge(shape,ids):
                    return [om.MVector(cmds.pointPosition(shape+".vtx[{}]".format(i),world=True)) for i in ids]
                x = edge(shapes[0],settings["a"]["ids"])
                y = edge(shapes[1],settings["b"]["ids"][::-1])
                measured.append([10*(p-(y[i//2]+y[(i+1)//2])*.5).length() for i,p in enumerate(x)])
            error = max(abs(max(row)-g["maxMm"][i]) for i,row in enumerate(zip(*measured)))
            assert error<.0001, error
            assert all(abs(g["maxMm"][i]-measured[f-1][i])<.0001 for i,f in enumerate(g["frame"]))
            print("Verified seam maxima, joint, member, discrepancy mm",joint,cloth,error)
        cmds.setAttr(node+".stiffness",123)
        dlg = SeamDialog(parent,dict(stitch=node))
        loaded(dlg)
        dlg.mode.setCurrentIndex(dlg.mode.findData("gaps"))
        dlg.submit()
        tick(lambda: dlg.task is None)
        assert not dlg.report and dlg.notice.text()
        dlg.close()
        parent.close()
        tick()


def test(project):
    pending(False,project)
    pending(True,project)


if __name__ == "__main__":
    run(solved if "--gpu" in sys.argv else test)
