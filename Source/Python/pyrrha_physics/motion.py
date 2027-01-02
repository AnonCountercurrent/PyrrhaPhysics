"""Read a mounted result by identity. Only an explicit locate changes Maya state."""
from hashlib import sha256
import math
from pathlib import Path

from maya import cmds
from maya.api import OpenMaya as om

from .i18n import tr
from . import scene
from .locate import handle, node_name, selected_vertices


STALE = "缓存、衣件或场景已变更。请重新打开停稳检查。"
PICK = "请只选择此布料缓存输出网格上的顶点。"
ERRORS = (KeyError, IndexError, OSError, TypeError, ValueError, RuntimeError, OverflowError)


def _stamp(path):
    status = path.stat()
    return status.st_size, status.st_mtime_ns, status.st_ino


def _selected(shape, count):
    return selected_vertices(shape, count, tr(PICK))


class MountedSource:
    """Identity and displayed topology shared by read-only cache queries."""
    stale = STALE

    def __init__(self, allow_single=False):
        cloth = scene.current()
        cache = scene.cache_for(cloth)
        if not cache or not cmds.getAttr(cache+".enabled"):
            raise ValueError(tr("请先挂载并显示要检查的缓存。"))
        relative = cmds.getAttr(cache+".manifestPath") or ""
        parts = Path(relative).parts
        if (len(parts)!=4 or parts[:2]!=("cache","pyrrha") or parts[2]==".."
                or parts[3]!="result.json"):
            raise ValueError(tr("请挂载当前工程中的缓存。"))
        self.project = scene.project()
        self.path = self.project/relative
        if self.path.resolve().parent.parent != (self.project/"cache"/"pyrrha").resolve():
            raise ValueError(tr("缓存清单位于工程目录之外。"))
        self.relative = relative
        info = scene.validate()
        self.positions = self.path.parent/"output"/"positions.bin"
        self.stamps = self._stamps()
        doc = scene.result_summary(self.path,info["clothId"])
        if (type(doc["startFrame"]) is not int or type(doc["endFrame"]) is not int
                or not -(2**31)<=doc["startFrame"]<=doc["endFrame"]<2**31
                or (not allow_single and doc["startFrame"]==doc["endFrame"])
                or doc["endFrame"]-doc["startFrame"]>=1000000):
            raise ValueError(tr("此缓存没有可测量的帧间隔。"))
        self.document = doc
        self.start,self.end = doc["startFrame"],doc["endFrame"]
        self.fps = doc["fps"]
        self.count = doc["vertexCount"]
        self.job = doc["jobId"]
        self.input_hash = doc["inputHash"]
        self.checksum = doc["outputHash"]
        self.topology = doc["topologyHash"]
        self.digest = sha256(self.path.read_bytes()).hexdigest()
        self.identity = doc["clothId"]
        self.owner = handle(cloth)
        self.cache = handle(cache)
        self.output = handle(info["result"])
        self.source = handle(info["source"])
        self.verify(info)

    def _stamps(self):
        return _stamp(self.path),_stamp(self.positions)

    def current(self):
        try:
            cloth,cache,result = [node_name(h) for h in (self.owner,self.cache,self.output)]
            fps = om.MTime(1,om.MTime.kSeconds).asUnits(om.MTime.uiUnit())
            return bool(cloth and cache and result and self.project==scene.project()
                        and scene.current()==cloth and scene.cache_for(cloth)==cache
                        and cmds.ls(cloth,uuid=True)==[self.identity]
                        and cmds.getAttr(cache+".enabled")
                        and cmds.getAttr(cache+".manifestPath")==self.relative
                        and cmds.getAttr(cache+".boundClothId")==self.identity
                        and cmds.getAttr(cache+".boundOutputHash")==self.checksum
                        and cmds.isConnected(cache+".outMesh",result+".inMesh")
                        and cmds.isConnected(result+".message",cache+".resultShape")
                        and math.isclose(fps,self.fps,rel_tol=1e-6)
                        and self._stamps()==self.stamps)
        except ERRORS:
            return False

    def verify(self, info=None):
        if not self.current():
            raise ValueError(tr(self.stale))
        info = info or scene.validate()
        if (info["result"]!=node_name(self.output) or info["source"]!=node_name(self.source)
                or info["vertices"]!=self.count or info["topologyHash"]!=self.topology
                or self.digest!=sha256(self.path.read_bytes()).hexdigest()):
            raise ValueError(tr(self.stale))
        if cmds.getAttr(node_name(self.cache)+".outStatus")!="cache":
            raise ValueError(tr("请在此缓存的有效帧内显示已挂载结果，并确认拓扑与帧率。"))
        return info["result"]


class Source(MountedSource):
    def selected_vertices(self):
        """Snapshot simulation vertex IDs independently of subsequent navigation."""
        return tuple(_selected(self.verify(), self.count))

    def request(self, start, end, width, limits, selected):
        shape = self.verify()
        if (any(type(i) is not int for i in (start,end,width))
                or not self.start<=start<end<=self.end or not 1<=width<=end-start):
            raise ValueError(tr("起止帧之间至少要包含一个完整观察窗。"))
        if len(limits)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) or x<=0
                                 for x in limits):
            raise ValueError(tr("三个位移上限都应大于零。"))
        req = dict(schemaVersion=1, manifestSha256=self.digest, outputHash=self.checksum,
                   clothId=self.identity, startFrame=start, endFrame=end, intervals=width,
                   stepP95Mm=limits[0], peakMm=limits[1], driftP95Mm=limits[2])
        if selected:
            req["vertices"] = _selected(shape,self.count)
        return req

    def locate(self, frame, vertex=None, *, recorded=False):
        shape = self.verify()
        valid = type(frame) is int or (recorded and type(frame) is float and math.isfinite(frame))
        if (not valid or not self.start<=frame<=self.end
                or (vertex is not None and (type(vertex) is not int or not 0<=vertex<self.count))):
            raise ValueError(tr("该帧或顶点超出缓存范围。"))
        if cmds.play(query=True,state=True):
            raise ValueError(tr("请先暂停播放。"))
        previous = cmds.currentTime(query=True)
        selection = om.MGlobal.getActiveSelectionList()
        try:
            cmds.currentTime(frame)
            requested = om.MTime(frame, om.MTime.uiUnit()).value if recorded else frame
            if cmds.currentTime(query=True)!=requested or self.verify()!=shape:
                raise ValueError(tr(STALE))
            if recorded and not math.isclose(cmds.getAttr(node_name(self.cache)+".outSampleFrame"),
                                             frame, rel_tol=0., abs_tol=1.e-7):
                raise ValueError(tr(STALE))
            if vertex is not None:
                cmds.select("{}.vtx[{}]".format(shape,vertex),replace=True)
                if _selected(shape,self.count)!=[vertex]:
                    raise ValueError(tr("无法选中输出点，请检查选择限制。"))
        except ERRORS:
            if node_name(self.owner):
                try:
                    cmds.currentTime(previous)
                finally:
                    om.MGlobal.setActiveSelectionList(selection)
            raise
