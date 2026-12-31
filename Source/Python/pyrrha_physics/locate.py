"""Resolve a reported object by Maya identity, including across renames."""
import math
from maya import cmds
from maya.api import OpenMaya as om

from .i18n import tr
from . import scene


def handle(node):
    return om.MObjectHandle(om.MSelectionList().add(node).getDependNode(0))


def node_name(ref):
    if ref is None or not ref.isValid() or not ref.isAlive():
        return None
    obj = ref.object()
    if obj.hasFn(om.MFn.kDagNode):
        return om.MFnDagNode(obj).fullPathName()
    return om.MFnDependencyNode(obj).name()


def incoming(ref):
    node = om.MFnDependencyNode(ref.object())
    source = node.findPlug("inMesh",False).source()
    if not source.isNull and source.node().hasFn(om.MFn.kMesh):
        return om.MObjectHandle(source.node())
    return None


def selected_vertices(shape, count, message):
    active = om.MGlobal.getActiveSelectionList()
    vertices = set()
    for index in range(active.length()):
        try:
            path, component = active.getComponent(index)
        except (RuntimeError, TypeError):
            raise ValueError(message)
        if (path.fullPathName()!=shape or component.isNull()
                or not component.hasFn(om.MFn.kMeshVertComponent)):
            raise ValueError(message)
        part = om.MFnSingleIndexedComponent(component)
        vertices.update(range(count) if part.isComplete else part.getElements())
    if not vertices or min(vertices)<0 or max(vertices)>=count:
        raise ValueError(message)
    return sorted(vertices)


class Targets:
    """Keep object handles from this open scene. A reopened file starts a new lifetime."""
    def __init__(self, cloth, fps, peer=None):
        self.owner = handle(cloth)
        self.peer = handle(peer) if peer else None
        self.project = scene.project()
        self.fps = fps
        self.refs = {"": self.owner, "follow": self.owner}
        self.sources = {"": incoming(self.owner)}
        for node in scene.colliders() + scene.constraints(cloth):
            uid = cmds.ls(node,uuid=True)[0]
            self.refs[uid] = handle(node)
            if cmds.nodeType(node)=="pyrCollider":
                self.sources[uid] = incoming(self.refs[uid])

    def current(self):
        owner = node_name(self.owner)
        fps = om.MTime(1,om.MTime.kSeconds).asUnits(om.MTime.uiUnit())
        choices = (owner,)
        if self.peer is not None:
            partner = node_name(self.peer)
            if not partner:
                return False
            choices = (owner,partner)
        return (bool(owner) and scene.current() in choices and self.project==scene.project()
                and math.isclose(fps,self.fps,rel_tol=1e-6))

    def name(self, uid):
        return node_name(self.refs.get(uid))

    def resolve(self, uid=""):
        if not self.current():
            return None
        name = self.name(uid)
        if not name:
            return None
        if uid and uid != "follow" and cmds.ls(name,uuid=True)!=[uid]:
            return None
        if uid in self.sources:
            original = self.sources[uid]
            current = incoming(self.refs[uid])
            if not current or not node_name(original) or original.object()!=current.object():
                return None
            shape = om.MFnDagNode(current.object()).getPath()
            shape.pop()
            return shape.fullPathName()
        if uid != "follow" and name not in scene.constraints(node_name(self.owner)):
            return None
        return name

    def act(self, uid, frame=None):
        node = self.resolve(uid)
        if not node:
            raise RuntimeError(tr("场景、衣件或对象已变更，请刷新后重新检查。"))
        if frame is None:
            cmds.select(node,replace=True)
        else:
            cmds.currentTime(frame)
