"""Small public meshes for interaction, translation, resizing and undo checks."""
from maya import cmds

from collider_start_test import tip
from layer_cache import setup
from layer_task import state
from resolution_test import selection


def proxy_checks(panel, log, shot):
    from pyrrha_physics import i18n, scene, tasks
    garments = setup()
    a, b = [g["cloth"] for g in garments]
    scene.choose(a)
    body = tip()
    cmds.select("inner")
    panel.refresh(force=True)
    panel.tabs.setCurrentIndex(panel.SIMULATION)
    panel.mode.setCurrentIndex(1)
    for _ in range(100):
        if tasks.instance().probe.device:
            break
        yield 100
    assert tasks.instance().probe.device
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        panel.setFixedSize(260, 795)
        yield 330
        assert cmds.undoInfo(q=True, state=True)
        before = state()
        panel.check_button.click()
        yield 175
        assert panel.proxy_button.isVisible(), panel.check_label.text()
        assert panel.proxy_button.text() == i18n.tr("定位代理冲突面")
        assert "0.478636" in panel.check_label.text() and before == state(), panel.check_label.text()
        area = panel.tabs.currentWidget()
        area.ensureWidgetVisible(panel.proxy_button)
        yield 120
        assert not area.horizontalScrollBar().maximum()
        shot(panel, code+"-proxy")
        panel.setFixedSize(438, 803)
        yield 220
        assert panel.language.currentData() == code
        panel.joint.click()
        yield 160
        dialog = panel.layer_dialog
        assert dialog.names() == (a, b)
        dialog.check.click()
        yield 215
        assert not dialog.start.isEnabled() and before == state(), dialog.status.text()
        assert dialog.chosen()["member"] == "self"
        assert not dialog.contacts.horizontalScrollBar().maximum()
        shot(dialog, code+"-pair-proxy")
        row = dialog.chosen()
        dialog.select.click()
        yield 160
        assert selection() == (row["source"], [row["firstFace"], row["secondFace"]])
        yield 230
        log("Undoing {} at {}".format(cmds.undoInfo(q=True, undoName=True), state()))
        assert not cmds.undoInfo(q=True, undoQueueEmpty=True)
        cmds.undo()
        cmds.currentTime(before[0])
        yield 155
        assert state() == before, (before, state(), cmds.undoInfo(q=True, undoName=True))
        dialog.close()
        yield 170
        panel.check_button.click()
        panel.proxy_button.click()
        assert selection() == (row["source"], [row["firstFace"], row["secondFace"]])
        yield 230
        log("Undoing {} at {}".format(cmds.undoInfo(q=True, undoName=True), state()))
        assert not cmds.undoInfo(q=True, undoQueueEmpty=True)
        cmds.undo()
        cmds.currentTime(before[0])
        yield 155
        assert state() == before, (before, state(), cmds.undoInfo(q=True, undoName=True))
        log(code+" proxy conflict, blocker, paired and single selection checked")
    cmds.setAttr(body+".selfContact", False)
    panel.refresh(force=True)
    panel.check_button.click()
    yield 150
    assert not panel.proxy_button.isVisible()
    assert "Tip" in panel.check_label.text()
    assert not tasks.instance().active


def checks(root, log, shot):
    from pyrrha_physics import manager
    # Maya may still be loading its startup plug-ins with undo suspended.
    for _ in range(150):
        if cmds.undoInfo(q=True, state=True):
            break
        yield 100
    assert cmds.undoInfo(q=True, state=True)
    panel = manager.show()
    yield 600
    yield from proxy_checks(panel, log, shot)
    yield from probe_checks(panel, root, log, shot)
    yield from grip_checks(panel, log, shot)
    yield from support_checks(panel, log, shot)
    yield from area_checks(panel, log, shot)
    yield from band_checks(panel, log, shot)
    yield from display_checks(panel, log, shot)
    yield from obstacle_checks(panel, log, shot)
    yield from hold_checks(panel, log, shot)
    manager.close()


