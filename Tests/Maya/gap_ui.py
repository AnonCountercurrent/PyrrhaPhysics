"""Read-only pair inspection on a solved scene with an earlier failed job for the same cloth."""
import json
import os
import re
import subprocess

from maya import cmds
from pyrrha_physics._qt import QtCore

from failure_ui import scene_state, wait as wait_failure
from pressure_solve import stamp
from section_ui import check_color, state, stroke

Qt = QtCore.Qt


def wait(window):
    from pyrrha_physics import gap
    while window.job or gap.Review.live:
        yield 40
    yield 190


def compare(window):
    from pyrrha_physics import gap, worker_path
    assert window.data, (window.status.text(),window.status.toolTip())
    bodies = window.report["colliders"]
    a,b = window.active_pair
    assert (a,b)==(window.first.currentData(),window.second.currentData()) and a!=b
    assert window.owner.selected()["id"]==bodies[a]["id"]
    task = gap.options(window.evidence,a,b)
    cli = worker_path().with_name("PyrrhaReviewWorker.exe")
    p = subprocess.run([str(cli),"contact-gap","--input",str(window.source.path)],
                       input=json.dumps(task).encode(),capture_output=True,timeout=20)
    assert p.returncode==0
    data = json.loads(p.stdout.splitlines()[-1])
    assert data["gap"]==window.data==json.loads(window.raw.toPlainText())
    assert window.table.rowCount()==sum(len(window.data[k]["hits"]) for k in gap.MODES)
    assert window.second.count()==len(bodies)-1 and window.second.findData(a)==-1
    assert window.plot.data and window.plot.isVisible() and window.isVisible()
    for mode in gap.MODES:
        line = window.data[mode]
        first = window.plot.at(mode,0.)
        last = window.plot.at(mode,line["spanMm"])
        assert abs(last.x()-first.x()-line["spanMm"]*window.plot.scale())<1.e-6


def capture(root, label, window, log):
    plot = window.plot
    log("{} size {}x{}, plot {}x{}, table scroll {}, summary {}".format(
        label,window.width(),window.height(),plot.width(),plot.height(),
        window.table.horizontalScrollBar().maximum(),window.status.text()))
    assert window.grab().save(str(root/("gap-"+label+".png")))


def checks(root, log):
    from pyrrha_physics import failure, gap, manager
    from pyrrha_physics.gap_plot import CLOTH, TARGET
    project = root.parents[1]
    demo = os.environ["PYRRHA_GUI_DEMO"]
    assert re.fullmatch("Pressure(Lift)?_[a-f0-9]{12}",demo)
    path = project/"data"/demo/("pressure.json" if demo.startswith("Pressure_") else "lift.json")
    assert stamp(path)==os.environ["PYRRHA_GUI_RECEIPT"]
    meta = json.loads(path.read_bytes())
    sample = os.environ["PYRRHA_GUI_SNAPSHOT"]
    item, = [r for r in meta["versions"] if r["phase"]=="failed" and r["job"]==sample]
    good = next(r for r in meta["versions"] if r["phase"]=="complete")
    scene = project/"scenes"/demo/good["scene"]
    binary = project/"cache"/"pyrrha"/sample/failure.RECORD
    assert stamp(binary)==item["evidence"][failure.RECORD] and stamp(scene)==good["sceneSha256"]
    cmds.workspace(project.as_posix(),openWorkspace=True)
    cmds.file(scene.as_posix(),open=True,force=True)
    yield 340
    view = manager.show()
    view.tabs.setCurrentIndex(view.CACHE)
    yield 440
    panel = view.versions
    before = scene_state(), state()
    panel.inspect_failures(sample)
    dialog = panel.failure_dialog
    yield from wait_failure(dialog)
    assert dialog.check_gap.isEnabled() and dialog.report["jobId"]==sample
    assert dialog.grab().save(str(root/"gap-parent.png"))
    dialog.check_gap.click()
    window = dialog.gap_window
    assert window.isVisible() and window.job
    window.stop.click()
    yield from wait(window)
    assert not window.plot.data and not window.data and "取消" in window.status.text()
    window.retry.click()
    yield from wait(window)
    compare(window)
    assert meta["colliders"][window.owner.selected()["id"]]=="Forearm"
    body = next(i for i,b in enumerate(window.report["colliders"]) if meta["colliders"][b["id"]]=="Body")
    if window.active_pair[1]!=body:
        window.second.setCurrentIndex(window.second.findData(body))
        yield from wait(window)
    compare(window)
    capture(root,"pair",window,log)
    assert window.table.horizontalScrollBar().maximum()==0
    if window.table.rowCount()<=6:
        assert window.table.verticalScrollBar().maximum()==0
    initial = window.data
    assert initial["target"]["state"]=="measured"
    plot = window.plot
    check_color(plot,plot.at("target",0),TARGET)
    check_color(plot,plot.at("target",initial["target"]["hits"][0]["distanceMm"]),CLOTH)
    h = initial["proxy"]["hits"][-1]
    point = plot.at("proxy",h["distanceMm"]).toPoint()
    stroke(plot,QtCore.QEvent.MouseButtonPress,point,Qt.LeftButton,Qt.LeftButton)
    assert plot.highlight[0]=="proxy" and "求解代理" in window.note.text()
    window.table.setCurrentCell(0,2)
    assert plot.highlight==("target",0)
    window.info.click()
    assert window.raw.isVisible()
    yield 100
    capture(root,"details",window,log)
    window.info.click()
    window.swap.click()
    yield from wait(window)
    compare(window)
    assert window.data["target"]["firstM"]==initial["target"]["secondM"]
    capture(root,"reversed",window,log)
    window.swap.click()
    window.retry.click()
    if window.second.count()>1:
        window.second.setCurrentIndex(window.second.findData(next(
            i for i,b in enumerate(window.report["colliders"]) if meta["colliders"][b["id"]]=="Palm")))
        yield from wait(window)
        compare(window)
        capture(root,"palm",window,log)
        window.first.setCurrentIndex(body)
        window.first.activated[int].emit(body)
        yield from wait(window)
        compare(window)
        capture(root,"third",window,log)
    else:
        yield from wait(window)
        compare(window)
    assert (scene_state(),state())==before
    window.retry.click()
    window.close()
    yield from wait(window)
    dialog.check_gap.click()
    window = dialog.gap_window
    yield from wait(window)
    compare(window)
    assert (scene_state(),state())==before
    window.retry.click()
    cmds.file(scene.as_posix(),open=True,force=True)
    yield 820
    assert dialog.stale and not dialog.evidence and not dialog.gap_window and not gap.Review.live
    assert stamp(binary)==item["evidence"][failure.RECORD] and stamp(scene)==good["sceneSha256"]
    assert not (binary.parent/"result.json").exists() and not (binary.parent/"cancel.request").exists()
    assert stamp(path)==os.environ["PYRRHA_GUI_RECEIPT"]
    dialog.close()
    manager.close()
    yield 160
    log("Reversed and switched pairs, cancelled requests and invalidated scene without changing the cache")
