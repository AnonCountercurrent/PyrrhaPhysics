"""Known local pose, independent sculpt copy, approved point sequence and stale rejection."""
from maya import cmds
from maya.api import OpenMaya as om

from fixture import only, output, run
from layer_task import rejected
from display_test import wrapped_scene
from pose_rig import build
from sequence_test import compare
from wrap import points


def synthetic(project):
    from pyrrha_physics import display_scan as audit, shape_hold as hold
    mask = build()
    assert sum(mask) == 52
    src = audit.shape("Panel")
    guide = audit.shape("PoseGuide")
    before = set(cmds.ls(uuid=True))
    call = lambda: hold.create(src, guide, "Carrier", 40, 32, 40, mask)
    node = call()
    cmds.undo()
    assert not cmds.objExists(node) and before == set(cmds.ls(uuid=True))
    cmds.redo()
    result = hold.result(node)
    report = hold.review(node, 0, 60)
    assert not list(hold.problems(report))
    rejected(lambda: hold.approve(node,report,True))
    targets = {24:0,32:3,40:6,60:6}
    for t in range(61):
        cmds.currentTime(t)
        original, target, preview = [points(s) for s in (src,guide,result)]
        if t in targets:
            worst, index = max((10*(p-q).length(),v) for v,(p,q) in enumerate(zip(original,target)))
            assert abs(worst-targets[t]) < .001
            if targets[t]:
                assert index == 652
        for p, q, r, w in zip(original,target,preview,mask):
            if t <= 32 or not w:
                assert 10*(p-r).length() < .01
            if t >= 40:
                assert 10*(q-r).length() < .1
        if t == 36:
            assert abs(cmds.getAttr(node+".outMix")-.5)<1.e-9
        if t == 40:
            # Array indexing returns a borrowed point. The next frame replaces the array.
            frozen = om.MPoint(preview[652])
        if t == 60:
            assert 10*(frozen-target[652]).length() > 20
    cmds.setAttr(node+".enabled", False)
    assert all((p-q).length()<1.e-7 for p,q in zip(points(src),points(result)))
    cmds.undo()
    assert cmds.getAttr(node+".outStatus") == "hold"
    cmds.disconnectAttr("Carrier.worldMatrix[0]", node+".referenceMatrix")
    assert "input:" in cmds.getAttr(node+".outStatus")
    cmds.undo()
    cmds.setAttr("Carrier.sx",1.1)
    assert "input:" in cmds.getAttr(node+".outStatus")
    cmds.undo()
    cmds.setAttr(node+".checksum", "damaged", type="string")
    assert "input:" in cmds.getAttr(node+".outStatus")
    cmds.undo()
    path = (project/"shaping.ma").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(path, open=True, force=True)
    assert cmds.getAttr(node+".outStatus") == "hold"
    assert 10*(points(result)[652]-points(guide)[652]).length() < .1


def registered():
    from pyrrha_physics import shape_hold as hold, delivery, scene, sequence, fidelity
    from pyrrha_sequence import Sequence
    cloth, target, wrap, displayed, floor = wrapped_scene()
    scene.choose(cloth)
    carrier = cmds.createNode("transform", name="Stable")
    for name in [output(), displayed]:
        cmds.currentTime(2)
        guide = hold.sculpt(name,carrier)
        assert not cmds.listConnections(guide+".inMesh", s=True, d=False)
        cmds.move(0,.125,0,guide+".vtx[0]",relative=True)
        mask = [1.]+[0.]*(cmds.polyEvaluate(name,vertex=True)-1)
        node = hold.create(name,guide,carrier,2,1,3,mask,"delta")
        result = hold.result(node)
        rejected(lambda: sequence.preview(node))
        for t in (1,2,3):
            cmds.currentTime(t)
            errors = [10*(p-q).length() for p,q in zip(points(name),points(result))]
            assert abs(errors[0]-.625*(t-1)) < .001 and max(errors[1:]) < .001
        checked = name == displayed
        report = hold.review(node,1,3,[floor] if checked else [],.9)
        for row in report["rows"]:
            entry, = row["playback"]
            assert entry["hold"] and entry["frame"] == row["frame"] and entry["rate"] == 1
        if not checked:
            rejected(lambda: hold.approve(node,report))
        import json
        from pyrrha_physics import display_scan
        region = display_scan.region(result, "vertices", [0])
        partial = dict(report, options=dict(report["options"], region=region))
        rejected(lambda: hold.approve(node,partial,allow_no_obstacles=True))
        hold.approve(node,report,allow_no_obstacles=not checked)
        original = cmds.getAttr(node+".approval")
        altered = json.loads(original)
        altered["options"]["region"] = region
        cmds.setAttr(node+".approval",json.dumps(altered),type="string")
        rejected(lambda: sequence.preview(node))
        cmds.setAttr(node+".approval",original,type="string")
        request = delivery.Request(node,alembic=False)
        assert request.current()
        request.close()
        for space in ("world","object"):
            seq = Sequence(sequence.export(node,include_bind_pose=True,space=space))
            assert fidelity.readback(seq.root)["passed"]
            review = seq.info["target"]["shapeHold"]
            assert review["mode"]=="delta" and review["active"]==1 and review["comparisons"]==int(checked)
            for t in seq.frames:
                cmds.currentTime(t)
                compare(seq.frame(t),result)
            baseline = Sequence(sequence.export(hold.source_node(node),include_bind_pose=True))
            assert baseline.bind_pose().world() == seq.bind_pose().world()
            assert "shapeHold" not in baseline.info["target"]
        cmds.setAttr(result+".pnts[1].pntx", .25)
        rejected(lambda: sequence.export(node))
        cmds.undo()
        assert cmds.getAttr(node+".outStatus") == "hold"
        if checked:
            cmds.setAttr("Floor.translateY", 30)
            rejected(lambda: sequence.export(node))
            rejected(lambda: hold.approve(node,report))
            cmds.undo()
            cmds.setAttr(wrap+".weights",[.9]*6,type="doubleArray")
            assert "input:" in cmds.getAttr(node+".outStatus")
            rejected(lambda: display_scan.scan(result,1,3))
            rejected(lambda: sequence.export(node))
            cmds.undo()
        cmds.setAttr(only("pyrCache")+".enabled",False)
        assert "input:" in cmds.getAttr(node+".outStatus")
        assert display_scan.scan(result,1,1)["rows"][0]["playback"][0]["input"]
        cmds.undo()
        assert cmds.getAttr(node+".outStatus")=="hold"
        assert Sequence(seq.root).info == seq.info


def test(project):
    synthetic(project)
    registered()


if __name__=="__main__":
    run(test)
