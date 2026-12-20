"""Measure the Maya dual-quaternion rig without opening any simulated take."""
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

from maya import cmds, standalone
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from sleeve_rig import (DRIVERS, SAMPLES, character, dag, read_pose, surface,
                        visible_shape, weights)


def influences(item, joints, span):
    cluster = item["skin"]
    assert cmds.getAttr(cluster+".skinningMethod")==1
    node = om.MSelectionList().add(cluster).getDependNode(0)
    fn = oma.MFnSkinCluster(node)
    names = [path.partialPathName() for path in fn.influenceObjects()]
    order = [names.index(name) for name in joints]
    points = item["points"]
    component = om.MFnSingleIndexedComponent()
    active = component.create(om.MFn.kMeshVertComponent)
    component.setCompleteData(len(points))
    path = dag(visible_shape(item["name"]))
    data, width = fn.getWeights(path, active)
    assert width==len(order)
    rows = [[data[i*width+j] for j in order] for i in range(len(points))]
    expected = weights(item["pattern"], span)
    assert max(abs(v-w) for a,b in zip(rows,expected) for v,w in zip(a,b))<1.e-12
    faces = list(surface(item["name"]).getVertices()[1])
    return dict(weights=rows, faces=faces, spanCm=span, skinMethod=1)


def measured(joints, low, body):
    def matrix(node):
        return list(cmds.xform(node, query=True, matrix=True, worldSpace=True))

    def xyz(name):
        return [[.01*p.x,.01*p.y,.01*p.z] for p in
                surface(name).getPoints(om.MSpace.kWorld)]
    return dict(angles=read_pose(),worldCm=[matrix(j) for j in joints],
                low=xyz(low),body=xyz(body))


def capture():
    project = Path(os.environ["PYRRHA_TEST_PROJECT"])
    cmds.workspace(project.as_posix(),openWorkspace=True)
    rig = character()
    nodes = rig["joints"]
    parents = []
    for j in nodes:
        parent = cmds.listRelatives(j,parent=True)
        parents.append(nodes.index(parent[0]) if parent else -1)
    result = dict(version=1, joints=nodes, parents=parents, plugs=DRIVERS,
                  space="world-m",angleUnit="degrees",matrixFormat="row-cm",
                  low=influences(rig["low"],nodes,15.),
                  body=influences(rig["body"],nodes,11.5), samples={})
    tests = dict(SAMPLES, Diagonal=(39.,17.,13.), Deep=(110.,30.,29.),
                 Boundary=(120.,32.,32.), Over=(131.,37.,35.), Negative=(-8.,-7.,-10.))
    for name,angles in tests.items():
        for plug,sign,angle in zip(DRIVERS,(-1,1,1),angles):
            cmds.setAttr(plug,sign*angle)
        shot = measured(nodes,rig["low"]["name"],rig["body"]["name"])
        assert max(abs(x-y) for x,y in zip(shot["angles"],angles))<1.e-8
        result["samples"][name]=shot
    folder = project/"data"/("sleeve-driver-"+uuid4().hex[:8])
    folder.mkdir()
    raw = json.dumps(result,allow_nan=False,separators=(",",":")).encode("utf8")
    with (folder/"rig.json").open("xb") as f:
        f.write(raw)
    print("RIG",folder.name,sha256(raw).hexdigest(),len(raw),len(tests))


if __name__=="__main__":
    standalone.initialize(name="python")
    try:
        capture()
    finally:
        standalone.uninitialize()
