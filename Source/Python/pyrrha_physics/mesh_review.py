"""Start-pose snapshot, validated input selection and virtual mesh responses."""
import json

from maya import cmds
from maya.api import OpenMaya as om
from . import scene
from .i18n import tr
from .locate import handle, node_name
from .recorded_source import mount_state
from .review_process import ERRORS, ReadOnlyReview
from .support import add_components


class Source:
    path = "-"  # Anonymous pipe only, no scene snapshot file.

    def __init__(self, cloth, guard=None):
        self.guard = guard
        self.cloth = handle(cloth)
        self.project = scene.project()
        self.active = scene.current()
        self.mount = mount_state(cloth)
        self.info = json.loads(cmds.pyrPreviewMesh(cloth, "describe"))
        self.shape = handle(self.info["result"])
        self.grab = None
        self.grab_points = ()
        self.polygons = None
        self.data = None

    def current(self):
        try:
            cloth = node_name(self.cloth)
            return (cloth and (not self.guard or self.guard.current())
                    and self.project == scene.project() and scene.current() == self.active
                    and self.mount == mount_state(cloth) and node_name(self.shape) == self.info["result"])
        except ERRORS:
            return False

    def verify(self):
        if self.guard:
            self.guard.verify()
        if self.current():
            desc = json.loads(cmds.pyrPreviewMesh(node_name(self.cloth), "describe"))
            if desc == self.info:
                if self.grab is None or self._weights(node_name(self.grab)) == self.grab_points:
                    return self.info["result"]
        raise ValueError(tr("预览或场景已改变，请重新检查。"))

    def snapshot(self):
        self.verify()
        if self.data is None:
            meta, raw = cmds.pyrPreviewMesh(node_name(self.cloth), "snapshot")
            info = json.loads(meta)
            self.polygons = info.pop("polygonMap", None)
            if info != self.info:
                raise ValueError(tr("预览或场景已改变，请重新检查。"))
            self.data = raw.encode("utf-8")
        return self.data

    def _weights(self, node):
        result = json.loads(cmds.pyrPreviewMesh(node_name(self.cloth), "grab", node))
        if self.info["stamp"] != result["stamp"] or not result["seeds"]:
            raise ValueError(tr("请选择有权重的抓取点。"))
        return tuple(result["seeds"])

    def grab_seeds(self, node):
        values = self._weights(node)
        self.grab, self.grab_points = handle(node), values
        return list(values)

    def read(self, kind):
        self.snapshot()
        message = tr("请只选本件的原面、顶点或自由边。")
        selection = om.MGlobal.getActiveSelectionList()
        result = set()
        shape = None
        for i in range(selection.length()):
            path, component = selection.getComponent(i)
            name = path.fullPathName()
            if (name not in (self.info["source"], self.info["result"]) or (shape and name != shape)
                    or component.isNull() or component.apiType() != kind):
                raise ValueError(message)
            shape = name
            values = om.MFnSingleIndexedComponent(component).getElements()
            if kind == om.MFn.kMeshEdgeComponent:
                mesh = om.MFnMesh(path)
                it = om.MItMeshEdge(path, component)
                while not it.isDone():
                    if not it.onBoundary():
                        raise ValueError(message)
                    result.add(tuple(sorted(mesh.getEdgeVertices(it.index()))))
                    it.next()
            else:
                result.update(values)
        if not result:
            raise ValueError(message)
        if kind == om.MFn.kMeshPolygonComponent and self.polygons is not None:
            return [i for i, p in enumerate(self.polygons) if p in result]
        return sorted(result)

    def faces(self, triangles):
        if self.polygons is None:
            return list(triangles)
        return sorted({self.polygons[i] for i in triangles})

    def locate(self, triangles, temporary=None):
        shape = self.verify()
        polygons = self.faces(triangles)
        if not polygons or min(polygons) < 0 or max(polygons) >= self.info["polygons"]:
            raise ValueError(tr("网格拓扑已改变，请重新检查。"))
        if temporary is not None:
            selection = om.MSelectionList()
            add_components(selection, shape, polygons, om.MFn.kMeshPolygonComponent)
            temporary.show(selection)
        else:
            if not cmds.undoInfo(q=True, state=True):
                raise ValueError(tr("Maya 撤销已关闭。请开启撤销再更新。"))
            cmds.select([shape+".f[{}]".format(i) for i in polygons], replace=True)


class Review(ReadOnlyReview):
    mode = "mesh"
    limit = 64 << 20

    def __init__(self, source, options):
        super().__init__(source)
        self.options = options

    @property
    def verifying(self):
        return tr("正在预览…")

    @property
    def invalid(self):
        return tr("请检查选区、布厚和新增点预算。")

    def payload(self):
        return (b'{"schemaVersion":1,"mesh":' + self.source.snapshot() + b',"options":' +
                json.dumps(self.options, allow_nan=False, separators=(",", ":")).encode() + b'}')

    def validate(self, report):
        info = self.source.info
        if (report["schemaVersion"] != 1 or report["stamp"] != info["stamp"]
                or any(info[k] != report[k] for k in ("vertices","triangles","uvCount","selfContact"))
                or not 1 <= len(report["candidates"]) <= 4):
            raise ValueError(self.invalid)
        for r in report["candidates"]:
            view = r["view"]
            if (view["width"] != 1440 or view["height"] != 768 or len(view["image"]) != 1440*768
                    or r["vertices"] != info["vertices"]+r["added"]
                    or r["method"] not in ("manual","original","near","boundary","band")
                    or (not r["narrow"] and sum(r["counts"]) != info["triangles"])):
                raise ValueError(self.invalid)
            for field in ("changed","selected","narrow","conflicts"):
                if any(type(x) is not int or not 0 <= x < info["triangles"] for x in r[field]):
                    raise ValueError(self.invalid)
