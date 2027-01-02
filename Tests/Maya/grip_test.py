"""Material reach, target timing, patch integrity, mounted readback and exact undo."""
import json
import math

from maya import cmds

from fixture import run
from layer_task import rejected, state
from slot_rig import build, opening, solve


def prepare(slack=False, before_bind=None):
    from pyrrha_physics import grip, scene
    nodes, solver, tip, goal, blend = build(slack=slack)
    scene.choose(nodes[0])
    cmds.setAttr(solver+".endFrame", 76)
    opening(blend)
    if before_bind:
        before_bind(nodes, solver, tip, goal)
    grip.change_curve(goal, [0, 0, 36, 42], 1)
    base = solve(nodes, None)
    mount(base, nodes)
    cmds.currentTime(29)
    shape, = cmds.listConnections(scene.cache_for(nodes[0])+".resultShape", s=True, d=False, shapes=True)
    cmds.select(shape+".vtx[203]")
    grab = cmds.pyrCreateConstraint(kind="grab", cloth=nodes[0])
    cmds.pyrPickTarget(constraint=grab, target="Tip")
    grip.change_curve(grab, [29, 32, 42, 46], 1)
    return nodes, grab, goal, tip


def mount(capture, nodes):
    cmds.pyrAttachLayers("cache/pyrrha/"+capture.jobs[0]+"/result.json", cloth=nodes[0])


def check_proximity(cloth, grab, tip):
    from pyrrha_physics import grip, grip_contact
    doc = grip_contact.recording(cloth)
    assert not doc["physics"].get("drives")
    body = cmds.ls(tip,uuid=True)[0]
    assert grip_contact.collider_label(body)[1] == "|Tip"
    archived = "deadbeef-5eed-47aa-aa00-234567891234"
    label, live = grip_contact.collider_label(archived)
    assert live is None and label.endswith("deadbeef")
    args,study = grip.inspect(grab,203,29,46,radius=14.)
    cmds.pyrGripStudy(grab,json.dumps(dict(args,apply=study["patch"]["token"])))
    original = cmds.getAttr(grab+".weights")
    before = state()
    _, tight = grip_contact.inspect(grab,203,doc["jobId"],29,body,2.,1,True)
    assert not tight["contact"]["canApply"] and len(tight["contact"]["accepted"]) == 10
    opts,data = grip_contact.inspect(grab,203,doc["jobId"],29,body,2.25,1,True)
    result = data["contact"]
    assert result["canApply"] and len(result["accepted"]) == 11
    assert result["counts"] == [0,0,11] and result["center"]["proxySide"] == 1
    assert abs(result["center"]["proxyMm"]-.517)<.01
    assert abs(result["sum"]-sum(original))<1.e-9
    assert abs(result["retained"]-7.5881)<.001
    assert "11 / 31" in grip_contact.caption(data,False)
    assert state()==before
    # The current painting can be checked before the first solve with this Grab.
    rejected(lambda: grip_contact.read(grab,dict(opts,cached=True)))
    for change in (dict(jobId="0"*32),dict(body="unknown"),dict(side=0),dict(frame=28),dict(limitMm=3.)):
        altered = dict(opts,contact=dict(opts["contact"],**change))
        rejected(lambda:grip_contact.apply(grab,altered,data))
    other = grip_contact.read(grab,dict(opts,contact=dict(opts["contact"],side=-1)))
    assert not other["contact"]["canApply"] and not other["contact"]["accepted"]
    small = grip_contact.read(grab,dict(opts,contact=dict(opts["contact"],limitMm=1.)))
    assert len(small["contact"]["accepted"]) == 3 and "sum" not in small["contact"]
    assert not small["contact"]["canApply"] and small["contact"]["includesCenter"]
    assert before==state() and original==cmds.getAttr(grab+".weights")
    grip_contact.apply(grab,opts,data)
    reduced = cmds.getAttr(grab+".weights")
    assert [i for i,w in enumerate(reduced) if w] == result["accepted"]
    assert max(reduced)==1 and abs(sum(reduced)-sum(original))<1.e-9
    rejected(lambda:grip_contact.apply(grab,opts,data))
    rejected(lambda:grip_contact.select(grab,opts,data,cloth,"accepted"))
    cmds.undo()
    assert cmds.getAttr(grab+".weights")==original
    cmds.redo()
    assert cmds.getAttr(grab+".weights")==reduced
    cmds.undo()
    cmds.undo()
    assert sum(cmds.getAttr(grab+".weights")) == 1 and state()==before


