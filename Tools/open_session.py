"""One-shot startup for the development launcher. Only check mode exits Maya."""
import json
import os
from pathlib import Path
import traceback

from maya import cmds, utils
from pyrrha_physics._qt import QtCore, shiboken


def check_view(target, folder, report):
    from maya import OpenMaya as om, OpenMayaUI as ui
    from pyrrha_physics import map_material
    view = ui.M3dView()
    ui.M3dView.getM3dViewFromModelPanel(target, view)
    cmds.refresh(force=True)
    image = om.MImage()
    view.readColorBuffer(image, True)
    image.writeToFile((folder/"startup.png").as_posix(), "png")
    report["viewport"] = [view.portWidth(), view.portHeight()]
    if report.get("sceneLights") and cmds.modelEditor(target, query=True, displayLights=True) != "all":
        raise RuntimeError("The viewport did not retain scene lighting.")
    for reader, data in report.get("previews", {}).items():
        group = map_material.attached(reader)
        if group and data["visible"]:
            files = cmds.ls(cmds.listHistory(group) or [], type="file") or []
            if len(files) != 1:
                raise RuntimeError("Missing motion material texture")
            node = files[0]
            name = Path(cmds.getAttr(node+".fileTextureName"))
            expected = Path(cmds.workspace(q=True, rootDirectory=True))/name
            index = cmds.getAttr(node+".frameExtension")
            path = expected.with_name("normal.%04d.png" % index)
            actual = map_material.resolved(node)
            if (name.is_absolute() or not actual or not path.samefile(Path(actual))
                    or cmds.getAttr(node+".colorSpace") != "Raw"):
                raise RuntimeError("Unexpected motion texture")
            data.update(group=group, fileFrame=index, texture=name.with_name(path.name).as_posix())


def wait_review(window):
    # The manager stays asynchronous. Only this optional development shortcut
    # waits for its result, keeping the application event queue active.
    job = window.job
    if job and job.active:
        loop = QtCore.QEventLoop()
        timeout = QtCore.QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        job.finished.connect(loop.quit)
        timeout.start(45000)
        if job.active:
            loop.exec_()
        timeout.stop()
        if job.active:
            job.cancel()
            raise RuntimeError("Cache review did not finish in time.")


def inspect_gap(panel, job_id, other, test):
    panel.tabs.setCurrentIndex(panel.CACHE)
    versions = panel.versions
    versions.inspect_failures(job_id)
    owner = versions.failure_dialog
    if owner is None:
        raise RuntimeError("This garment has no matching failed job.")
    wait_review(owner)
    if (not shiboken.isValid(owner) or not owner.report or owner.entry().job!=job_id
            or not owner.check_gap.isEnabled()):
        raise RuntimeError("The recorded job has no verified pair of colliders.")
    if owner.evidence.get("layers", owner.report).get("groupId", owner.report["jobId"]) != job_id:
        raise RuntimeError("The verified identity differs from the requested contact job.")
    first = owner.report["colliders"][owner.report["failedIndex"]]["id"]
    if first!=owner.selected()["id"]:
        raise RuntimeError("The selection changed during startup.")
    owner.open_gap()
    window = owner.gap_window
    if other:
        i, = (i for i,b in enumerate(owner.report["colliders"]) if b["id"]==other)
        second = window.second.findData(i)
        if second<0:
            raise RuntimeError("Choose a second collider distinct from the failed body.")
        window.second.setCurrentIndex(second)
    wait_review(window)
    if (not shiboken.isValid(window) or not window.data or not window.isVisible() or
            not window.current() or window.data["options"]["colliderId"]!=first or
            (other and window.data["options"]["otherColliderId"]!=other)):
        raise RuntimeError("Could not inspect the requested contact sample.")
    if test:
        file = Path(os.environ["MAYA_APP_DIR"]).parent/"gap.png"
        if not window.grab().save(str(file)):
            raise RuntimeError("Cannot save the launch check.")
    return window.data


