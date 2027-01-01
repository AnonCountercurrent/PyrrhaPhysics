"""Exercise the sample cursor and selection through a real Manager and review process."""
from maya import cmds
from pyrrha_physics._qt import QtCore

from compare_samples import prepare, verify
from section_ui import stroke


def wait(view):
    from pyrrha_physics.compare_run import Review
    while view.job or Review.live:
        yield 40
    yield 80


def checks(root, log, shot):
    from pyrrha_physics import manager, scene
    from pyrrha_physics.i18n import tr

    cloth, paths = prepare(root / "GUI Test")
    cache = scene.cache_for(cloth)
    cmds.pyrBlendSubsteps(True, cloth=cloth)
    panel = manager.show()
    panel.tabs.setCurrentIndex(panel.CACHE)
    names = [p.parent.name for p in paths]
    manifest = cmds.getAttr(cache + ".manifestPath")
    for lang in ("zh", "en", "ja"):
        panel.language.setCurrentIndex(panel.language.findData(lang))
        scene.choose(cloth)
        panel.refresh(force=True)
        yield 300
        versions = panel.versions
        view = versions.inspect_differences(names[1])
        assert view, versions.info.text()
        yield 180
        assert view.windowTitle() == tr("Pyrrha · 比较缓存版本")
        assert view.substeps.text() == tr("比较共同记录的子步")
        assert view.substeps.isEnabled() and not view.substeps.isChecked()
        clip = cmds.currentTime(q=True), cmds.ls(selection=True)
        view.run.click()
        yield from wait(view)
        assert view.report and len(view.report.peak) == 5, view.note.text()
        view.substeps.click()
        assert view.substeps.isChecked() and not view.report
        view.threshold.setValue(0.)
        view.run.click()
        assert view.job and not view.substeps.isEnabled()
        yield from wait(view)
        job = view.report
        assert job, view.note.text()
        verify(job, paths[0], paths[1])
        view.first.click()
        assert job.first is not None and view.plot.frame == job.first
        view.worst.click()
        assert view.plot.frame == job.worst["frame"]
        area = view.plot.area()
        for i in (0, 1, 6, 15, 31, 43, 44):
            x = area.left() + i*area.width()/44
            where = QtCore.QPoint(round(x), round(area.center().y()))
            stroke(view.plot, QtCore.QEvent.MouseButtonPress, where, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
            assert view.plot.frame == job.time(i), (i, view.frame.value(), view.plot.frame)
        view.frame.setValue(-1.44)
        assert view.plot.frame == job.time(6)
        view.frame.stepUp()
        assert view.plot.frame == job.time(7)
        view.frame.stepDown()
        assert view.plot.frame == job.time(6)
        assert clip == (cmds.currentTime(q=True), cmds.ls(selection=True))
        view.pick.click()
        assert abs(cmds.getAttr(cache+".outSampleFrame") - job.time(6)) < 1.e-8, view.info.text()
        assert cmds.getAttr(cache+".outSampleWeight") == 0.
        assert cmds.ls(selection=True)[0].endswith(".vtx[{}]".format(job.vertex[6]))
        assert cmds.getAttr(cache+".manifestPath") == manifest and cmds.getAttr(cache+".blendSubsteps")
        yield 180
        for control in (view.first, view.worst, view.substeps, view.pick, view.jump, view.run):
            assert control.isVisible() and control.width() >= control.minimumSizeHint().width()
        shot(view, lang+"-compare")
        log("{} first={} peak={} selected={} samples={}".format(lang, job.first, job.worst, job.time(6), len(job.peak)))
        shape = view.source.verify()
        assert view.use_selection.isEnabled() and not view.whole.isEnabled()
        cmds.select(clear=True)
        view.use_selection.click()
        assert view.report is job and view.vertices is None and view.info.text()
        selected = (1, 5, 8, 12, 20)
        cmds.select([shape+".vtx[{}]".format(v) for v in selected], replace=True)
        view.use_selection.click()
        assert view.vertices == selected and view.whole.isEnabled() and not view.report
        assert not view.pick.isEnabled() and "5 / 25" in view.span.text()
        assert "vtx" in view.span.toolTip()
        cmds.select(shape+".f[0]", replace=True)
        view.use_selection.click()
        assert view.vertices == selected and view.whole.isEnabled()
        cmds.select(clear=True)
        before = cmds.currentTime(q=True)
        view.run.click()
        assert not view.whole.isEnabled() and not view.use_selection.isEnabled()
        yield from wait(view)
        subset = view.report
        assert subset and subset.source.vertices == selected, view.note.text()
        verify(subset, paths[0], paths[1])
        assert cmds.currentTime(q=True) == before and not cmds.ls(selection=True)
        view.first.click()
        assert view.plot.frame == subset.first
        view.worst.click()
        view.pick.click()
        yield 100
        vertex = subset.worst["vertex"]
        assert cmds.ls(selection=True)[0].endswith(".vtx[{}]".format(vertex))
        assert view.vertices == selected and view.report is subset and vertex in selected
        assert abs(cmds.getAttr(cache+".outSampleFrame") - subset.worst["frame"]) < 1.e-8
        for widget in (view.use_selection, view.whole, view.substeps, view.pick):
            assert widget.isVisible() and widget.width() >= widget.minimumSizeHint().width()
        shot(view, lang+"-selection")
        view.use_selection.click()
        assert view.vertices == (vertex,) and not view.report
        view.whole.click()
        assert view.vertices is None and not view.span.toolTip() and not view.whole.isEnabled()
        assert view.substeps.isChecked() and not view.report
        for key in (names[2], names[3]):
            view.choose.setCurrentIndex(view.choose.findData(key))
            assert not view.report and not view.pick.isEnabled() and view.run.isEnabled()
            assert not view.substeps.isEnabled() and not view.substeps.isChecked()
        view.choose.setCurrentIndex(view.choose.findData(names[1]))
        assert view.substeps.isEnabled() and not view.substeps.isChecked()
        view.substeps.click()
        view.run.click()
        view.stop.click()
        yield from wait(view)
        assert view.run.isEnabled() and not view.report and not view.pick.isEnabled()
        view.close()
        yield 150
