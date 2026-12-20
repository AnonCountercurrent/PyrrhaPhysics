"""Probe Artisan discovery and actual writes in the isolated GUI only."""
import json
import os
from pathlib import Path

from maya import cmds, mel
from fixture import output
from physical import grid


def experiment(root, log):
    assert os.environ["PYRRHA_GUI_TEST"] == "isolated"
    assert Path(os.environ["MAYA_APP_DIR"]).resolve() == (root / "preferences").resolve()
    cmds.file(new=True, force=True)
    yield 700
    cmds.undoInfo(stateWithoutFlush=True)
    transform = grid(7, 7)
    cloth = cmds.pyrCreateCloth()
    shape = output()
    source = cmds.listConnections(cloth + ".inMesh", source=True, destination=False, shapes=True)[0]
    cmds.pyrSetWeights(node=cloth, allVertices=True, value=0.25)
    cmds.addAttr(shape, longName="controlMap", dataType="doubleArray")
    mel.eval('setAttr -type "doubleArray" "{}.controlMap" 49 {};'.format(shape, "0.125 " * 49))
    assert cmds.getAttr(shape + ".controlMap") == [0.125] * 49
    fields = [(shape, "controlMap"), (cloth, "followWeights")]
    for side, indices in (("Left", "0:6"), ("Right", "42:48")):
        cmds.select(shape + ".vtx[{}]".format(indices))
        node = cmds.rename(cmds.pyrCreateConstraint(kind="grab"), side + "_Grab")
        ctrl = cmds.spaceLocator(name=side + "_Hand")[0]
        cmds.pyrPickTarget(constraint=node, target=ctrl)
        fields.append((node, "weights"))

    def snapshot():
        return {node: cmds.getAttr(node + "." + attr) for node, attr in fields}

    keys = [(cmds.nodeType(node), node, attr) for node, attr in fields]
    registered = sorted({(kind, attr) for kind, node, attr in keys})
    for kind, attr in registered:
        cmds.makePaintable(kind, attr, attrType="doubleArray")
        log("Registered {}.{} as doubleArray".format(kind, attr))
    ctx = cmds.artAttrCtx("pyrIsolatedArtProbe")
    log("Undo initial " + str(cmds.undoInfo(q=True, state=True)))
    log("Tool command " + str(mel.eval("whatIs artSetToolAndSelectAttr")))
    log("Context " + ctx)
    report = []

    def query(flag):
        try:
            return cmds.artAttrCtx(ctx, q=True, **{flag: True})
        except (RuntimeError, TypeError) as exc:
            return "Error " + str(exc)

    try:
        for selected in (transform, shape, source, transform, transform, transform, transform):
            cmds.setToolTo("selectSuperContext")
            if len(report) == 4:
                cmds.makePaintable("mesh", "controlMap", remove=True)
                registered.remove(("mesh", "controlMap"))
                log("Controls removed, unmodified scene graph")
            if len(report) == 5:
                # Probe graph discovery without copying any attribute to the render geometry.
                cache = cmds.ls(type="pyrCache")[0]
                cmds.addAttr(cache, longName="probeSources", attributeType="message", multi=True)
                for index, (node, attr) in enumerate(fields[2:]):
                    cmds.connectAttr(node + ".message", cache + ".probeSources[{}]".format(index))
                log("Probe links from each constraint to the cache")
            if len(report) == 6:
                for node, attr in fields[2:]:
                    cmds.addAttr(node, longName="probeMesh", dataType="mesh")
                    cmds.connectAttr(source + ".outMesh", node + ".probeMesh")
                log("Added direct mesh inputs to the two constraints")
            cmds.select(selected, replace=True)
            if len(report) >= 3:
                mel.eval("ArtPaintAttrTool")
                ctx = cmds.currentCtx()
            else:
                cmds.setToolTo(ctx)
            cmds.refresh(force=True)
            yield 400
            info = dict(selection=selected, context=ctx, nodes=query("paintNodeArray"),
                        attributes=query("objattrArray"), initial=query("attrSelected"), attempts=[])
            report.append(info)
            log(str(info))
            for kind, node, attr in keys:
                if node == shape and len(report) >= 5:
                    continue
                address = ".".join((kind, cmds.ls(node, long=True)[0], attr))
                attempt = dict(request=address, changed=[], undo=False)
                info["attempts"].append(attempt)
                try:
                    if len(report) >= 4:
                        mel.eval('artSetToolAndSelectAttr("artAttrCtx", "{}")'.format(address))
                        ctx = cmds.currentCtx()
                    else:
                        cmds.artAttrCtx(ctx, edit=True, paintattrselected=address)
                    yield 120
                    attempt["selected"] = query("attrSelected")
                    if node in str(attempt["selected"]) and attr in str(attempt["selected"]):
                        before = snapshot()
                        cmds.artAttrCtx(ctx, edit=True, value=0.625 + len(report) * 0.05)
                        cmds.artAttrCtx(ctx, edit=True, clear=True)
                        yield 180
                        after = snapshot()
                        attempt["changed"] = [k for k in before if before[k] != after[k]]
                        attempt["undo_state"] = cmds.undoInfo(q=True, state=True)
                        attempt["command"] = cmds.undoInfo(q=True, undoName=True)
                        if attempt["changed"] and not cmds.undoInfo(q=True, undoQueueEmpty=True):
                            cmds.undo()
                            yield 180
                            attempt["undo"] = snapshot() == before
                except (RuntimeError, TypeError) as exc:
                    attempt["error"] = str(exc)
                log(str(attempt))
            (root / "artisan.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    finally:
        cmds.setToolTo("selectSuperContext")
        for kind, attr in registered:
            cmds.makePaintable(kind, attr, remove=True)
    active = [attempt for record in report for attempt in record["attempts"] if attempt["undo"]]
    assert any(a["changed"] == [shape] for a in active), "Missing undoable shape control"
    log("Verified independent writes: " + repr([a["changed"] for a in active]))
