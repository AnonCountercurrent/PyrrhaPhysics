"""Artist workflow from target selection through an isolated Alembic import."""
from hashlib import sha256
import json
import os
import time

from maya import cmds
from fixture import only,swatch
from playback import diagnostic
from wrap import make_target


def checks(root,log,trigger):
    from pyrrha_physics import manager,menu,tasks
    from pyrrha_sequence import Sequence
    from pyrrha_sequence.exchange import published
    controller = tasks.instance()
    delivery = controller.delivery

    def grab(name):
        assert view.grab().save(str(root/("43-"+name+".png")))
        bar = view.tabs.currentWidget().horizontalScrollBar()
        if bar.maximum():
            log("More minimum widths "+str([w.minimumSizeHint().width() for w in
                   (page,page.form,page.uv,page.target,page.unchecked,page.space,page.start,page.end)]))
            header = view.tabs.currentWidget().widget()
            log("Width {}/{} | sizes {}".format(header.width(),header.minimumSizeHint().width(),
                [(w.text(),w.minimumSizeHint().width(),w.width()) for w in
                 (page.full,page.bind,page.abc,page.open_sequence,page.open_abc,page.source,page.fresh,
                  page.check,page.go,page.recent)]))
        assert bar.maximum()==0,(name,bar.maximum(),view.size())

    def wait():
        end = time.monotonic()+60
        while controller.active:
            assert time.monotonic()<end,(controller.phase,controller.message)
            yield 80
        yield 250

    swatch()
    cloth = cmds.pyrCreateCloth()
    trigger("Export Deformation…")
    view = manager.show()
    view.setFixedSize(292,790)
    page = view.output
    yield 1700
    assert view.tabs.currentIndex()==view.OUTPUT and not page.form.isVisible()
    assert "缓存" in page.source.text()
    cmds.pyrAttachCache(diagnostic("first"))
    yield 550
    assert "诊断" in page.source.text() and page.form.isVisible(),page.source.text()
    page.abc.click()
    page.check.click()
    assert page.go.isEnabled(),page.note.text()
    page.end.setValue(2)
    assert not page.go.isEnabled()
    page.check.click()
    assert page.go.isEnabled(),page.note.text()
    cmds.pyrAttachCache(diagnostic("other"))
    page.go.click()
    assert not controller.active and not page.go.isEnabled()
    yield 400
    page.check.click()
    assert page.go.isEnabled(),page.note.text()
    page.go.click()
    assert controller.active and view.cancel.isVisible(),view.status.text()
    view.cancel.click()
    assert controller.phase=="cancelled" and not delivery.sequence
    yield 450
    _,model,_ = make_target()
    cmds.select(model)
    node = cmds.pyrBindWrap(cloth=cloth)
    cmds.select(model)
    view = menu.wrap_page()
    yield 350
    view.wraps.export_result.click()
    assert view.tabs.currentIndex()==view.OUTPUT and page.chosen()[0]==node
    page.check.click()
    assert not page.go.isEnabled() and "间隔" in page.note.text(),page.note.text()
    page.unchecked.click()
    page.check.click()
    assert page.go.isEnabled(),page.note.text()
    grab("unchecked")
    page.go.click()
    yield from wait()
    assert controller.phase=="exported",controller.message
    assert Sequence(delivery.sequence).info["allowUnchecked"] and not delivery.package
    assert page.audit.isEnabled() and page.audit.isVisible()
    page.audit.click()
    yield 300
    check = page.audit_dialog
    assert "RMS" in check.result.toPlainText(), check.result.toPlainText()
    assert check.grab().save(str(root/"43-readback.png"))
    check.close()
    yield 150
    page.cache.click()
    assert view.tabs.currentIndex()==view.CACHE
    view.output_link.click()
    assert page.chosen()[0]==cloth and not page.unchecked.isVisible()
    log("Diagnostic, stale preview, cancellation, unchecked wrap and sequence-only publication OK")
    manager.close()
    yield 400

    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    data = json.loads((project/"data"/demo/"contact.json").read_bytes())
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file((project/data["scene"]).as_posix(),open=True,force=True)
    cmds.currentTime(60)
    cmds.select("Display")
    node = only("pyrWrap")
    armed = cmds.getAttr(only("pyrCache")+".manifestPath")
    trigger("Export Deformation…")
    view = manager.show()
    view.setFixedSize(316,865)
    page = view.output
    yield 950
    assert page.chosen()[0]==node and page.target.count()==2
    assert (page.start.value(),page.end.value())==(0,120)
    page.start.setValue(53)
    page.end.setValue(63)
    page.space.setCurrentIndex(page.space.findData("object"))
    assert page.uv.findData("map1")>=0,page.uv.count()
    page.uv.setCurrentIndex(page.uv.findData("map1"))
    page.check.click()
    assert page.go.isEnabled() and not page.unchecked.isVisible(),page.note.text()
    assert "822" in page.note.text() and "30" in page.source.text(),page.source.text()
    yield 390
    assert page.go.isEnabled(),page.note.text()
    grab("preview")
    page.go.click()
    grab("sample")
    assert controller.active and not view.run_button.isEnabled() and view.cancel.isVisible()
    manager.close()
    yield 420
    trigger("Export Deformation…")
    view = manager.show()
    view.setFixedSize(316,865)
    page = view.output
    if controller.active:
        assert view.cancel.isVisible() and not page.go.isEnabled(),controller.phase
        grab("progress")
    yield from wait()
    assert controller.phase=="exported",controller.message
    assert (page.start.value(),page.end.value())==(53,63)
    assert page.space.currentData()=="object" and page.uv.currentData()=="map1"
    assert not page.go.isEnabled() and page.abc.isChecked()
    assert page.open_sequence.isVisible() and page.open_abc.isVisible()
    assert cmds.currentTime(q=True)==60 and cmds.ls(sl=True)==["Display"]
    assert cmds.getAttr(only("pyrCache")+".manifestPath")==armed
    seq = Sequence(delivery.sequence)
    assert seq.mesh.vertex_count==822 and list(seq.frames)==list(range(53,64))
    pack = published(delivery.package,seq.info["id"],sha256(delivery.sequence.read_bytes()).hexdigest())
    assert pack["target"]["wrapId"]==cmds.ls(node,uuid=True)[0]
    assert pack["bindFrame"]==0 and pack["space"]=="object" and pack["fps"]==30
    assert delivery.receipt["gapLowerMm"]>=1.0 and not delivery.receipt["changedTriangles"]
    log("Confirmed take {} -> {} with {} mm clearance".format(
        seq.info["id"],pack["id"],delivery.receipt["gapLowerMm"]))
    grab("ready")
    view.setFixedSize(230,730)
    yield 550
    grab("narrow")
    view.tabs.currentWidget().ensureWidgetVisible(page.open_abc)
    yield 300
    grab("narrow-results")
    assert "UI error" not in (root/"steps.log").read_text("utf8")
    manager.close()
    yield 200
