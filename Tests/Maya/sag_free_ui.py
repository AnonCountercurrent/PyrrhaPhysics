"""Read the published static Meridian take. No changes are saved to the scene."""
from maya import cmds
from maya.api import OpenMaya as om
from pyrrha_physics._qt import QtCore, QtWidgets


def select_cuff(shape):
    path = om.MSelectionList().add(shape).getDagPath(0)
    points = om.MFnMesh(path).getPoints(om.MSpace.kWorld)
    ids = [i for i,p in enumerate(points) if p.x>16.5 and p.y<112.7]
    assert len(ids)>40
    fn = om.MFnSingleIndexedComponent()
    item = fn.create(om.MFn.kMeshVertComponent)
    fn.addElements(ids)
    om.MGlobal.setActiveSelectionList(om.MSelectionList().add((path,item)))
    return ids


def item_for(dialog,component):
    it = QtWidgets.QTreeWidgetItemIterator(dialog.table)
    while it.value():
        item = it.value()
        index = item.data(0,QtCore.Qt.UserRole)
        if index is not None and (dialog.values[index].edge_vertices if component=="edge"
                                  else dialog.values[index].component.startswith(component)):
            dialog.table.setCurrentItem(item)
            dialog.table.scrollToItem(item)
            return dialog.values[index]
        it += 1
    raise AssertionError(component)