def check_release_tail(grab):
    from pyrrha_physics import grip
    out = grab+".strength"
    frames = [29, 32, 42, 46]
    times = lambda: cmds.keyframe(out, q=True, timeChange=True)
    at = lambda frame: cmds.getAttr(out, time=frame)
    assert grip.following_key(grab, 46) is None
    cmds.setKeyframe(out, time=60.5, value=.35)
    cmds.setKeyframe(out, time=90, value=.8)
    assert grip.following_key(grab, 46) == 60.5
    before = times()
    assert before == frames+[60.5, 90]
    for invalid in (45, True, 76., "76"):
        rejected(lambda: grip.change_curve(grab, frames, 1, True, zero_until=invalid))
    rejected(lambda: grip.change_curve(grab, frames, 1, True, through_end=True, zero_until=76))
    assert times() == before
    # A planned second pull is preserved by default, including its subframe key.
    for last in (None, 46):
        assert grip.change_curve(grab, frames, 1, True, zero_until=last) == 4
        assert times() == before and at(46) == 0 and at(50) > 0
        cmds.undo()
    # A later key outside the solve can already exert force during the solve.
    cmds.cutKey(out, time=(60.5, 60.5), clear=True)
    assert grip.following_key(grab, 46) == 90
    grip.change_curve(grab, frames, 1, True)
    assert at(76) > 0
    cmds.undo()
    grip.change_curve(grab, frames, 1, True, zero_until=76)
    assert at(65) == at(76) == 0 and abs(at(90)-.8) < 1.e-6
    cmds.undo()
    cmds.undo()
    assert times() == before
    # An overlap only in the extension still needs explicit replacement.
    early = [-6, -5, -3, -2]
    rejected(lambda: grip.change_curve(grab, early, 1, zero_until=34), "替换")
    assert times() == before
    assert grip.change_curve(grab, early, 1, True, zero_until=34) == 5
    assert times() == early+[34, 42, 46, 60.5, 90] and at(-.25) == at(33.5) == 0
    cmds.undo()
    for mode in (0, 1, 2, 3, grip.SYMMETRIC):
        assert times() == before
        count = grip.change_curve(grab, frames, 1, True, snap=mode==0, fade=mode or 1, zero_until=76)
        assert count == (5 if mode < 2 else 8)
        assert times()[-3:] == [46, 76, 90] and grip.following_key(grab, 76) == 90
        assert abs(at(90)-.8) < 1.e-6 and at(45.75) > 0
        assert (at(45.75) == 1) == (mode == 0)
        assert all(at(46+i/4.) == 0 for i in range(121))
        cmds.undo()
        assert times() == before and abs(at(60.5)-.35) < 1.e-6
        cmds.redo()
        assert at(60.5) == at(75.75) == 0 and times()[-3:] == [46, 76, 90]
        cmds.undo()
    cmds.undo()
    cmds.undo()
    assert times() == frames and abs(at(44)-.5) < 1.e-6


def check_symmetric_fade(grab):
    from pyrrha_physics import grip
    out = grab + ".strength"
    before = cmds.keyframe(out, q=True, timeChange=True)
    frames = [29, 32, 42, 48]
    rejected(lambda: grip.change_curve(grab, frames, .4, fade=grip.SYMMETRIC), "替换")
    rejected(lambda: grip.change_curve(grab, frames, .4, True, snap=True, fade=grip.SYMMETRIC))
    rejected(lambda: grip.change_curve(grab, frames, .4, True, through_end=True, fade=grip.SYMMETRIC))
    for bad in (4., 5, True, "4"):
        rejected(lambda: grip.change_curve(grab, frames, .4, True, fade=bad))
    # Check the actual keys and interpolated values, including negative
    # frames, the odd/even cap transition and a long release.
    for length in (1, 2, 3, 4, 6, 10, 15, 16, 17, 18, 24, 129):
        end = -1
        hold = end - length
        count = grip.change_curve(grab, [hold-3, hold-2, hold, end], .4, fade=grip.SYMMETRIC)
        values = cmds.keyframe(out, q=True, time=(hold, end), valueChange=True)
        times = cmds.keyframe(out, q=True, time=(hold, end), timeChange=True)
        assert count == len(times)+2 and 5 <= len(times) <= 17
        if 4 <= length <= 16:
            assert times == list(range(hold, end+1))
        elif length > 16:
            assert all(t == int(t) for t in times)
        for t, u, v in zip(times, reversed(times), values):
            assert abs(t+u-hold-end) < 1.e-6
            x = (t-hold)/length
            assert abs(v - .4*(1-3*x*x+2*x**3)) < 1.e-7
        assert all(a > b for a,b in zip(values, values[1:]))
        for t,u,a,b in zip(times, times[1:], values, values[1:]):
            assert abs(cmds.getAttr(out, time=(t+u)*.5) - (a+b)*.5) < 1.e-6
        area = sum((u-t)*(a+b)*.5 for t,u,a,b in zip(times, times[1:], values, values[1:]))
        assert abs(area - .2*length) < 1.e-6
        cmds.undo()
        assert cmds.keyframe(out, q=True, timeChange=True) == before