def inspect_comparison(panel, scene, job_id, test):
    import re
    if not re.fullmatch("[0-9a-f]{32}", job_id):
        raise ValueError("Invalid comparison job.")
    target = scene.project()/"cache"/"pyrrha"/job_id/"result.json"
    doc = scene.read_json(target)
    names = [n for n in scene.garments() if cmds.ls(n, uuid=True) == [doc["clothId"]]]
    if len(names) != 1:
        raise RuntimeError("The comparison garment is missing from this scene.")
    scene.choose(names[0])
    panel.tabs.setCurrentIndex(panel.CACHE)
    panel.refresh(force=True)
    versions = panel.versions
    window = versions.inspect_differences(job_id)
    if window is None:
        raise RuntimeError(versions.info.text())
    window.run.click()
    wait_review(window)
    if not shiboken.isValid(window) or not window.isVisible():
        raise RuntimeError("Comparison closed during startup.")
    if not window.report:
        raise RuntimeError(window.note.text())
    result = window.report.final
    if (result["b"]["jobId"] != job_id or result["a"]["jobId"] != window.source.job
            or result["clothId"] != doc["clothId"] or not window.report.source.current()):
        raise RuntimeError("Comparison changed during startup.")
    if test:
        file = Path(os.environ["MAYA_APP_DIR"]).parent/"comparison.png"
        if not window.grab().save(str(file)):
            raise RuntimeError("Cannot save the comparison check.")
    return result


def inspect_start(panel, scene, test):
    names = scene.garments()
    if len(names) != 2:
        raise RuntimeError("The start check shortcut needs a scene with exactly two cloth nodes.")
    if not scene.current():
        scene.choose(names[0])
    panel.tabs.setCurrentIndex(panel.SIMULATION)
    panel.mode.setCurrentIndex(1)
    panel.refresh(force=True)
    panel.open_layers()
    window = panel.layer_dialog
    if window is None:
        raise RuntimeError("Could not open the joint simulation dialog.")
    window.check.click()
    if not window.report:
        raise RuntimeError(window.status.text())
    if test:
        file = Path(os.environ["MAYA_APP_DIR"]).parent/"preflight.png"
        if not window.grab().save(str(file)):
            raise RuntimeError("Cannot save the start check.")
    return window.report


def show_pair(panel, scene, report, test):
    names = scene.garments()
    if len(names) != 2:
        return
    caches = [scene.cache_for(n) for n in names]
    if not all(caches):
        return
    groups = [cmds.getAttr(cache + ".layerGroup") for cache in caches]
    if not any(groups):
        return
    if not groups[0] or groups[0] != groups[1]:
        if test:
            raise RuntimeError("The two cache nodes do not share a joint group.")
        return
    active = [n for n,c in zip(names,caches) if cmds.getAttr(c + ".enabled")]
    if not scene.current() and active:
        scene.choose(active[0])
        panel.refresh(force=True)
    report["layerGroup"] = groups[0]
    report["members"] = {}
    for name, cache in zip(names, caches):
        status = cmds.getAttr(cache + ".outStatus")
        report["members"][name] = status
        if test and name in active and status != "cache":
            raise RuntimeError("Could not display joint cache for " + name)
    if active:
        panel.tabs.setCurrentIndex(panel.CACHE)
        panel.versions.reload()
        if test and panel.versions.current not in panel.versions.joints:
            raise RuntimeError("Cannot find the mounted pair in the version list.")


def finish(report, test, refreshes=0):
    folder = Path(os.environ["MAYA_APP_DIR"]).parent
    if refreshes:
        # VP2 loads some textures and shader fragments between idle callbacks.
        # Let Maya return to its event loop before checking the saved camera.
        try:
            if refreshes>1:
                cmds.refresh(force=True)
                QtCore.QTimer.singleShot(900,lambda:finish(report,test,refreshes-1))
                return
            check_view("modelPanel4",folder,report)
        except Exception:
            report.update(ok=False, detail=traceback.format_exc())
    (folder/"launch.json").write_text(json.dumps(report),encoding="utf-8")
    if test:
        QtCore.QTimer.singleShot(250, lambda: cmds.quit(force=True))


