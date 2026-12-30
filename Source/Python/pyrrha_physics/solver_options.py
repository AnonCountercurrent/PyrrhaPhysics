"""Undoable, static solver choices and per-garment collider links."""
from contextlib import contextmanager
import math
from uuid import uuid4

from maya import cmds

from .i18n import tr


@contextmanager
def change(name):
    token = "Pyrrha " + name + " " + uuid4().hex[:8]
    cmds.undoInfo(openChunk=True, chunkName=token)
    try:
        try:
            yield
        finally:
            cmds.undoInfo(closeChunk=True)
    except Exception:
        if cmds.undoInfo(q=True, state=True) and cmds.undoInfo(q=True, undoName=True) == token:
            cmds.undo()
        raise


def find(cloth, collider):
    """Return the connected array element. Deleted colliders never match by name."""
    matches = []
    attr = cloth + ".contactPairs"
    for index in cmds.getAttr(attr, multiIndices=True) or ():
        pair = "{}[{}]".format(attr, index)
        if cmds.isConnected(collider + ".message", pair + ".pairCollider"):
            matches.append(pair)
    if len(matches) > 1:
        raise RuntimeError(tr("这个衣件和碰撞体有多个摩擦设置，请检查连接。"))
    return matches[0] if matches else None


def set_friction(cloth, collider, value):
    """None inherits the collider. Zero disables friction while retaining contact."""
    if (cmds.nodeType(cloth) != "pyrCloth" or cmds.nodeType(collider) != "pyrCollider" or
            cmds.connectionInfo(cloth + ".solver", sourceFromDestination=True) !=
            cmds.connectionInfo(collider + ".solver", sourceFromDestination=True)):
        raise ValueError(tr("请选择同一求解组中的衣件与碰撞体。"))
    if value is not None and (not math.isfinite(value) or value < 0):
        raise ValueError(tr("摩擦系数必须是非负有限值。"))
    pair = find(cloth, collider)
    if value is None:
        if pair:
            cmds.removeMultiInstance(pair, b=True)
        return
    if pair:
        if cmds.getAttr(pair+".pairFriction") != value:
            cmds.setAttr(pair+".pairFriction", value)
        return
    attr = cloth + ".contactPairs"
    index = max(cmds.getAttr(attr, multiIndices=True) or [-1])+1
    pair = "{}[{}]".format(attr, index)
    with change("pair friction"):
        cmds.connectAttr(collider+".message", pair+".pairCollider")
        cmds.setAttr(pair+".pairFriction", value)
        if find(cloth, collider) != pair or cmds.getAttr(pair+".pairFriction") != value:
            raise RuntimeError(tr("未能保存本件摩擦设置。"))


def ribbon_preset(solver):
    """Change the three controls together without touching steps, contacts or materials."""
    choices = ((".strictConvergence", True), (".femPreconditioner", 1), (".velocityPrediction", 1))
    edits = [(solver+key, value) for key, value in choices if cmds.getAttr(solver+key) != value]
    if not edits:
        return
    if not all(cmds.getAttr(plug, settable=True) for plug, _ in edits):
        raise RuntimeError(tr("属性已锁定或被连接，请检查属性编辑器。"))
    with change("ribbon preset"):
        for plug, value in edits:
            cmds.setAttr(plug, value)