def check_recorded(grab, tip, stored):
    import subprocess
    from pyrrha_physics import grip_review, worker_path

    def snapshot():
        return (state(), cmds.file(q=True, modified=True), cmds.undoInfo(q=True, undoName=True),
                cmds.undoInfo(q=True, redoName=True), sorted(cmds.ls(uuid=True)))

    before = snapshot()
    source = grip_review.Source(grab)
    request = source.query(203, 29, 46, cmds.ls(tip, uuid=True)[0])
    review = grip_review.Review(source, request)
    command = [str(worker_path().with_name("PyrrhaReviewWorker.exe")), "grip", "--input", str(source.path)]
    output = subprocess.check_output(command, input=review.payload(), timeout=30)
    report = json.loads(output.splitlines()[-1])
    review.validate(report)
    assert report["jobId"] == stored["jobId"]
    assert report["vertex"] == 203 and report["grabStiffness"] == 1.
    assert report["surfaceSamples"] == 18 and report["fullSamples"] == 11
    actual = [row for row in stored["rows"] if "observedMm" in row]
    assert len(actual) == len(report["timeline"]) == 18
    for a, b in zip(actual, report["timeline"]):
        assert a["frame"] == report["start"] + b["step"]/report["substeps"]
        assert a["strength"] == b["strength"]
        if b["strength"]:
            assert a["deltaMm"] == b["deltaMm"]
        else:
            assert "deltaMm" not in b
    source.verify()
    assert snapshot() == before
    return source