def probe_checks(panel, root, log, shot):
    import slot_rig as rig
    from layer_ui import wait_for
    from pyrrha_physics import scene, tasks
    from pyrrha_physics.layer_plot import GapDialog
    from pyrrha_physics.i18n import tr
    cmds.workspace(root.parents[1].as_posix(), openWorkspace=True)
    nodes, solver, tip, goal, blend = rig.build()
    rig.opening(blend)
    scene.choose(nodes[0])
    cmds.currentTime(21)
    cmds.select("Band")
    panel.refresh(force=True)
    panel.mode.setCurrentIndex(1)
    task = tasks.instance()
    record = None
    assert not panel.record_substeps.isChecked()
    panel.record_substeps.click()
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 330
        before = state()
        panel.joint.click()
        yield 190
        host = panel.layer_dialog
        assert host.record_substeps.isChecked()
        assert host.record_substeps.text() == panel.record_substeps.text() == tr("记录子步位置")
        host.check.click()
        yield 185
        assert host.report and host.start.isEnabled(), host.status.text()
        assert "MiB" in host.record_substeps.toolTip()
        shot(host, code+"-substep-pair")
        host.probe_button.click()
        yield 190
        setup = host.probe_dialog
        assert setup and setup.isVisible(), host.status.text()
        setup.body.setCurrentIndex(setup.body.findData(rig.uid(tip)))
        setup.first.setValue(9)
        setup.last.setValue(43)
        setup.point[1].setValue(7.5)
        setup.point[2].setValue(8)
        setup.edge.setValue(620)
        setup.scan.click()
        yield 180
        assert state() == before and "1.2983" in setup.status.text(), setup.status.text()
        shot(setup, code+"-targets")
        setup.use.click()
        yield 200
        assert host.probe and host.probe["collider"] == rig.uid(tip)
        if not record:
            host.start.click()
            yield from wait_for(task, "complete", log)
            record = task.layers.result
            for doc in (record.doc, record.peer):
                assert doc["subframePositions"]["bytes"] > 0
        else:
            host.close()
        yield 160
        before = state()
        trace = GapDialog(panel, task, record, "Band + Outer")
        trace.show()
        yield 300
        trace.choose(next(p for p in trace.trace.series.points if p.step % trace.trace.substeps))
        assert trace.notice.text() == tr("此版本已记录所选子步，挂载后可定位到实算姿态。")
        assert state() == before
        trace.sections.click()
        yield 230
        view = trace.section_dialog
        assert view and len(view.rows) == 137, trace.notice.text() if not view else view.status.text()
        view.scrub.setValue(36)
        assert view.rows[36]["proxy"]["order"] == "between"
        yield 220
        assert "mm" in view.axial.text() and view.tightest.isEnabled()
        shot(view, code+"-section")
        view.tightest.click()
        assert view.scrub.value() == view.tightest_index and state() == before
        view.scrub.setValue(0)
        assert "mm" not in view.axial.text()
        view.scrub.setValue(36)
        view.minimum.click()
        assert state() == before
        view.refresh.click()
        yield 140
        assert len(view.rows) == 35 and state() == before, view.status.text()
        view.original.click()
        assert len(view.rows) == 137 and state() == before
        view.close()
        assert trace.drives.isVisible()
        trace.drives.click()
        yield 310
        drives = trace.drive_dialog
        assert drives and drives.values, (trace.notice.text(), drives.note.toolTip() if drives else "")
        assert all(v.identity == rig.uid(goal) and v.owner == 1 for v in drives.values)
        assert before == state()
        group = drives.table.topLevelItem(0)
        peak = next(group.child(i) for i in range(group.childCount()) if group.child(i).text(0)==tr("最大单点偏差"))
        drives.table.setCurrentItem(peak)
        metric = drives.selected()
        assert metric.indexed and drives.pick.isEnabled()
        drives.pick.click()
        yield 150
        from pyrrha_physics.locate import selected_vertices
        outer = scene.validation_info(cmds.pyrValidate(cloth=nodes[1]))
        vertex, = selected_vertices(outer["result"],outer["vertices"],drives.hint.text())
        assert "vtx[{}]".format(vertex) == metric.component, (vertex,metric.component)
        drives.jump.click()
        yield 155
        assert abs(cmds.currentTime(q=True)-metric.frame)<1.e-4
        shot(drives, code+"-member")
        drives.close()
        cmds.currentTime(before[0])
        cmds.select(list(before[1]), replace=True)
        scene.choose(nodes[0])
        trace.close()
        log(code+" Goal sweep, substep cache, measured probe and driver selection passed")
        yield 130
    panel.record_substeps.click()

    yield from blend_checks(panel, nodes, record, log, shot)
    yield from goal_pose_checks(panel, nodes[0], record, log, shot)


