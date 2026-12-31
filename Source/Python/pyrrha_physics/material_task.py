"""A separate, revocable live comparison before changing preview shading."""
import json
from queue import Empty, Queue
from threading import Event, Thread
from uuid import uuid4

from maya import cmds
from PySide2 import QtCore

from . import map_files, map_material, map_meta as meta
from .atlas_meta import current, require
from .clip_run import _find
from .i18n import StatusText, tr


LABELS = dict(materialChecking="核对贴图预览", materialReview="请确认预览材质",
              materialFiles="核对安装文件", materialApplied="已安装预览材质")


class MaterialTask(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.maps = parent.maps
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.phase, self.message, self.target = "idle", "", ""
        self.completed, self.total = 0, 1
        self.cancel_pending = False
        self.directory = self.ref = self.proof = self.approval = self.result = None
        self._audit = self._mail = self._stop = None

    @property
    def active(self):
        return self.timer.isActive()

    def _current(self):
        return bool(self.ref and self.ref == self.maps.ref and self.maps.result is self._verified
                    and self.ref.project == current() and not self.maps.stale
                    and self._verified["report"] == self._report)

    def reviewed(self):
        return bool(not self.parent().active and self._audit and self.approval
                    and self.maps.ready() and self._current())

    def _check(self):
        require(self._current(), tr("场景或贴图来源有变，请重新复核。"))
        self.ref.check()
        meta.sources(self.ref.project, self._report)
        require(meta.signature(self.maps.program) == self.maps.digest, tr("烘焙程序已变，请重新复核。"))

    def begin(self, ref):
        require(not self.active and self.maps.ready() and ref == self.maps.ref,
                tr("请先独立复核本次连续贴图。"))
        self.release()
        self.result = None
        self.ref, self.directory = ref, ref.folder
        self._verified = self.maps.result
        doc = self._report = json.loads(json.dumps(self._verified["report"], allow_nan=False))
        self._check()
        self.target, self.reader, self.index = map_material.target(doc)
        cloth = _find(doc["source"]["clothId"], "pyrCloth", tr("衣件"))
        target = _find(doc["template"]["shapeId"], "mesh", tr("原低模"))
        uid = uuid4().hex
        raw = cmds.pyrCheckMapPreview(begin=uid, cloth=cloth, target=target, preview=self.target,
                                      clipId=doc["clipId"], manifestHash=doc["clipSha256"],
                                      receiverId=doc["receiverId"], receiverHash=doc["receiverSha256"])
        self._audit = uid
        try:
            info = self._begin = json.loads(raw)
            capture = info["capture"]
            self.completed, self.total = 0, 1+(doc["count"]-1)*doc["substeps"]
            require(info["id"] == doc["clipId"] and info["manifestSha256"] == doc["clipSha256"]
                    and info["job"] == doc["source"]["jobId"] and info["snapshot"] == doc["snapshotId"]
                    and info["checkMidpoints"] is True and info["completed"] == 0
                    and info["total"] == self.total and all(info[k] == doc[k] for k in (
                        "firstFrame", "lastFrame", "substeps"))
                    and capture["id"] == doc["receiverId"] and capture["preview"] == self.target
                    and capture["uvSet"] == doc["template"]["uvSet"]
                    and all(capture[k] == doc[k] for k in ("previewId", "readerId", "snapshotSha256")),
                    tr("现场对象不属于本次烘焙。"))
            self.phase, self.message = "materialChecking", ""
            self.timer.start(1)
        except Exception:
            self.release()
            raise

    def _sample(self):
        doc = self._report
        if self.completed < self.total:
            count = cmds.pyrCheckMapPreview(sample=self._audit)
            require(count == self.completed+1, tr("现场核对顺序异常。"))
            self.completed = count
            self.message = StatusText("第 {:g} 帧", doc["firstFrame"]+(count-1)/doc["substeps"])
            self.changed.emit()
            return
        self._check()
        proof = json.loads(cmds.pyrCheckMapPreview(review=self._audit))
        capture = proof["capture"]
        start = dict(self._begin, completed=self.total)
        initial = start.pop("capture")
        require(all(proof[k] == v for k, v in start.items()) and proof["sceneChecked"] is True
                and proof["integerFrames"] == doc["count"]
                and proof["midpoints"]["samples"] == (self.total-1)*proof["targets"]
                and all(capture[k] == v for k, v in initial.items())
                and capture["sha256"] == doc["receiverSha256"]
                and 0 <= capture["maxAxisDifference"] <= 1.e-6
                and 0 <= capture["maxPointDifferenceMm"] <= 1.e-6, tr("预览与烘焙接收面不同。"))
        self.proof = proof
        self.approval = uuid4().hex
        self._end("materialReview", StatusText("请确认只更换独立预览的材质。"))

    def confirm(self, approval):
        require(approval and self.approval == approval, tr("请先核对同一预览。"))
        try:
            require(self.reviewed(), tr("现场确认已过期。"))
            self.approval = None
            self._check()
            self._confirm_scene(final=False)
            self.phase, self.message = "materialFiles", StatusText("正在逐文件核对。")
            self.completed, self.total = 0, self._report["count"]
            self._mail, self._stop = Queue(), Event()
            Thread(target=map_files.scan, args=(self.ref, self._report, self._mail, self._stop),
                   daemon=True).start()
            self.timer.start(15)
        except Exception as exc:
            self.release()
            self.phase, self.message = "failed", str(exc)
            self.changed.emit()
            raise

    def _confirm_scene(self, final):
        args = map_material.target(self._report)
        require(args == (self.target, self.reader, self.index), tr("独立预览或 UV 集已变更。"))
        if final:
            raw = cmds.pyrCheckMapPreview(finish=self._audit)
            self._audit = None
        else:
            raw = cmds.pyrCheckMapPreview(review=self._audit)
        require(json.loads(raw) == self.proof, tr("场景核对结果有变，请重新检查。"))

    def _poll(self):
        for _ in range(32):
            try:
                kind, item = self._mail.get_nowait()
            except Empty:
                return
            if kind == "progress":
                if not self.cancel_pending:
                    self.completed = item
                    self.message = StatusText("第 {} 帧", self._report["firstFrame"]+item-1)
                    self.changed.emit()
                continue
            if self.cancel_pending or self.maps.stale:
                self._end("cancelled", StatusText("已停止，未安装材质。"))
                return
            if kind == "failed":
                raise RuntimeError(item)
            require(kind == "finished" and item and self.completed == self.total,
                    tr("贴图文件检查未完成。"))
            self._check()
            self._confirm_scene(final=True)
            map_files.validate(item)
            self.result = map_material.install(self.ref, self._report)
            self._end("materialApplied", StatusText("已更换独立预览的材质，可一次撤销。"))
            return

    def _tick(self):
        try:
            if self._mail is not None:
                self._poll()
            elif self.maps.stale:
                self._end("cancelled", StatusText("场景或工程已切换，请重新核对。"))
            else:
                self._sample()
        except Exception as exc:
            self._end("failed", str(exc))

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        if self._stop:
            self.cancel_pending = True
            self._stop.set()
            self.changed.emit()
        else:
            self._end("cancelled", StatusText("已停止，未安装材质。"))

    def release(self):
        require(not self.active, tr("请先停止材质任务。"))
        if self._audit:
            try:
                cmds.pyrCheckMapPreview(abort=self._audit)
            except RuntimeError:
                pass
        self._audit = self.approval = self.proof = self._mail = self._stop = None
        if self.phase == "materialReview":
            self.phase, self.message = "idle", StatusText("请重新核对独立预览。")

    def _end(self, phase, message):
        self.timer.stop()
        self.cancel_pending = False
        if phase != "materialReview":
            self.release()
        self.phase, self.message = phase, message
        self.changed.emit()
        self.ended.emit()