def open_session():
    test = os.environ.get("PYRRHA_LAUNCH_CHECK") == "1"
    report = {"ok": False, "pid": os.getpid()}
    try:
        import pyrrha_physics
        year = os.environ["PYRRHA_LAUNCH_VERSION"]
        if not cmds.about(version=True).startswith(year):
            raise RuntimeError("Expected Maya " + year)
        expected = Path(os.environ["PYRRHA_LAUNCH_STAGE"]) / "PyrrhaPhysics"
        if Path(pyrrha_physics.__file__).resolve().parents[2] != expected.resolve():
            raise RuntimeError("Unexpected PyrrhaPhysics module: " + pyrrha_physics.__file__)
        language = os.environ.get("PYRRHA_LAUNCH_LANGUAGE")
        if language:
            from pyrrha_physics import i18n
            language = i18n.language_for_locale(language)
            i18n.set_language(language)
        pyrrha_physics.load_plugin()
        from pyrrha_physics import manager, scene
        project = Path(os.environ["PYRRHA_LAUNCH_PROJECT"])
        cmds.workspace(project.as_posix(), openWorkspace=True)
        requested = os.environ.get("PYRRHA_LAUNCH_SCENE")
        if requested:
            if cmds.file(query=True,sceneName=True):
                raise RuntimeError("A different scene was opened during startup.")
            cmds.file(Path(requested).as_posix(),open=True,force=True)
            frame = os.environ.get("PYRRHA_LAUNCH_FRAME")
            if frame:
                first = cmds.playbackOptions(query=True, minTime=True)
                last = cmds.playbackOptions(query=True, maxTime=True)
                if not first <= int(frame) <= last:
                    raise ValueError("Choose a frame within the scene playback range (%g to %g)." % (first, last))
                cmds.currentTime(int(frame), edit=True)
        panel = manager.show()
        if language:
            report["language"] = panel.language.currentData()
            if report["language"] != language:
                raise RuntimeError("The Physics Manager language did not change.")
        previews = cmds.ls(type="pyrFitClip") or []
        visible_preview = False
        for reader in previews:
            status = cmds.getAttr(reader+".outStatus")
            visible_preview |= status == "clip"
            report.setdefault("previews", {})[reader] = dict(
                status=status, errorMm=cmds.getAttr(reader+".outErrorMm"),
                visible=cmds.getAttr(reader+".outValid"))
            if test and (status not in ("clip", "outside", "disabled") or
                         (status == "clip") != cmds.getAttr(reader+".outValid")):
                raise RuntimeError("Cannot display motion preview "+reader+" ("+status+")")
        textured = os.environ.get("PYRRHA_LAUNCH_TEXTURED") == "1"
        camera = os.environ.get("PYRRHA_LAUNCH_CAMERA")
        transform = os.environ.get("PYRRHA_LAUNCH_TRANSFORM")
        exposure = float(os.environ.get("PYRRHA_LAUNCH_EXPOSURE") or 0.)
        scene_lights = os.environ.get("PYRRHA_LAUNCH_SCENE_LIGHTS") == "1"
        if requested and (textured or visible_preview or camera or transform or exposure or scene_lights):
            target = "modelPanel4"
            if camera:
                transforms = cmds.ls(camera, type="transform", long=True) or []
                if (len(transforms) != 1 or not cmds.listRelatives(
                        transforms[0], shapes=True, type="camera", noIntermediate=True)):
                    raise RuntimeError("Expected a unique camera transform in the scene.")
            if scene_lights:
                report["sceneLights"] = cmds.ls(lights=True, long=True) or []
                if not report["sceneLights"]:
                    raise RuntimeError("Scene lighting requires a light in the opened scene.")
            cmds.modelPanel(target, edit=True, camera=camera or "persp")
            cmds.modelEditor(target, edit=True, rendererName="vp2Renderer", displayTextures=textured,
                             displayAppearance="smoothShaded", grid=False,
                             displayLights="all" if scene_lights else "default",
                             selectionHiliteDisplay=False, joints=False, twoSidedLighting=True)
            if scene_lights:
                cmds.modelEditor(target, edit=True, lights=False, cameras=False, locators=False)
            if transform:
                if transform not in cmds.colorManagementPrefs(query=True, viewTransformNames=True):
                    raise RuntimeError("Unknown viewport view transform: "+transform)
                cmds.modelEditor(target, edit=True, cmEnabled=True, viewTransformName=transform)
                report["viewTransform"] = cmds.modelEditor(target, query=True, viewTransformName=True)
            if exposure:
                cmds.modelEditor(target, edit=True, exposure=exposure)
                report["exposure"] = cmds.modelEditor(target, query=True, exposure=True)
            from pyrrha_physics import map_material
            mapped = textured and any(item["visible"] and map_material.attached(name)
                                      for name, item in report.get("previews", {}).items())
            if camera:
                report["camera"] = cmds.modelPanel(target, query=True, camera=True)
                selected = cmds.ls(report["camera"],long=True) or []
                if not any(x == transforms[0] or x.startswith(transforms[0]+"|") for x in selected):
                    raise RuntimeError("Could not activate the requested camera.")
            elif mapped:
                cmds.setAttr("persp.rotate", -9, 19, 0)
                # Allow room for the arm when it unfolds after the saved pose.
                cmds.refresh(force=True)
                factor = .94
            else:
                cmds.setAttr("persp.rotate", -6, 14, 0)
                factor = .86
            if not camera:
                cmds.viewFit("persp", all=True, animate=False, fitFactor=factor)
                report["fitFactor"] = factor
            cmds.refresh(force=True)
            report["textured"] = cmds.modelEditor(target, query=True, displayTextures=True)
            if test and textured and not report["textured"]:
                raise RuntimeError("Viewport textures are disabled.")
        if requested:
            show_pair(panel, scene, report, test)
        cloth = scene.current()
        if cloth:
            cache = scene.cache_for(cloth)
            if cache and cmds.getAttr(cache+".enabled"):
                panel.tabs.setCurrentIndex(panel.CACHE)
                report["status"] = cmds.getAttr(cache+".outStatus")
                if test and report["status"] != "cache":
                    raise RuntimeError("Expected the attached result to be visible.")
        wraps = cmds.ls(type="pyrWrap") or []
        if wraps:
            panel.tabs.setCurrentIndex(panel.WRAP)
        for wrap in wraps:
            transport = cmds.getAttr(wrap+".outStatus")
            contact = cmds.getAttr(wrap+".outContact")
            report.setdefault("wraps",{})[wrap] = dict(transport=transport,contact=contact)
            if test and cmds.getAttr(wrap+".enabled") and cmds.getAttr(wrap+".contactMode"):
                if contact not in ("clear","adjusted"):
                    raise RuntimeError("Expected the displayed mesh to pass its contact checks.")
        if os.environ.get("PYRRHA_LAUNCH_START") == "1":
            report["preflight"] = inspect_start(panel, scene, test)
            cloth = scene.current()
        if (test and requested and not (camera and textured)
                and (camera or visible_preview or report.get("layerGroup") or report.get("preflight"))):
            check_view("modelPanel4", Path(os.environ["MAYA_APP_DIR"]).parent, report)
        comparison = os.environ.get("PYRRHA_LAUNCH_COMPARE")
        if comparison:
            report["comparison"] = inspect_comparison(panel, scene, comparison, test)
            cloth = scene.current()
        job = os.environ.get("PYRRHA_LAUNCH_GAP")
        if job:
            report["gap"] = inspect_gap(panel, job, os.environ.get("PYRRHA_LAUNCH_OTHER"), test)
        report.update(ok=True, cloth=cloth, frame=cmds.currentTime(query=True), version=cmds.about(version=True))
    except Exception:
        report["detail"] = traceback.format_exc()
        cmds.warning(report["detail"])
    finally:
        deferred = test and report["ok"] and report.get("camera") and report.get("textured")
        finish(report, test, 14 if deferred else 0)


utils.executeDeferred(open_session)