def blend_checks(panel, nodes, record, log, shot):
    from pyrrha_physics import scene
    from pyrrha_physics.display_dialog import DisplayDialog
    from pyrrha_physics.i18n import tr
    scene.choose(nodes[0])
    cmds.pyrAttachLayers(record.path.relative_to(scene.project()).as_posix())
    cmds.currentTime(18.125)
    caches = [scene.cache_for(node) for node in nodes]
    panel.tabs.setCurrentIndex(panel.CACHE)
    page = panel.tabs.currentWidget()
    versions = panel.versions
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        panel.setFixedSize(260, 795)
        panel.refresh(force=True)
        page.ensureWidgetVisible(versions.blend)
        yield 330
        before = state()
        assert versions.blend.isVisible() and not versions.blend.isChecked()
        assert versions.blend.text() == tr("两件同时线性插值")
        versions.blend.click()
        yield 310
        assert versions.blend.isChecked(), versions.info.toolTip()
        assert versions.blend_note.isVisible() and not page.horizontalScrollBar().maximum()
        assert all(abs(cmds.getAttr(c+".outSampleWeight")-.5)<.00001 for c in caches)
        assert state() == before
        shot(panel, code+"-blend")
        dialog = DisplayDialog(panel, final="Band")
        dialog.assign("obstacles", ["Outer"])
        dialog.first.setValue(18)
        dialog.last.setValue(19)
        dialog.show()
        yield 180
        dialog.grid.click()
        assert dialog.steps.value() == 4
        dialog.percent.setValue(50)
        dialog.run.click()
        yield 190
        assert dialog.report, dialog.status.text()
        assert dialog.details.toPlainText().count("50.00%") == 2, dialog.details.toPlainText()
        shot(dialog, code+"-blend-details")
        dialog.close()
        versions.blend.click()
        yield 150
        assert not versions.blend.isChecked() and not versions.blend_note.isVisible()
        assert all(cmds.getAttr(c+".outSampleWeight") == 0. for c in caches)
        assert state() == before
        log(code+" paired interpolation, display sources and reset passed")
    panel.setFixedSize(438, 803)


def goal_pose_checks(panel, cloth, record, log, shot):
    from pyrrha_physics import i18n, scene, wrap_scene
    scene.choose(cloth)
    cmds.pyrAttachLayers(record.path.relative_to(scene.project()).as_posix())
    cmds.currentTime(18)
    cache = scene.cache_for(cloth)
    assert cmds.getAttr(cache+".outStatus") == "cache"
    visible = wrap_scene.display(cache)
    cmds.select(visible+".vtx[202:204]")
    node = cmds.pyrCreateConstraint(kind="goal", cloth=cloth)
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 220
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
        section = panel.constraints
        section.choose(node)
        yield 140
        assert section.goal_pose.text() == i18n.tr("从模拟姿态取形…")
        assert section.goal_pose.isEnabled()
        section.goal_pose.click()
        yield 180
        view = section.goal_dialog
        assert view and view.isVisible(), section.notice.text()
        assert view.stamp["frame"] == 18 and view.stamp["count"] == 3
        cmds.select("Tip")
        view.pick_ref.click()
        view.full.setValue(24)
        view.strength.setValue(.7)
        yield 210
        assert view.fade.isChecked() and "Tip" in view.space.text(), view.status.text()
        shot(view,code+"-pose-goal")
        view.apply.click()
        yield 200
        target = scene.target_for(node)
        assert target and target.startswith("|Tip|"), section.notice.text()
        assert not cmds.getAttr(target+".visibility") and cmds.getAttr(cache+".outStatus") == "cache"
        assert abs(cmds.getAttr(node+".strength", time=21)-.35) < 1.e-6
        cmds.undo()
        yield 180
        assert not scene.target_for(node) and not cmds.objExists(target)
        log(code+" Pose capture, reference, Goal fade and undo passed")


