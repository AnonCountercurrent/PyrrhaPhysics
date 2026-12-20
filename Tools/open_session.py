"""One-shot startup for the development launcher. Only check mode exits Maya."""
import json
import os
from pathlib import Path
import traceback

from maya import cmds, utils
from PySide2 import QtCore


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
    import shiboken2
    panel.tabs.setCurrentIndex(panel.CACHE)
    versions = panel.versions
    versions.inspect_failures(job_id)
    owner = versions.failure_dialog
    if owner is None:
        raise RuntimeError("This garment has no matching failed job.")
    wait_review(owner)
    if (not shiboken2.isValid(owner) or not owner.report or owner.entry().job!=job_id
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
    if (not shiboken2.isValid(window) or not window.data or not window.isVisible() or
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
    import shiboken2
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
    if not shiboken2.isValid(window) or not window.isVisible():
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


def open_session():
    test = os.environ.get("PYRRHA_LAUNCH_CHECK") == "1"
    report = {"ok": False}
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        from pyrrha_physics import manager, scene
        project = Path(os.environ["PYRRHA_LAUNCH_PROJECT"])
        cmds.workspace(project.as_posix(), openWorkspace=True)
        requested = os.environ.get("PYRRHA_LAUNCH_SCENE")
        if requested:
            if cmds.file(query=True,sceneName=True):
                raise RuntimeError("A different scene was opened during startup.")
            cmds.file(Path(requested).as_posix(),open=True,force=True)
        panel = manager.show()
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
        if requested and (textured or visible_preview):
            target = "modelPanel4"
            cmds.modelPanel(target, edit=True, camera="persp")
            cmds.modelEditor(target, edit=True, rendererName="vp2Renderer", displayTextures=textured,
                             displayAppearance="smoothShaded", displayLights="default", grid=False,
                             selectionHiliteDisplay=False, joints=False, twoSidedLighting=True)
            from pyrrha_physics import map_material
            mapped = textured and any(item["visible"] and map_material.attached(name)
                                      for name, item in report.get("previews", {}).items())
            if mapped:
                cmds.setAttr("persp.rotate", -9, 19, 0)
                # Allow room for the arm when it unfolds after the saved pose.
                cmds.refresh(force=True)
                factor = .94
            else:
                cmds.setAttr("persp.rotate", -6, 14, 0)
                factor = .86
            cmds.viewFit("persp", all=True, animate=False, fitFactor=factor)
            cmds.refresh(force=True)
            report["fitFactor"] = factor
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
        if test and requested and (visible_preview or report.get("layerGroup") or report.get("preflight")):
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
        folder = Path(os.environ["MAYA_APP_DIR"]).parent
        (folder/"launch.json").write_text(json.dumps(report),encoding="utf-8")
        if test:
            QtCore.QTimer.singleShot(650,lambda:cmds.quit(force=True))


utils.executeDeferred(open_session)
