"""One explicit five-line query on a previously checked pair of garments."""
import json
import math

from maya import cmds
from maya.api import OpenMaya as om
from . import scene
from .i18n import tr
from .recorded_source import mount_state
from .review_process import ERRORS
from .support import add_components


class Query:
    token = None

    def __init__(self, owner, names):
        self.owner = owner
        self.names = names
        self.active = scene.current()
        self.report = owner.report
        self.members = tuple(self.report["members"])
        self.stamp = owner.order_stamp
        self.mount = self.caches()
        self.verify()

    def caches(self):
        return [mount_state(cloth) for cloth in self.names]

    def current(self):
        try:
            return bool(self.owner.report is self.report and self.owner.order_stamp == self.stamp
                        and self.names == self.owner.names() and not self.owner.controller.active
                        and self.owner.observed.current() and self.active == scene.current()
                        and self.mount == self.caches())
        except ERRORS:
            return False

    def command(self, operation, **extra):
        if not self.current():
            raise ValueError(tr("输入已更改，请重新检查两件。"))
        data = dict(first=self.names[0],second=self.names[1],stamp=self.stamp,**extra)
        return cmds.pyrLayerOrder(operation,json.dumps(data,allow_nan=False,ensure_ascii=False))

    def verify(self):
        if self.command("verify") != 1:
            raise ValueError(tr("输入已更改，请重新检查两件。"))

    def faces(self, inner):
        selected = om.MGlobal.getActiveSelectionList()
        if selected.length() != 1:
            raise ValueError(tr("请在内层衣件上选一个面。"))
        path,component = selected.getComponent(0)
        shape = path.fullPathName()
        if (shape not in (inner["source"],inner["result"]) or component.isNull()
                or component.apiType() != om.MFn.kMeshPolygonComponent):
            raise ValueError(tr("请在内层衣件上选一个面。"))
        ids = om.MFnSingleIndexedComponent(component).getElements()
        if len(ids) != 1:
            raise ValueError(tr("请在内层衣件上选一个面。"))
        matches = json.loads(self.command("faces",inner=inner["clothId"],path=shape,polygon=ids[0]))
        return ids[0],matches

    def start(self, inner, region):
        self.cancel()
        self.token = self.command("start",inner=inner["clothId"],region=region)

    def poll(self):
        raw = cmds.pyrLayerOrder("poll",self.token)
        if raw == "running":
            return None
        self.token = None
        self.verify()
        result = json.loads(raw)
        lines = result["lines"]
        valid = [line for line in lines if line["state"] in ("ordered","reversed")]
        positives = sum(line["state"]=="ordered" for line in valid)
        expected = "ordered" if positives==5 else "reversed" if len(valid)-positives==5 else "uncertain"
        if len(lines)!=5 or result["valid"]!=len(valid) or result["state"]!=expected:
            raise ValueError(tr("无法读取检查结果。"))
        for line in lines:
            if line["state"] in ("ordered","reversed"):
                if (not math.isfinite(line["deltaMm"])
                        or any(line[k]["state"]!="hit" or len(line[k]["hits"])!=1 for k in ("inner","outer"))):
                    raise ValueError(tr("无法读取检查结果。"))
            elif line["deltaMm"] is not None:
                raise ValueError(tr("无法读取检查结果。"))
        return result

    def cancel(self, *_):
        if self.token is not None:
            ticket,self.token = self.token,None
            try:
                cmds.pyrLayerOrder("cancel",ticket)
            except ERRORS:
                # The plug-in also drains outstanding queries during unload.
                pass

    def locate(self, members, line, focus):
        if line["state"] not in ("ordered","reversed"):
            raise ValueError(tr("无法判断"))
        def endpoint(key):
            obj = line[key]
            hit, = obj["hits"]
            return dict(id=obj["id"],face=hit["face"],vertices=hit["vertices"])
        polygons = json.loads(self.command("locate",inner=members[0]["clothId"],
                                           insideHit=endpoint("inner"),outsideHit=endpoint("outer")))
        i,j = polygons
        selection = om.MSelectionList()
        for member,index in zip(members,(i,j)):
            add_components(selection,member["result"],[index],om.MFn.kMeshPolygonComponent)
        focus.show(selection)