def band_checks(panel, log, shot):
    import ribbon_rig
    from pyrrha_physics import scene, i18n
    r = ribbon_rig.build(72,display=False)
    cloth = r["cloth"]
    scene.choose(cloth)
    target = cmds.createNode("transform",name="Carrier")
    for code in ("en","ja","zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 190
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
        yield 160
        panel.constraints.band.click()
        yield 200
        view = panel.constraints.band_dialog
        assert view.windowTitle()==i18n.tr("长带分段释放")
        cmds.select(target)
        view.pick_target.click()
        view.use_fixed.click()
        assert view.strip and len(view.strip.rows)==73,view.report.toPlainText()
        view.reverse.click()
        assert view.strip.rows[0][0]==504
        view.reverse.click()
        view.groups.setValue(6)
        view.low.setValue(12)
        view.high.setValue(85)
        view.blend.setValue(30)
        view.weight.setValue(.3)
        view.check.click()
        yield 200
        assert view.plan and view.build.isEnabled() and view.plan["mixed"],view.report.toPlainText()
        shot(view,code+"-band")
        view.build.click()
        yield 200
        assert len(scene.constraints(cloth))==6 and view.existing.count()==6,view.report.toPlainText()
        view.first.setValue(46)
        view.edit.click()
        yield 160
        node = view.existing.currentText()
        assert cmds.keyframe(node+".strength",query=True,timeChange=True)==[46,51],view.report.toPlainText()
        cmds.undo()
        cmds.undo()
        yield 190
        assert not scene.constraints(cloth)
        view.first.setValue(12)
        view.kind.setCurrentIndex(view.kind.findData("grab"))
        view.check.click()
        yield 150
        assert view.plan and view.plan["exposure"]["hits"] and not view.build.isEnabled(),view.report.toPlainText()
        shot(view,code+"-blocked")
        view.select_issue.click()
        assert ".vtx[" in cmds.ls(sl=True)[0],view.report.toPlainText()
        view.close()
        yield 160
        log(code+" ribbon arc, weight blend, grouped undo and occlusion checks passed")


def support_checks(panel, log, shot):
    from pyrrha_physics import scene, i18n
    from surface import setup
    _, cloth, shape = setup(45)
    control = cmds.spaceLocator(name="HeightControl")[0]
    cmds.currentTime(18)
    scene.choose(cloth)
    yield 260
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 220
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
        section = panel.constraints
        section.kind.setCurrentIndex(section.kind.findData("hold"))
        assert section.kind.currentText() == i18n.tr("Hold · 单向托举")
        cmds.select(shape+".vtx[2:6]")
        section.create.click()
        yield 300
        node, = cmds.ls(type="pyrConstraint")
        assert section.node == node and cmds.getAttr(node+".strength") == 0.
        cmds.select(control)
        section.pick.click()
        yield 240
        assert scene.target_for(node) == "|HeightControl", section.notice.text()
        assert "+Y" in section.binding.text() and not section.pull.isHidden()
        section.pull.click()
        yield 260
        view = section.pull_dialog
        assert view.keep.isChecked() and not view.release.isEnabled() and not view.steps[2].isEnabled()
        assert not view.stay_zero.isEnabled() and not view.stay_zero.isChecked()
        assert [w.value() for w in view.steps[:2]] == [18,22]
        view.keep.click()
        assert view.release.isEnabled() and view.steps[2].isEnabled()
        view.keep.click()
        view.write.click()
        yield 200
        for frame, value in ((1,0.), (18,0.), (20,.5), (22,1.), (45,1.)):
            assert abs(cmds.getAttr(node+".strength", time=frame)-value)<1.e-6, view.status.text()
        shot(view, code+"-support")
        cmds.undo()
        assert not cmds.keyframe(node+".strength", q=True)
        view.close()
        cmds.delete(node)
        log(code+" Hold target, ramp through the end and undo passed")
        yield 180


def area_checks(panel, log, shot):
    from layer_ui import wait_for
    from pyrrha_physics import i18n, scene, tasks
    from pyrrha_physics.report_dialog import Report
    from surface import setup
    _, cloth, shape = setup(12)
    scene.choose(cloth)
    cmds.setAttr(cmds.ls(type="pyrSolver")[0]+".gravityY", -9.81)
    cmds.select(shape+".vtx[0:15]")
    pin = cmds.pyrCreateConstraint(kind="pin", cloth=cloth)
    cmds.select(shape+".vtx[7]")
    cmds.pyrSetWeights(node=pin, value=.05, selectedVertices=True)
    cmds.select(cloth)
    task = tasks.instance()
    task.start(physics=True)
    yield from wait_for(task, "complete", log)
    relative = (task.directory/"result.json").relative_to(scene.project()).as_posix()
    cmds.pyrAttachCache(relative, cloth=cloth)
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 250
        panel.refresh(force=True)
        scene.choose(cloth)
        view = Report(panel, task, relative, "Area")
        view.show()
        for _ in range(100):
            if not view.timer.isActive():
                break
            yield 60
        group = view.table.topLevelItem(0)
        assert group, (view.note.text(), view.note.toolTip())
        entries = {group.child(i).text(0): group.child(i) for i in range(group.childCount())}
        assert i18n.tr("折算静止面积") in entries and i18n.tr("面积加权均方根峰值") in entries, entries
        view.table.setCurrentItem(entries[i18n.tr("最坏点绘制权重")])
        value = view.selected()
        assert value.indexed and value.component == "vtx[7]" and "0.05" in value.value, value
        assert view.pick.isEnabled(), view.hint.text()
        view.pick.click()
        yield 180
        assert cmds.ls(selection=True, flatten=True)[0].endswith("."+value.component), view.hint.text()
        view.jump.click()
        yield 200
        assert abs(cmds.currentTime(q=True)-value.frame)<1.e-4, view.hint.text()
        shot(view, code+"-area")
        view.first.setValue(3)
        view.last.setValue(2)
        view.apply_range.click()
        assert not view.pick.isEnabled() and not view.values and not view.jump.isEnabled()
        view.last.setValue(6)
        view.apply_range.click()
        yield 300
        assert view.values and all(3 <= v.frame <= 6 for v in view.values)
        assert "F3" in view.note.text() and "6" in view.note.text(), view.note.text()
        view.whole.click()
        yield 300
        assert any(v.frame == value.frame and v.component == value.component for v in view.values)
        assert abs(cmds.currentTime(q=True)-value.frame)<1.e-4
        view.close()
        log(code+" drive area, peak vertex selection and subframe navigation checked")
        yield 155


def grip_checks(panel, log, shot):
    from grip_test import prepare
    from pyrrha_physics import scene, i18n
    nodes, grab, goal, tip = prepare()
    scene.choose(nodes[0])
    weights = cmds.getAttr(grab + ".weights")
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 220
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
        panel.constraints.choose(grab)
        yield 200
        panel.constraints.pull.click()
        yield 220
        view = panel.constraints.pull_dialog
        assert view.vertex.value() == 203
        assert view.release.itemText(view.release.findData(0)) == i18n.tr("在松开帧瞬间释放")
        assert view.release.currentData()==1
        assert panel.constraints.grab_settings.isVisible()
        assert view.release.itemText(view.release.findData(3)) == i18n.tr("三次渐退")
        before = state()
        view.live.click()
        yield 250
        assert "160.000" in view.details.text() and "164.826" in view.details.text(), (
            view.details.text(), view.status.text(), view.status.toolTip())
        assert view.apply_patch.isEnabled() and before == state()
        assert view.details.text().count("mm²") == 2, view.details.text()
        shot(view, code+"-grip")
        view.radius.setValue(14)
        assert not view.apply_patch.isEnabled()
        view.live.click()
        view.apply_patch.click()
        yield 200
        assert len([w for w in cmds.getAttr(grab+".weights") if w]) == 31, view.status.toolTip()
        from pyrrha_physics.locate import selected_vertices
        painted = cmds.getAttr(grab+".weights")
        view.contact.click()
        yield 180
        near = view.contact_dialog
        assert near and near.body.currentData()==cmds.ls(tip,uuid=True)[0], view.status.toolTip()
        assert near.frame.value()==29 and near.vertex.value()==203 and near.source.count()==1
        before_contact = state()
        near.keep.click()
        near.check.click()
        assert "10 / 31" in near.details.text() and not near.commit.isEnabled()
        near.limit.setValue(2.25)
        near.check.click()
        yield 185
        assert near.commit.isEnabled() and "11 / 31" in near.details.text(), (
            near.details.text(),near.status.text(),near.status.toolTip())
        assert before_contact == state()
        shot(near,code+"-clearance")
        snapshot = scene.validation_info(cmds.pyrValidate(cloth=nodes[0]))
        for which,count in ((near.inside,11),(near.outside,20)):
            which.click()
            yield 175
            selected = selected_vertices(snapshot["result"],snapshot["vertices"],near.status.toolTip())
            assert len(selected)==count
            cmds.undo()
            yield 130
        assert before_contact==state()
        near.side.setCurrentIndex(near.side.findData(-1))
        assert not near.inside.isEnabled() and not near.commit.isEnabled()
        near.check.click()
        assert near.outside.isEnabled() and not near.commit.isEnabled()
        near.side.setCurrentIndex(near.side.findData(0))
        near.limit.setValue(1.)
        near.check.click()
        assert "3 / 31" in near.details.text() and not near.commit.isEnabled()
        near.limit.setValue(2.25)
        near.check.click()
        assert near.commit.isEnabled()
        near.commit.click()
        yield 130
        values = cmds.getAttr(grab+".weights")
        assert sum(v>0 for v in values)==11 and abs(sum(values)-sum(painted))<1.e-9
        cmds.undo()
        assert cmds.getAttr(grab+".weights")==painted
        near.close()
        yield 160
        log(code+" grip clearance, both selections, side, weight capacity and undo checked")
        cmds.undo()
        yield 200
        assert cmds.getAttr(grab+".weights") == weights
        view.replace.setChecked(True)
        view.release.setCurrentIndex(view.release.findData(3))
        view.write.click()
        yield 160
        assert abs(cmds.getAttr(grab+".strength",time=45)-.125)<1.e-6,view.status.text()
        assert cmds.keyframe(grab+".strength",q=True,keyframeCount=True)==9
        cmds.undo()
        yield 130
        assert abs(cmds.getAttr(grab+".strength", time=44)-.5) < 1.e-6
        view.replace.setChecked(True)
        view.release.setCurrentIndex(view.release.findData(4))
        assert view.release.currentText() == i18n.tr("对称渐退（S 形）")
        assert "15" in view.release.toolTip()
        view.write.click()
        yield 160
        assert cmds.keyframe(grab+".strength",q=True,timeChange=True)==[29,32,42,43,44,45,46,47,48], view.status.text()
        assert abs(cmds.getAttr(grab+".strength",time=43)-25./27) < 1.e-6
        assert abs(cmds.getAttr(grab+".strength",time=47)-2./27) < 1.e-6
        shot(view, code+"-symmetric")
        cmds.undo()
        yield 130
        assert abs(cmds.getAttr(grab+".strength", time=44)-.5) < 1.e-6
        log(code+" symmetric fade and undo checked")
        view.replace.setChecked(True)
        view.release.setCurrentIndex(view.release.findData(0))
        view.write.click()
        yield 200
        assert cmds.getAttr(grab+".strength", time=47.5) == 1, view.status.text()
        cmds.undo()
        yield 190
        assert abs(cmds.getAttr(grab+".strength", time=44)-.5) < 1.e-6
        out = grab+".strength"
        assert not view.stay_zero.isChecked() and view.stay_zero.isEnabled()
        cmds.setKeyframe(out, time=60, value=.35)
        view.steps[-1].setValue(47)
        assert "F60" in view.curve_hint.text(), view.curve_hint.text()
        view.steps[-1].setValue(76)
        assert not view.stay_zero.isEnabled()
        view.steps[-1].setValue(48)
        view.replace.setChecked(True)
        view.stay_zero.click()
        assert view.stay_zero.isChecked() and not view.replace.isChecked()
        assert "F76" in view.curve_hint.text()
        view.write.click()
        assert abs(cmds.getAttr(out, time=60)-.35) < 1.e-6
        view.replace.setChecked(True)
        solver = scene.first("pyrSolver")
        cmds.setAttr(solver+".endFrame", 75)
        view.write.click()
        assert abs(cmds.getAttr(out, time=60)-.35) < 1.e-6
        assert view.status.text() == i18n.tr("解算帧段已改变，请重新打开强度曲线。"), view.status.text()
        cmds.undo()
        assert cmds.getAttr(solver+".endFrame") == 76
        view.replace.setChecked(True)
        view.write.click()
        yield 180
        assert not view.replace.isChecked() and view.stay_zero.isChecked()
        assert cmds.keyframe(out, q=True, timeChange=True) == [29,32,42,48,76], view.status.text()
        assert all(cmds.getAttr(out, time=t)==0 for t in (48, 49.25, 60, 75.75, 76))
        shot(view, code+"-zero")
        cmds.undo()
        assert abs(cmds.getAttr(out, time=60)-.35) < 1.e-6
        cmds.redo()
        assert cmds.getAttr(out, time=60)==0
        cmds.undo()
        cmds.undo()
        assert cmds.keyframe(out, q=True, timeChange=True) == [29,32,42,46]
        log(code+" release range, later keys, stay at zero and undo checked")
        view.close()
        gain = panel.constraints.stiffness
        assert not gain.isHidden() and float(gain.text())==1.
        for value in ("4.1", "2.5"):
            gain.setText(value)
            gain.setModified(True)
            gain.editingFinished.emit()
            yield 130
            assert cmds.getAttr(grab+".grabStiffness") == (2.5 if value=="2.5" else 1.)
        panel.constraints.read_strength()
        shot(panel.constraints,code+"-stiffness")
        cmds.undo()
        yield 200
        panel.constraints.read_strength()
        assert cmds.getAttr(grab+".grabStiffness") == 1. and float(gain.text()) == 1.
        log(code+" grip reach, patch, stiffness, cubic and step release undone")
        yield 180

    # Exercise the real manager and its nested window with an actual Grab
    # in the mounted result. The clearance fixture above predates the Grab.
    from grip_test import solve, mount
    from section_ui import state as scene_state
    from layer_failure_ui import mounted
    panel.constraints.choose(grab)
    panel.constraints.pull.click()
    yield 180
    view = panel.constraints.pull_dialog
    view.radius.setValue(14)
    view.live.click()
    view.apply_patch.click()
    yield 180
    assert len([w for w in cmds.getAttr(grab+".weights") if w]) == 31
    view.close()
    mount(solve(nodes),nodes)
    scene.choose(nodes[0])
    panel.refresh(force=True)
    panel.constraints.choose(grab)
    yield 300
    panel.constraints.pull.click()
    yield 210
    view = panel.constraints.pull_dialog
    view.vertex.setValue(203)
    view.first.setValue(29)
    view.last.setValue(46)
    before = scene_state(), mounted()
    view.diagnostics.click()
    yield 170
    dialog = view.diagnostic_dialog
    assert dialog and dialog.isVisible(), (view.status.text(),view.status.toolTip())
    dialog.collider.setCurrentIndex(dialog.collider.findData(cmds.ls(tip,uuid=True)[0]))
    while dialog.job:
        yield 45
    r = dialog.report
    assert r and r["surfaceSamples"] == 18 and len(r["points"]) == 31, dialog.notice.toolTip()
    assert r["vertex"] == 203 and dialog.sample.value() == 14
    assert before == (scene_state(), mounted())
    shot(dialog, "grip-diagnostics")
    dialog.locate.click()
    yield 130
    assert cmds.ls(sl=True)[0].endswith(".vtx[203]")
    dialog.close()
    yield 220
    assert before == (scene_state(), mounted())
    view.close()
    log("Grab diagnostics checked 31 points and 18 poses without changing the scene")


def obstacle_checks(panel, log, shot):
    from display_test import clearance_scene
    from pyrrha_physics import i18n
    from pyrrha_physics.display_dialog import DisplayDialog
    sheet, probes = clearance_scene()
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        cmds.currentTime(1)
        cmds.select(sheet)
        before = state()
        dialog = DisplayDialog(panel, final=sheet)
        dialog.assign("obstacles", probes)
        assert dialog.names["obstacles"].text() == "1 · Left|ProbeShape, 2 · Right|ProbeShape"
        dialog.first.setValue(0)
        dialog.last.setValue(2)
        dialog.show()
        yield 200
        dialog.run.click()
        yield 160
        report = dialog.report
        assert report and dialog.comparison.isVisible(), dialog.status.text()
        box = dialog.compare_choice
        assert box.currentData() is None and box.currentText() == i18n.tr("全部比较网格")
        assert box.count() == 3 and "Left|" in box.itemText(1) and "Right|" in box.itemText(2)
        assert dialog.scrub.value() == 0 and "0.0000 mm" in dialog.details.toPlainText()
        box.setCurrentIndex(2)
        assert box.toolTip() == probes[1] and "0.8000 mm" in dialog.details.toPlainText()
        assert dialog.scrub.value() == 0
        dialog.extreme.click()
        yield 180
        assert report is dialog.report and before == state()
        assert dialog.scrub.value() == 2 and "0.5000 mm" in dialog.details.toPlainText()
        shot(dialog, code+"-comparison")
        dialog.go.click()
        yield 180
        assert state()[0] == 2 and "Sheet" in state()[1][0] and ".f[1]" in state()[1][0]
        dialog.measure_choice.setCurrentIndex(dialog.measure_choice.findData("obstacle"))
        dialog.scrub.setValue(0)
        dialog.extreme.click()
        dialog.go.click()
        yield 170
        assert state()[0] == 2 and "|Right" in state()[1][0] and ".f[0]" in state()[1][0]
        box.setCurrentIndex(1)
        dialog.extreme.click()
        assert dialog.scrub.value() == 0 and box.currentData() == 0
        dialog.go.click()
        yield 170
        assert state()[0] == 0 and "|Left" in state()[1][0]
        dialog.assign("obstacles", probes[1:])
        assert not dialog.report and not dialog.comparison.isVisible() and not box.count()
        dialog.run.click()
        yield 150
        assert dialog.report and not dialog.comparison.isVisible() and dialog.scrub.value() == 2
        dialog.close()
        log(code+" per-mesh clearance, equal shape names, local lookup and both face selections passed")
        yield 100


def display_checks(panel, log, shot):
    from display_test import wrapped_scene
    from pyrrha_physics import scene, i18n
    cloth, target, wrap, result, floor = wrapped_scene()
    scene.choose(cloth)
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 160
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.WRAP)
        yield 230
        panel.wraps.audit.click()
        yield 180
        check = panel.wraps.audit_dialog
        assert check.windowTitle() == i18n.tr("显示资产核对")
        before = state()
        check.direct.click()
        yield 150
        assert check.baseline and i18n.tr("核对项一致。") in check.result.toPlainText(), check.result.toPlainText()
        assert state() == before
        shot(check, code+"-fidelity")
        check.close()
        yield 150
        panel.wraps.scan.click()
        yield 210
        dialog = panel.wraps.scan_dialog
        assert dialog.windowTitle() == i18n.tr("逐帧检查显示面")
        before = state()
        dialog.self_check.setChecked(True)
        dialog.steps.setValue(6)
        dialog.grid.click()
        assert dialog.steps.value() == 1 and state() == before, dialog.status.text()
        dialog.run.click()
        yield 190
        assert dialog.report and dialog.report["options"]["wrap"] == wrap, dialog.status.text()
        dialog.stage.setCurrentIndex(dialog.stage.findData("raw"))
        dialog.measure_choice.setCurrentIndex(dialog.measure_choice.findData("nearest"))
        dialog.extreme.click()
        yield 150
        assert state() == before and dialog.scrub.value() == 2
        assert "0.400" in dialog.details.toPlainText(), dialog.details.toPlainText()
        assert "×1" in dialog.details.toPlainText() and "F3" in dialog.details.toPlainText()
        shot(dialog, code+"-display")
        dialog.go.click()
        yield 240
        assert cmds.currentTime(q=True) == 3 and ".f[" in cmds.ls(sl=True)[0], dialog.status.text()
        before = state()
        dialog.use_region.click()
        assert dialog.region and dialog.region["kind"]=="faces", dialog.status.text()
        dialog.run.click()
        yield 150
        assert dialog.report and dialog.stage.findData("sim")==-1 and state()==before, dialog.status.text()
        assert dialog.report["rows"][0]["stages"]["final"]["triangles"] == 2
        shot(dialog,code+"-region")
        dialog.percent.setValue(99)
        assert not dialog.report and not dialog.go.isEnabled()
        dialog.run.click()
        yield 140
        assert dialog.report and state() == before, dialog.status.text()
        assert abs(dialog.report["rows"][0]["frame"] - 1.99) < 1.e-8
        assert dialog.report["rows"][0]["playback"][0]["frame"] == 1
        assert "99%" in dialog.status.text()
        shot(dialog,code+"-interval")
        camera_before = [(cam,cmds.getAttr(cam+".nearClipPlane"),cmds.getAttr(cam+".farClipPlane"))
                         for cam in cmds.ls(type="camera")]
        dialog.camera_help.click()
        yield 140
        assert dialog.camera_dialog.isVisible() and "mm" in dialog.camera_values.text(),dialog.camera_values.text()
        assert "\n" in dialog.camera_values.text()
        shot(dialog.camera_dialog,code+"-depth")
        dialog.camera_dialog.close()
        yield 150
        assert camera_before == [(cam,cmds.getAttr(cam+".nearClipPlane"),cmds.getAttr(cam+".farClipPlane"))
                                 for cam in cmds.ls(type="camera")] and state()==before
        cmds.select(clear=True)
        dialog.use_region.click()
        assert not dialog.run.isEnabled() and not dialog.report
        dialog.all_mesh.click()
        assert dialog.run.isEnabled() and dialog.region is None
        dialog.close()
        cmds.currentTime(1)
        yield 200
        log(code+" actual final geometry, raw wrap and verified face location passed")