def checks(root,log,study=False):
    from pyrrha_physics import manager,scene,motion,i18n
    project = root.parents[1]
    takes = project/"scenes"/"169-SagFree"
    path = takes/("30-Study-B.mb" if study else "26-SagFree.mb")
    if not path.exists():
        path = takes/("13-Study-B.mb" if study else "01-SagFree.mb")
    log("Inspecting " + path.name)
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file(path.as_posix(),open=True,force=True,prompt=False)
    cmds.currentTime(0)
    cmds.select("Jersey")
    yield 400
    ui = manager.show()
    ui.setFixedSize(630,630 if study else 790)
    ui.mode.setCurrentIndex(1)
    ui.tabs.setCurrentIndex(ui.SIMULATION)
    yield 600
    shape = scene.validate()["result"]
    assert ui.forces.startup.currentData()==2
    for code in ("en","ja","zh"):
        ui.language.setCurrentIndex(ui.language.findData(code))
        yield 300
        assert i18n.load_language()==code
        ui.tabs.setCurrentIndex(ui.SIMULATION)
        ui.tabs.currentWidget().ensureWidgetVisible(ui.forces.startup)
        yield 220
        assert ui.grab().save(str(root/(code+"-startup.png")))
        assert ui.validate(),ui.check_label.text()
        assert ui.support_button.isVisible()
        ui.support_button.click()
        yield 240
        initial = ui.support_dialog
        assert initial and initial.isVisible(),ui.check_label.text()
        info = initial.location.info
        assert info["clear"] and info["unsupported"]==0 and info["pins"]==0
        assert abs(sum(b["reactionY"] for b in info["bodies"])+info["gravityForceY"])<1e-6
        assert initial.table.topLevelItemCount()==(1 if study else 2)
        assert initial.band.isEnabled() and initial.closest.isEnabled()
        assert initial.grab().save(str(root/(code+"-support.png")))
        assert info["self"]["conflicts"]==0 and initial.layers.isVisible()
        if study:
            assert info["self"]["pairs"]==0 and not initial.nearest.isVisible()
        else:
            assert info["self"]["pairs"]>0 and initial.nearest.isEnabled()
            initial.nearest.click()
            yield 120
            selected = om.MGlobal.getActiveSelectionList()
            path,token = selected.getComponent(0)
            assert path.fullPathName()==shape and token.apiType()==om.MFn.kMeshPolygonComponent
            assert sorted(om.MFnSingleIndexedComponent(token).getElements())==[
                info["self"]["firstFace"], info["self"]["secondFace"]]
        initial.band.click()
        yield 90
        ids = motion._selected(shape,info["vertices"])
        assert len(ids)==info["bodies"][initial.index()]["candidates"]>0,initial.hint.text()
        initial.closest.click()
        yield 90
        assert om.MGlobal.getActiveSelectionList().length()==2,initial.hint.text()
        initial.close()
        cmds.select("Jersey")
        log("Verified support, candidate vertices and closest faces in "+code)
        ui.tabs.setCurrentIndex(ui.CACHE)
        panel = ui.versions
        panel.reload()
        # The initial list selection is the most recent solve. Metrics use
        # the selected row, while motion uses the mounted version.
        for row in range(panel.items.count()):
            if panel.items.item(row).data(QtCore.Qt.UserRole)==panel.current:
                panel.items.setCurrentRow(row)
                break
        ui.tabs.currentWidget().ensureWidgetVisible(panel.metrics)
        yield 500
        assert panel.current==panel.selected(),(panel.current,panel.selected())
        assert panel.motion.isEnabled() and panel.metrics.isVisible(),panel.info.text()
        assert ui.grab().save(str(root/(code+"-cache.png")))
        panel.metrics.click()
        yield 100
        report = panel.report
        assert report and report.startup,panel.info.text()
        report.resize(720,580 if study else 750)
        while report.timer.isActive():
            yield 50
        assert report.table.topLevelItemCount()>=2,report.note.toolTip()
        method, = [m.value for m in report.values if m.label==i18n.tr("初始膜应力积分")]
        assert method.startswith(("v1 · ", "v2 · ")),method
        log("Integration in " + code + " = " + method)
        for component in ("f[","edge","vtx["):
            measure = item_for(report,component)
            yield 120
            assert report.pick.isEnabled(),report.hint.text()
            if component=="vtx[":
                assert report.grab().save(str(root/(code+"-metrics.png")))
            report.pick.click()
            yield 150
            if component=="edge":
                chosen = om.MGlobal.getActiveSelectionList()
                assert chosen.length()==1,report.hint.text()
                path,item = chosen.getComponent(0)
                assert item.apiType()==om.MFn.kMeshEdgeComponent
                ids = om.MFnSingleIndexedComponent(item).getElements()
                assert len(ids)==1
                ends = om.MFnMesh(path).getEdgeVertices(ids[0])
                assert tuple(sorted(ends))==measure.edge_vertices
            else:
                assert cmds.ls(sl=True,long=True)==cmds.ls(shape+"."+measure.component,long=True),report.hint.text()
            assert cmds.currentTime(q=True)==0
        report.close()
        selection = select_cuff(shape)
        panel.motion.click()
        yield 300
        dialog = panel.motion_dialog
        assert dialog and dialog.run.isEnabled(),panel.info.text()
        dialog.resize(760,886)
        dialog.selection.setChecked(True)
        if code!="zh":
            dialog.first.setValue(max(dialog.source.start,dialog.source.end-48))
        dialog.run.click()
        while dialog.job:
            yield 60
        yield 300
        assert dialog.report,dialog.note.text()
        assert cmds.currentTime(q=True)==0 and motion._selected(shape,dialog.source.count)==selection
        scope = dialog.report["selection"]
        assert scope["vertices"]==len(selection) and scope["twoWindows"]
        assert scope["fromFirst"]["reference"]==0
        assert dialog.report["whole"]["fromFirst"]["maxP95Mm"]<=1.
        row_ids = {dialog.table.topLevelItem(i).text(0):i for i in range(dialog.table.topLevelItemCount())}
        for label,key in (("相对首帧 · 最大 P95","p95Frame"),("相对首帧 · 峰值","peak")):
            row = dialog.table.topLevelItem(row_ids[i18n.tr(label)])
            dialog.table.setCurrentItem(row,2)
            yield 150
            target = scope["fromFirst"][key]
            assert dialog.jump.isEnabled(),dialog.detail.text()
            if key=="peak":
                assert dialog.grab().save(str(root/(code+"-motion.png")))
            dialog.jump.click()
            yield 160
            if key=="p95Frame":
                assert cmds.currentTime(q=True)==target
            else:
                assert cmds.currentTime(q=True)==target["frame"]
                assert motion._selected(shape,dialog.source.count)==[target["vertex"]]
        dialog.close()
        cmds.currentTime(0)
        cmds.select("Jersey")
        log("Verified startup, stress, hinge, vertex, full cache and cuff in "+code)
        yield 250
    if study:
        yield from unsupported(ui,root,log,shape)
    manager.close()
    yield 120
    if not study:
        yield from dressed_views(root,log)


