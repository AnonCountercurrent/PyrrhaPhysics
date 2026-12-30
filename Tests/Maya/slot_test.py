"""Read-only Goal conflicts and recorded two-layer substeps against independently loaded frames."""
from copy import deepcopy
from maya import cmds

from fixture import run
from layer_task import rejected, state
from slot_rig import build, opening, settings, solve, uid


def first_change(nodes, record, goal, count):
    from pyrrha_physics import layer_capture
    from pyrrha_physics.input_change import Comparison
    old = state()

    def compare():
        reasons = Comparison(record.doc, record.peer)
        capture = layer_capture.Capture(*nodes[::-1], compare=True, comparison=reasons)
        capture.begin()
        while not capture.advance():
            pass
        assert old == state()
        assert capture.fingerprints[uid(nodes[0])] == record.doc["inputHash"]
        assert reasons.changes[uid(nodes[0])]["field"] == "same"
        return reasons.changes[uid(nodes[1])]

    assert compare()["field"] == "same"
    attr = goal+".strength"
    cmds.undoInfo(openChunk=True)
    try:
        for frame, strength in [(0, 1.), (36, 1.), (42, 0.)]:
            cmds.setKeyframe(attr, time=frame, value=strength, inTangentType="linear", outTangentType="linear")
    finally:
        cmds.undoInfo(closeChunk=True)
    change = compare()
    assert change["field"] == "strength" and change["id"] == uid(goal)
    assert change["step"] == 36*count+1 and change["after"] < change["before"] == 1.
    cmds.undo()
    assert compare()["field"] == "same"
    # Timing changes at a later key affect all samples on its incoming segment.
    cmds.keyTangent("Tip.ty", time=(18,18), edit=True, lock=False, inTangentType="flat")
    reasons = Comparison(record.doc, record.peer)
    capture = layer_capture.Capture(*nodes, compare=True, comparison=reasons)
    capture.begin()
    while not capture.advance():
        pass
    for change in reasons.changes.values():
        assert change["field"] == "motion" and change["step"] == 10*count+1, change
    cmds.undo()
    assert compare()["field"] == "same"


def check_opening():
    from pyrrha_physics.layer_probe import opening, tightest

    def cut(*depths):
        return dict(state="measured", hits=[dict(depthMm=v, sign=(-1)**j) for j, v in enumerate(depths)])
    # 7.5 mm between the sheets and a 10 mm long probe, with a 1 mm allowance on either side.
    body = dict(cut(1.2, 11.2), order="crossing", gaps=[dict(requiredMm=1.), dict(requiredMm=1.)])
    row = dict(cloth=[cut(0.), cut(7.5)], proxy=body)
    value = opening(row, 0)
    assert abs(value["spareMm"] + 4.5) < 1.e-6 and abs(value["outerMm"] + 4.7) < 1.e-6
    # Enough total room, but off centre. Physical layer order and ID order differ.
    body.update(cut(.8, 10.8), order="between")
    body["gaps"][0]["requiredMm"] = .8
    row["cloth"] = [cut(13.), cut(0.)]
    value = opening(row, 1)
    assert abs(value["spareMm"] - 1.2) < 1.e-6 and abs(value["innerMm"] + .2) < 1.e-6
    assert abs(value["innerMm"] + value["outerMm"] - value["spareMm"]) < 1.e-6
    assert opening(row, 0) is None
    invalid = [dict(row, proxy=dict(body, order=state))
               for state in ("reversed", "fold", "missing", "ambiguous", "inside", "outside")]
    invalid.append(dict(row, proxy=dict(body, state="grazing", hits=[])))
    assert tightest(invalid, 1) is None
    assert tightest(invalid+[row, row], 1) == len(invalid)


