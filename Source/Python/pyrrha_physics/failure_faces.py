"""Present verified local triangles without confusing preview geometry and evidence."""
import struct

from maya import cmds
from maya.api import OpenMaya as om

from .i18n import tr
from . import layer_scene, scene
from .layer_failure import address
from .locate import handle, incoming, node_name


class Faces:
    def __init__(self, event):
        self.info = event.get("layers")
        self.names = []
        self.objects = []
        if self.info:
            for key, item in zip("AB", self.info["members"]):
                uid = item["clothId"]
                nodes = cmds.ls(uid, type="pyrCloth", long=True) or []
                ref = handle(nodes[0]) if len(nodes) == 1 else None
                name = node_name(ref) or uid[:8]
                self.names.append("{} · {}".format(key, layer_scene.short(name, 18)))
                self.objects.append((ref, incoming(ref) if ref else None))

    def compact(self, face):
        if not self.info:
            return str(face)
        i, local = address(self.info, face)
        return "{} {}".format("AB"[i], local)

    def describe(self, face):
        if not self.info:
            return tr("布三角 {}").format(face)
        i, local = address(self.info, face)
        return tr("{} · 三角面 {}").format(self.names[i], local)

    def local_vertices(self, hit):
        base = 0
        if self.info:
            i, _ = address(self.info, hit["face"])
            base = self.info["members"][i]["vertexBase"]
        return [v-base for v in hit["vertices"]]

    def legend(self):
        gap = self.info["gap"]
        return tr("两件最近 {:.6f} mm    {} 面 {}    {} 面 {}").format(
            gap["mm"], self.names[0], gap["firstFace"], self.names[1], gap["secondFace"])

    def connected(self):
        for m, (ref, mesh) in zip(self.info["members"], self.objects):
            name = node_name(ref)
            if not name or not node_name(mesh) or cmds.ls(name, uuid=True) != [m["clothId"]]:
                return False
            live = incoming(ref)
            if not live or mesh.object() != live.object():
                return False
        return True

    def current_meshes(self):
        if not self.connected():
            raise ValueError(tr("衣件或源网格已变化，只能查看原始记录。"))
        result = []
        for job, (ref, _) in zip(self.info["members"], self.objects):
            data = scene.validation_info(cmds.pyrValidate(cloth=node_name(ref)))
            if data["clothId"] != job["clothId"] or data["topologyHash"] != job["topologyHash"]:
                raise ValueError(tr("当前两件的拓扑与采集记录不同，不能定位。"))
            result.append(data)
        return result

    def select(self, source, face):
        # No time change. The active version may put this triangle elsewhere.
        i, local = address(self.info, face)
        shape = self.current_meshes()[i]["result"]
        source.verify()
        with (source.pair.folders[i] / "input" / "triangles.bin").open("rb") as stream:
            stream.seek(local * 12)
            raw = stream.read(12)
        path = om.MSelectionList().add(shape).getDagPath(0)
        mesh = om.MFnMesh(path)
        if (len(raw) != 12 or local >= mesh.numPolygons or
                tuple(mesh.getPolygonVertices(local)) != struct.unpack("<3I", raw)):
            raise ValueError(tr("显示网格的面序与记录不一致，无法选择。"))
        fn = om.MFnSingleIndexedComponent()
        component = fn.create(om.MFn.kMeshPolygonComponent)
        fn.addElement(local)
        selection = om.MSelectionList()
        selection.add((path, component))
        om.MGlobal.selectCommand(selection, om.MGlobal.kReplaceList)