def hold_checks(panel, log, shot):
    from display_test import wrapped_scene
    from pyrrha_physics import scene, shape_hold, i18n
    cloth, target, wrap, result, floor = wrapped_scene()
    scene.choose(cloth)
    ref = cmds.createNode("transform", name="Frame")
    cmds.currentTime(2)
    for code in ("en", "ja", "zh"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 180
        panel.refresh(force=True)
        panel.tabs.setCurrentIndex(panel.WRAP)
        yield 180
        panel.wraps.hold.click()
        yield 200
        edit = panel.wraps.hold_dialog
        assert edit.windowTitle() == i18n.tr("停姿修型")
        cmds.select(ref)
        edit.pick("ref")
        edit.copy.click()
        yield 200
        guide = cmds.ls(sl=True, long=True)[0]
        assert "PyrrhaSculpt" in guide, edit.notice.text()
        cmds.move(0, .075, 0, guide+".vtx[0]", relative=True)
        cmds.select(guide+".vtx[0]")
        edit.mode.setCurrentIndex(edit.mode.findData("delta"))
        edit.keep.setValue(1)
        edit.full.setValue(3)
        edit.create.click()
        yield 300
        node = edit.active.currentData()
        assert node and shape_hold.info(node)["active"] == 1, edit.notice.text()
        assert shape_hold.info(node)["upstream"]["wrap"] == cmds.ls(wrap,uuid=True)[0]
        assert cmds.getAttr(node+".outMix") == .5
        shot(edit, code+"-shape")
        edit.toggle.click()
        assert not cmds.getAttr(node+".enabled")
        edit.toggle.click()
        assert cmds.getAttr(node+".enabled")
        for switch in (edit.original, edit.guide, edit.preview):
            switch.click()
            yield 145
            assert edit.solo.group and edit.solo.group.isValid(), edit.notice.text()
        edit.all.click()
        assert not edit.solo.panel
        edit.review.click()
        yield 180
        dialog = edit.approval
        dialog.run.click()
        yield 180
        assert dialog.confirm.isEnabled(), dialog.status.text()
        shot(dialog, code+"-approve")
        dialog.confirm.click()
        yield 180
        assert cmds.getAttr(node+".approval"), dialog.status.text()
        dialog.close()
        edit.close()
        yield 270
        panel.tabs.setCurrentIndex(panel.OUTPUT)
        panel.output.refresh()
        panel.output.choose(node)
        assert panel.output.chosen()[0] == node
        panel.output.preview()
        assert panel.output.request and panel.output.request.info["target"]["shapeHold"]["active"] == 1, (
            panel.output.note.text(),panel.output.note.toolTip())
        panel.output.clear()
        log(code+" local sculpt, single vertex, isolation, approval and sequence source passed")
        yield 130
