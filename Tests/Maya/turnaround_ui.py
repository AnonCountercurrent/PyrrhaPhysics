"""Interactive capture, process and forced viewport timings on generated scenes."""
import json
from statistics import median
from time import perf_counter

from maya import cmds

import layer_cache
import slot_rig


def run_once(task, nodes, probe, log):
    from pyrrha_physics import timing
    signals = []
    ticks = []

    def progress():
        if task.phase == "capture":
            signals.append((task.layers.reading, task.completed))

    def tick():
        if task.phase == "capture":
            ticks.append(perf_counter())

    task.changed.connect(progress)
    task.timer.timeout.connect(tick)
    original = cmds.currentTime(q=True), cmds.ls(sl=True, long=True)
    start = perf_counter()
    try:
        task.start_layers(*nodes, probe=probe)
        limit = start + 100
        while task.active:
            assert perf_counter() < limit, task.phase
            yield 30
        assert task.phase == "complete", task.message
        assert original == (cmds.currentTime(q=True), cmds.ls(sl=True, long=True))
    finally:
        task.changed.disconnect(progress)
        task.timer.timeout.disconnect(tick)
    record = task.layers.result
    profile, host = timing.read(record.path, record.doc, record)
    n = profile["frames"]
    assert host and len(ticks)>1 and signals[0] == (False, 0)
    assert (False, n) in signals and (True, n) in signals and (True, 2*n) in signals
    assert all(a[1] <= b[1] for a, b in zip(signals, signals[1:]))
    # Every substep is written, read again and measured even when a refresh
    # doesn't paint a new integer frame number.
    assert profile["layerSamples"] == (n-1)*profile["substeps"]+1
    return dict(group=record.group.name, fingerprint=profile["inputHash"], host=host,
                worker=profile["seconds"]["worker"], signals=len(signals), ticks=len(ticks),
                tickPeak=max(b-a for a,b in zip(ticks,ticks[1:])), samples=profile["layerSamples"])


def playback(record):
    from pyrrha_physics import scene
    first, last = record.doc["startFrame"], record.doc["endFrame"]
    start = perf_counter()
    cmds.pyrAttachLayers(record.path.relative_to(scene.project()).as_posix(), cloth=record.garments()[0])
    attach = perf_counter()-start
    cmds.currentTime(first)
    cmds.refresh(currentView=True, force=True)
    elapsed = []
    for frame in range(first+1, last+1):
        start = perf_counter()
        cmds.currentTime(frame)
        cmds.refresh(currentView=True, force=True)
        elapsed.append(perf_counter()-start)
    return dict(attach=attach, playback=sum(elapsed), frames=len(elapsed),
                median=median(elapsed), slowest=elapsed.index(max(elapsed))+first+1, peak=max(elapsed))


def checks(root, log, shot):
    from pyrrha_physics import manager, scene, tasks
    from maya.api import OpenMayaUI as omui
    panel = manager.show()
    task = tasks.instance()
    yield 500
    for name, sub in (("pair", 6), ("slot", 4), ("slot", 8)):
        if name == "pair":
            nodes = [item["cloth"] for item in layer_cache.setup()]
            probe = None
        else:
            nodes, solver, tip, goal, blend = slot_rig.build()
            cmds.setAttr(solver+".substeps", sub)
            slot_rig.opening(blend)
            probe = slot_rig.settings(nodes, tip, 9, 43)
        assert sum(cmds.polyEvaluate(s, triangle=True) for s in
                   cmds.ls(type="mesh", long=True, allPaths=True)) < 100000
        scene.choose(nodes[0])
        panel.refresh(force=True)
        panel.mode.setCurrentIndex(1)
        panel.tabs.setCurrentIndex(panel.SIMULATION)
        cmds.select(clear=True)
        cmds.viewFit(animate=False)
        cmds.currentTime(18)
        yield 400
        view = omui.M3dView.active3dView()
        log("{} {} viewport {}x{}".format(name, sub, view.portWidth(), view.portHeight()))
        fingerprint = None
        for run in range(4):
            row = yield from run_once(task, nodes, probe, log)
            if fingerprint is None:
                fingerprint = row["fingerprint"]
            assert fingerprint == row["fingerprint"]
            row.update(case=name, substeps=sub, run=run)
            with (root/"turnaround.jsonl").open("a") as stream:
                stream.write(json.dumps(row, allow_nan=False)+"\n")
            log("{}{} {} signals {} capture {:.3f} + {:.3f}, total {:.3f}".format(
                name, sub, run, row["signals"], row["host"]["capture"], row["host"]["verify"],
                row["host"]["total"]))
            yield 125
        play = playback(task.layers.result)
        log("{}{} viewport {}".format(name, sub, play))
        cmds.currentTime(18)
        yield 200
    manager.close()