def test(project):
    check_opening()
    from pyrrha_physics import layer_capture, layer_probe, layer_result
    nodes, solver, tip, goal, blend = build()
    cmds.currentTime(19)
    cmds.select("Outer")
    for count in (4, 8):
        cmds.setAttr(solver+".substeps", count)
        report = layer_capture.inspect(*nodes)
        config = settings(nodes, tip, 9, 43)
        for key, value in (("inner", "stale"), ("collider", "other"), ("first", -1),
                           ("edgeVertex", 2000), ("normal", [0, 1, 0]), ("halfSpanMm", float("nan"))):
            rejected(lambda: layer_probe.for_capture(report, dict(config, **{key: value})))
        for timing in ((16, 30, 36), (13, 30, 36), (13, 35, 38)):
            opening(blend, *timing)
            before = state(), cmds.file(q=True, modified=True), cmds.undoInfo(q=True, undoName=True)
            result = layer_probe.targets(nodes, report, config, goal)
            assert result["faces"] == 216 and result["requiredMm"] == 1
            assert before == (state(), cmds.file(q=True, modified=True), cmds.undoInfo(q=True, undoName=True))
            conflicts = layer_probe.conflicts(result)
            if timing[1] == 35:
                assert not conflicts and abs(min(r["gapMm"] for r in result["rows"])-1.298346) < 1.e-5
            elif count == 4:
                assert conflicts == ([(11.75, 15.25)] if timing[0] == 16 else []) + [(32.25, 34.75)]
            else:
                assert conflicts[-1] == (32.25, 34.875)
        capture = solve(nodes, config)
        record = capture.result
        first_change(nodes, record, goal, count)
        import timing_test
        profile = timing_test.verify(record.path, record.doc, record)
        assert profile["seconds"]["layerProbe"] > 0
        before = state()
        data = layer_probe.recorded(record)
        assert len(data) == 34*count+1 and data[0]["proxy"]["order"] == "missing"
        assert max(r["trackingMm"] for r in data) < .5
        assert min(g["marginMm"] for r in data for g in r["proxy"]["gaps"]) > .3
        assert data[(18-9)*count]["proxy"]["order"] == "between"
        assert data[(18-9)*count]["proxy"]["pastEdgeMm"] > 0
        inner = [m["clothId"] for m in record.mapping["members"]].index(config["inner"])
        assert layer_probe.opening(data[0], inner) is None
        for key in ("proxy", "target"):
            room = layer_probe.opening(data[9*count], inner, key)
            assert 12.7 < room["widthMm"] < 13.1 and 9.7 < room["spanMm"] < 10.1
            assert min(room["innerMm"], room["outerMm"]) > .3
            assert abs(room["innerMm"] + room["outerMm"] - room["spareMm"]) < 1.e-7
        verified = layer_probe.frames(record, config)
        assert len(verified) == 35
        for calculated, saved in zip(verified, data[::count]):
            assert calculated["cloth"] == saved["cloth"]
            assert layer_probe.opening(calculated, inner) == layer_probe.opening(saved, inner)
            for key in ("target", "proxy"):
                assert calculated[key]["order"] == saved[key]["order"]
                for a, b in zip(calculated[key]["gaps"], saved[key]["gaps"]):
                    assert abs(a["gapMm"]-b["gapMm"]) < 1.e-7
        one = dict(config, first=18*count, last=18*count)
        reverse = dict(one, normal=[0, 0, -1])
        assert layer_probe.frames(record, reverse)[0]["proxy"]["order"] == "reversed"
        wrong = dict(one, inner=uid(nodes[1]), edgeVertex=-1)
        assert layer_probe.frames(record, wrong)[0]["proxy"]["order"] == "reversed"
        rejected(lambda: layer_probe.frames(record, dict(one, edgeVertex=621)))
        assert state() == before
        invalid = deepcopy(data)
        invalid[0]["target"]["gaps"][0]["marginMm"] = 1.e5
        rejected(lambda: layer_probe.validate(record, config, invalid))
        path = capture.directory/"probe.jsonl"
        content = path.read_bytes()
        path.write_bytes(content[:-10])
        rejected(lambda: layer_probe.recorded(record), "变化")
        # A damaged diagnostic must never replace, mount or invalidate motion.
        assert layer_result.record(record.path, record.doc["clothId"]) == record
        path.write_bytes(content)
        assert layer_probe.recorded(record) == data
        if count == 4:
            old = solve(nodes).result
            assert "probe" not in old.mapping
            rejected(lambda: layer_probe.recorded(old), "未记录")
            assert layer_probe.frames(old, one)[0]["proxy"]["order"] == "between"


if __name__ == "__main__":
    run(test)
