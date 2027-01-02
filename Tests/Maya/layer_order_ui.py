"""Maya order inspector leaves the preflight decision, timeline and selections alone."""
from maya import cmds

from inspection_fixture import run, state, tick, languages
from layer_order_check import setup
from layer_task import files


def open_order(a):
    from pyrrha_physics.layer_dialog import JointDialog
    from pyrrha_physics._qt import QtWidgets
    class Idle:
        active = False
    frame = QtWidgets.QWidget()
    owner = JointDialog(frame,Idle(),a)
    owner.show()
    tick()
    assert not owner.order_button.isVisibleTo(owner)
    owner.inspect()
    assert owner.report and owner.order_button.isVisibleTo(owner), owner.status.text()
    owner.open_order()
    dlg = owner.order_dialog
    assert dlg and not dlg.run.isEnabled(), owner.status.text()
    tick()
    return frame,owner,dlg


def check(d):
    d.submit()
    tick(lambda:d.source.token is None)
    assert d.report, (d.notice.text(),d.notice.toolTip())
    return d.report


def guard_cases(project):
    from physical import grid
    from layer_order_check import request
    from pyrrha_physics import layer_capture
    from fixture import expect_error
    a,b = setup()
    summary,stamp = layer_capture.inspect(a,b,order_stamp=True)
    q = dict(first=a,second=b,stamp=stamp)
    outside = summary["members"][1]["source"]
    # Move a non-witness vertex away from the other sheet. The global
    # minimum and its coordinates can remain identical.
    cmds.setKeyframe(outside+".pnts[24].pnty",time=0,value=.08)
    other,current = layer_capture.inspect(a,b,order_stamp=True)
    assert stamp!=current and other["gapMm"]==summary["gapMm"]
    expect_error(lambda:request("verify",q))
    cmds.undo()
    assert request("verify",q)
    cmds.redo()
    expect_error(lambda:request("verify",q))

    a,b = setup()
    body = grid(3,3,"support",-.01,2.)
    cmds.setAttr(body+".translateX",-2)
    cmds.setAttr(body+".translateZ",-2)
    cmds.select(body)
    cmds.pyrCreateCollider()
    tick()
    frame,owner,d = open_order(a)
    original = owner.report
    assert original["layersClear"] and not original["clear"] and not owner.start.isEnabled()
    assert any(not row["clear"] for row in original["contacts"])
    d.inner.setCurrentIndex(1)
    d.direction.setCurrentIndex(2)
    d.center[0].setValue(1.)
    d.center[2].setValue(2.)
    assert check(d)["state"]=="ordered"
    assert owner.report is original and not owner.start.isEnabled()
    owner.submit()
    assert owner.report is original and not owner.start.isEnabled()
    d.focus_faces()
    name = cmds.rename("outside","otherGarment")
    d.focus_faces()
    assert not d.report and not d.locate.isEnabled()
    owner.close()
    frame.close()
    tick()
    path = project/"order.mb"
    cmds.file(rename=str(path))
    cmds.file(save=True,type="mayaBinary")
    cmds.file(str(path),open=True,force=True)
    tick()
    before = state()
    frame,owner,d = open_order(a)
    d.inner.setCurrentIndex(1)
    d.direction.setCurrentIndex(2)
    d.submit()
    d.close()
    tick()
    assert state()==before and not owner.start.isEnabled()
    owner.open_order()
    d = owner.order_dialog
    d.inner.setCurrentIndex(1)
    d.direction.setCurrentIndex(2)
    d.submit()
    cmds.file(str(path),open=True,force=True)
    tick()
    owner.sync()
    assert not owner.report and not owner.start.isEnabled() and not d.source.token
    owner.close()
    frame.close()
    tick()


def test(project):
    for distance in (2.,-.8,-2.):
        a,b = setup(distance)
        tick()
        frame,owner,d = open_order(a)
        allow = abs(distance)>.8
        report = owner.report
        assert report["clear"]==allow and owner.start.isEnabled()==allow
        assert owner.probe_button.isHidden()
        inner,outer = report["members"]
        d.inner.setCurrentIndex(1)
        d.direction.setCurrentIndex(2)
        d.offset.setValue(1.)
        cmds.select(inner["result"]+".f[0]")
        before = state(),files(project)
        d.take()
        assert d.origin and d.origin["face"]==0, d.notice.toolTip()
        r = check(d)
        expect = "ordered" if distance>0 else "reversed"
        assert r["valid"]==5 and r["state"]==expect and d.locate.isEnabled()
        assert d.hint.text() and d.report["lines"][0]["inner"]["id"]==inner["clothId"]
        d.goto(2)
        assert d.selected[0]==2
        def unchanged():
            assert owner.report is report and allow==owner.start.isEnabled()
            assert d.report is r and d.selected[0]==2 and d.origin["face"]==0
            assert d.direction.currentIndex()==2 and d.inner.currentData()==inner["clothId"]
            assert before==(state(),files(project))
        if distance==2.:
            languages(d,unchanged)
        unchanged()
        d.focus_faces()
        assert len(cmds.ls(sl=True,long=True))==2 and cmds.currentTime(q=True)==6
        d.invert()
        assert not d.report and not d.locate.isEnabled() and state()==before[0]
        assert check(d)["state"]!=expect and owner.start.isEnabled()==allow
        d.focus_faces()
        cmds.select("inside")
        d.stop()
        assert cmds.ls(sl=True)==["inside"]
        d.direction.setCurrentIndex(2)
        d.inner.setCurrentIndex(2)
        assert not d.origin
        cmds.select(inner["source"]+".f[0]")
        d.take()
        assert not d.origin and d.notice.text()
        d.inner.setCurrentIndex(1)
        d.center[0].setValue(19.75)
        d.center[1].setValue(0.)
        d.center[2].setValue(1.25)
        region = check(d)
        assert region["state"]=="uncertain" and region["valid"]==4
        invalid, = [i for i,row in enumerate(region["lines"]) if row["state"]=="uncertain"]
        d.goto(invalid)
        assert not d.locate.isEnabled()
        d.goto(0)
        assert d.locate.isEnabled()
        d.reference.setCurrentIndex(2)
        d.submit()
        assert d.report is None and d.notice.text() and owner.checked()==(a,b)
        d.reference.setCurrentIndex(0)
        d.submit()
        d.stop()
        tick()
        assert d.source.token is None and not d.report and owner.report is report
        d.submit()
        d.invert()
        tick()
        assert not d.report
        check(d)
        assert owner.checked()==(a,b)
        cmds.setKeyframe("outside.translateY",time=0,value=.42)
        d.focus_faces()
        assert not d.report and not d.locate.isEnabled()
        owner.sync()
        assert not owner.report and not owner.start.isEnabled()
        owner.close()
        frame.close()
        tick()
    guard_cases(project)
    print("Layer order UI, stale inputs, missing neighbors and blocked preflight passed")


if __name__ == "__main__":
    run(test)
