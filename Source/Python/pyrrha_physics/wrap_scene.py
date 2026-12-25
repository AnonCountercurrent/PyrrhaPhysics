"""Selection and identity checks for independent display meshes."""
import json

from maya import cmds

from .environment import identity
from .locate import node_name
from .i18n import tr


def bindings(cloth=None):
    if cloth:
        links = cmds.listConnections(cloth+".message",s=False,d=True,type="pyrWrap",plugs=True) or []
        return sorted(address.split(".")[0] for address in links if address.endswith(".cloth"))
    return sorted(cmds.ls(type="pyrWrap") or [])


def source(node,attr):
    if not node or not cmds.objExists(node):
        return None
    names = cmds.listConnections(node+"."+attr,source=True,destination=False,shapes=True) or []
    matches = cmds.ls(names[0],long=True) if len(names)==1 else []
    return matches[0] if len(matches)==1 else None


def display(node):
    return source(node,"resultShape")


def parent(mesh):
    names = cmds.listRelatives(mesh,parent=True,fullPath=True) if mesh else []
    return names[0] if names and len(names)==1 else None


def selected(selection=None):
    if selection is None:
        selection = cmds.ls(sl=True,long=True,objectsOnly=True) or []
    hits = []
    for node in bindings():
        shape = display(node)
        if set(selection).intersection((node,shape,parent(shape),source(node,"inMesh"))):
            hits.append(node)
    return hits[0] if len(hits)==1 else None


def selected_mesh():
    items = cmds.ls(sl=True,long=True) or []
    if len(items)!=1 or "." in items[0]:
        return None
    node = items[0]
    if cmds.nodeType(node)=="mesh":
        return node
    if cmds.objectType(node,isAType="transform"):
        names = cmds.listRelatives(node,shapes=True,noIntermediate=True,fullPath=True,type="mesh") or []
        if len(names)==1:
            return names[0]
    return None


def report(node):
    return json.loads(cmds.getAttr(node+".outContactReport"))


def surfaces(node):
    records = cmds.getAttr(node+".inspectionSurfaces") or ""
    items = []
    for index,line in enumerate(records.splitlines()):
        values = line.split()
        if len(values)!=3:
            raise RuntimeError(tr("验收面记录损坏，请重新指定。"))
        mesh = source(node,"obstacleMesh[{}]".format(index))
        items.append((values[0],mesh if identity(mesh)==values[0] else None))
    return items


def problem_mesh(obj,indices):
    # Reject stale issue lists even when a new mesh has the same name.
    mesh = node_name(obj)
    if not mesh or identity(mesh) is None or not indices:
        raise RuntimeError(tr("原目标已变更，请重新检查。"))
    count = cmds.polyEvaluate(mesh,vertex=True)
    if max(indices)>=count:
        raise RuntimeError(tr("目标点数已变，请重新检查。"))
    cmds.select([mesh+".vtx[{}]".format(i) for i in indices],replace=True)


def issue_summary(lines):
    labels = {"region":tr("无匹配区域"),"direction":tr("朝向不符"),"distance":tr("超出距离"),"ambiguous":tr("候选面过近")}
    types = {}
    for line in lines:
        reason = line.split()[1]
        types[reason] = types.get(reason,0)+1
    return " · ".join(tr("{} {} 点").format(labels[k],v) for k,v in types.items())