def unsupported(ui,root,log,shape):
    from pyrrha_physics import motion
    ui.tabs.setCurrentIndex(ui.SIMULATION)
    cmds.currentTime(13)
    original = cmds.getAttr("UpperBody.translateX")
    try:
        cmds.setAttr("UpperBody.translateX",original+160.)
        yield 450
        assert not ui.validate()
        assert cmds.currentTime(q=True)==13
        ui.support_button.click()
        yield 250
        window = ui.support_dialog
        data = window.location.info
        assert data["clear"] and data["unsupported"]==1
        assert window.bad.isEnabled() and not window.band.isEnabled()
        assert window.grab().save(str(root/"zh-unsupported.png"))
        window.bad.click()
        yield 250
        assert cmds.currentTime(q=True)==0 and len(motion._selected(shape,data["vertices"]))==data["vertices"]
        cmds.select("Jersey")
        cmds.setAttr("UpperBody.translateX",original+.22)
        window.reload.click()
        yield 250
        assert not window.location.info["clear"]
        assert not window.band.isEnabled() and window.closest.isEnabled()
        assert not ui.validate()
        assert window.grab().save(str(root/"zh-small-gap.png"))
        window.closest.click()
        assert om.MGlobal.getActiveSelectionList().length()==2
        cmds.setAttr("UpperBody.translateX",original)
        window.reload.click()
        yield 250
        assert ui.validate() and window.band.isEnabled() and not window.bad.isVisible()
        window.close()
        log("Unsupported, overlapping and restored starts verified before capture")
    finally:
        cmds.setAttr("UpperBody.translateX",original)
        cmds.select("Jersey")


def dressed_views(root,log):
    """Sample the real textured playback in Viewport 2.0 without saving edits."""
    from maya import OpenMayaUI
    from lighting import capture
    from fixture import only
    panel = "modelPanel4"
    cmds.modelEditor(panel,edit=True,grid=False,headsUpDisplay=False,locators=False,
                     displayAppearance="smoothShaded",displayTextures=True,
                     displayLights="default",cameras=False,joints=False,
                     cmEnabled=True,viewTransformName="Un-tone-mapped (sRGB)",exposure=1.35,
                     selectionHiliteDisplay=False,wireframeOnShaded=False)
    cmds.select(clear=True)
    cmds.setFocus(panel)
    view = OpenMayaUI.M3dView()
    OpenMayaUI.M3dView.getM3dViewFromModelPanel(panel,view)
    cache = only("pyrCache")
    assert len(cmds.ls(type="file"))==7
    for node in cmds.ls(type="file"):
        assert cmds.getAttr(node+".colorSpace")=="Raw"
    for _ in range(14):
        cmds.refresh(force=True)
        yield 720
    for cam in ("PortraitCam","KnitCam","ElbowCam"):
        cmds.modelPanel(panel,edit=True,camera=cam)
        yield 600
        pictures = []
        for frame in (0,1,150,300):
            cmds.currentTime(frame)
            yield 220
            assert cmds.getAttr(cache+".outStatus")=="cache"
            path = root/("{}-{:03d}.png".format(cam,frame))
            pictures.append(capture(view,path))
            assert path.stat().st_size>5000
        assert len(set(pictures))>1,cam
        log("Textured playback "+cam)
    cmds.currentTime(0)