def test(project):
    from pyrrha_physics import grip
    nodes, grab, goal, tip = prepare()
    cmds.currentTime(20)
    out = grab+".strength"
    expected = [29., 32., 42., 46.]
    times = lambda: cmds.keyframe(out, q=True, timeChange=True)
    assert times() == expected
    rejected(lambda: grip.change_curve(grab, [29, 32, 42, 48], 1), "替换")
    assert times() == expected
    grip.change_curve(grab, [29, 32, 42, 48], .8, replace=True, snap=True)
    assert abs(cmds.getAttr(out, time=47.5)-.8) < 1.e-6 and cmds.getAttr(out, time=48) == 0
    cmds.undo()
    assert times() == expected
    assert abs(cmds.getAttr(out, time=44)-.5) < 1.e-6
    rejected(lambda: grip.change_curve(grab, [29, 32, 44, 42], 1))
    for fade in (2, 3):
        assert grip.change_curve(grab, [29, 32, 42, 46], 1., replace=True, fade=fade) == 7
        for frame in (42, 43, 44, 45, 46):
            assert abs(cmds.getAttr(out, time=frame) - ((46-frame)/4.)**fade) < 1.e-7
        cmds.undo()
        assert times() == expected
    rejected(lambda: grip.change_curve(grab, [29,32,42,46], 1., True, fade=0))
    rejected(lambda: grip.change_curve(grab, [29,32,42,46], 1., True, snap=True, fade=2))
    assert grip.change_curve(grab, [29,32,42,43], 1., replace=True, fade=3) == 7
    assert times() == [29.,32.,42.,42.25,42.5,42.75,43.,46.]
    assert abs(cmds.getAttr(out,time=42.5)-.125) < 1.e-6 and cmds.getAttr(out,time=46)==0
    cmds.undo()
    assert grip.change_curve(grab, [29,32,42,59], 1., replace=True, fade=2) == 11
    assert all(t == int(t) for t in times())
    values = [cmds.getAttr(out,time=42+step*.25) for step in range(69)]
    assert all(0 <= y <= x <= 1 for x,y in zip(values,values[1:]))
    cmds.undo()
    assert times() == expected
    check_release_tail(grab)
    check_symmetric_fade(grab)
    old = state()
    undo = cmds.undoInfo(q=True, undoName=True)
    options, live = grip.inspect(grab, 203, 29, 46)
    assert live["pointCount"] == 1 and live["vertex"] == 203
    assert live["patch"]["areaMm2"] > live["areaMm2"] > 0
    assert {path[-1] for path in live["paths"]} == {3, 403} and abs(live["restMm"] - 160) < .0001
    assert all(len(p) == 21 for p in live["paths"])
    far = next(r for r in live["rows"] if r["frame"] == 42)
    assert abs(far["requiredMm"]-164.826) < .01, far
    assert "固定点" in grip.summary(live), grip.summary(live)
    assert old == state() and cmds.undoInfo(q=True, undoName=True) == undo
    rejected(lambda: grip.inspect(grab, 204, 29, 46))
    rejected(lambda: grip.inspect(grab, 203, 29, 46, cached=True))
    prev = cmds.getAttr(grab+".weights")
    preview = dict(options, apply=live["patch"]["token"])
    apply = lambda: cmds.pyrGripStudy(grab, json.dumps(preview))
    assert live["grabStiffness"] == 1.
    cmds.setAttr(grab+".grabStiffness",2.5)
    rejected(apply)
    _,strong = grip.inspect(grab, 203, 29, 46)
    assert strong["grabStiffness"] == 2.5 and strong["rows"] == live["rows"]
    assert strong["areaMm2"] == live["areaMm2"] and "2.5" in grip.summary(strong)
    cmds.undo()
    apply()
    weights = cmds.getAttr(grab+".weights")
    assert len([v for v in weights if v]) == live["patch"]["vertices"] and weights[203] == 1
    assert not any(weights[:10]+weights[400:])
    reapplied = grip.inspect(grab, 203, 29, 46)[1]
    assert abs(reapplied["areaMm2"]-live["patch"]["areaMm2"]) < 1.e-4
    rejected(apply)
    cmds.undo()
    assert cmds.getAttr(grab+".weights") == prev and old == state()
    cmds.redo()
    assert cmds.getAttr(grab+".weights") == weights
    cmds.undo()
    _, normalized = grip.inspect(grab, 203, 29, 46, normalize=True)
    assert abs(normalized["patch"]["weightSum"]-1) < 1.e-9
    check_proximity(nodes[0],grab,tip)
    shot = solve(nodes)
    mount(shot, nodes)
    before = state()
    _, stored = grip.inspect(grab, 203, 29, 46, cached=True)
    assert stored["jobId"] == shot.jobs[0] and stored["grabStiffness"] == 1.
    cmds.setAttr(grab+".grabStiffness", 3.)
    assert grip.inspect(grab,203,29,46,cached=True)[1] == stored
    cmds.undo()
    assert abs(stored["areaMm2"]-live["areaMm2"]) < 1.e-4
    peak = next(r for r in stored["rows"] if r["frame"] == 42)
    assert max(abs(x-y) for x, y in zip(far["targetMm"], peak["targetMm"])) < 1.e-5
    assert abs(peak["deltaMm"][1]+14.527) < .05 and abs(peak["deltaMm"][2]-4.363) < .05
    assert 15 < math.sqrt(sum(x*x for x in peak["deltaMm"])) < 15.3
    assert all(("observedMm" in r) == (r["frame"] == int(r["frame"])) for r in stored["rows"])
    assert state() == before
    cmds.setAttr(grab+".muteStrength", True)
    recorded = check_recorded(grab, tip, stored)
    assert grip.inspect(grab, 203, 29, 46, cached=True)[1] == stored
    assert not any(row["strength"] for row in grip.inspect(grab, 203, 29, 46)[1]["rows"])
    from pyrrha_physics import scene
    cmds.setAttr(scene.cache_for(nodes[0])+".enabled", False)
    rejected(recorded.verify)
    cmds.undo()
    recorded.verify()


if __name__ == "__main__":
    run(test)
