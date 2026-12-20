"""Invalidate comparison results after edits, without evaluating geometry on time changes."""
from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma


class InputWatch:
    def __init__(self):
        self.ids = []
        self.changed = False

    def close(self, *_):
        for callback in self.ids:
            try:
                om.MMessage.removeCallback(callback)
            except RuntimeError:
                pass
        self.ids.clear()

    def _edited(self, *_):
        self.changed = True

    def _attribute(self, flags, plug, other, _):
        if flags & (om.MNodeMessage.kAttributeSet | om.MNodeMessage.kConnectionMade
                    | om.MNodeMessage.kConnectionBroken):
            self.changed = True

    def reset(self, nodes):
        self.close()
        self.changed = False
        if not nodes.get("Input"):
            return
        watch = set()
        for role, name in nodes.items():
            if not name or role in ("Cache", "Output") or not cmds.objExists(name):
                continue
            watch.add(name)
            if cmds.nodeType(name) == "mesh":
                watch.update(cmds.listHistory(name) or [])
            elif not cmds.objectType(name, isAType="transform"):
                continue
            parent = cmds.listRelatives(name, parent=True, fullPath=True)
            while parent:
                watch.add(parent[0])
                parent = cmds.listRelatives(parent[0], parent=True, fullPath=True)
        for name in watch:
            if not name or not cmds.objExists(name):
                continue
            selected = om.MSelectionList()
            selected.add(name)
            obj = selected.getDependNode(0)
            if not obj.hasFn(om.MFn.kTime):
                self.ids.append(om.MNodeMessage.addAttributeChangedCallback(obj, self._attribute))
        self.ids.append(oma.MAnimMessage.addAnimCurveEditedCallback(self._edited))
        for event in (om.MSceneMessage.kBeforeNew, om.MSceneMessage.kBeforeOpen):
            self.ids.append(om.MSceneMessage.addCallback(event, self._edited))
