"""Collect a fitted preview, review it, then render and replay in fresh processes."""
import json
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om
from PySide2 import QtCore

from . import map_meta as meta
from .atlas_meta import current, plain, require, token
from .clip_process import Operation
from .clip_run import _find
from .watch import InputWatch
from .i18n import StatusText, tr


LABELS = dict(mapCapture="采集拟合预览", mapReading="读取贴图摘要", mapReview="请确认贴图",
              mapVerified="连续贴图已复核", validating="核对贴图输入", mapping="建立材料对应",
              rasterizing="检查 UV", inspectingMotion="检查逐帧风险", renderingMotion="烘焙连续贴图",
              checkingMotion="重算并比对像素", checkingFit="重算拟合片段", checkingFiles="复查贴图文件",
              publishingMotion="写入贴图包", verifiedMotion="核对贴图回执")


class MapTask(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.clip = parent.clip
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.watch = InputWatch()
        self._clear()
        self._ids = [om.MSceneMessage.addCallback(event, self._leave)
                     for event in (om.MSceneMessage.kBeforeNew, om.MSceneMessage.kBeforeOpen)]
        self._ids.append(om.MEventMessage.addEventCallback("workspaceChanged", self._workspace))

    def _clear(self):
        self.watch.close()
        self.watch.changed = False
        self.project = self.directory = self.process = self._marker = self._capture = None
        self.proof = self.inspection = self.result = self.approval = self.ref = None
        self.clip_ref = self._origin = self._header = self._issued = self._verified = None
        self.phase, self.target, self.message = "idle", "", ""
        self.completed, self.total = 0, 1
        self.cancel_pending = self.stale = self.seam_padding = False

    @property
    def active(self):
        return self.process is not None or self.timer.isActive()

    def _workspace(self, *_):
        try:
            if self.project == current():
                return
        except (RuntimeError, OSError):
            pass
        self._leave()

    def _leave(self, *_):
        self.stale = True
        self.approval = self._verified = None
        if self.active:
            QtCore.QTimer.singleShot(0, self._interrupt)

    def _interrupt(self):
        if self.stale and self.active:
            self.cancel()

    def release(self):
        require(not self.active, tr("请先停止当前贴图任务。"))
        self.watch.close()
        self.approval = None
        if self.phase == "mapReview":
            self.phase, self.message = "idle", StatusText("已释放上次检查，请重新采集预览。")

    def _reset(self, project):
        require(not self.active and project == current(), tr("请在同一工程中完成当前任务。"))
        executable = meta.program()
        digest = meta.signature(executable)
        self._clear()
        self.project, self.program, self.digest = project, executable, digest

    def _fresh(self):
        require(not self.stale and self.project == current(), tr("工程或场景已切换，请重试。"))
        require(meta.program() == self.program and meta.signature(self.program) == self.digest,
                tr("烘焙程序有变，请重新检查。"))
        if self.clip_ref:
            require(self.clip_ref == self.clip.ref and self.clip.verified() and not self.watch.changed,
                    tr("片段或场景输入有改动，请重新检查。"))

    def inspect(self, preview, seam_padding=False):
        require(type(seam_padding) is bool, tr("请选择有效的切缝补样方式。"))
        require(self.clip.verified(), tr("请先复核并通过当前工程的连续片段。"))
        ref, doc = self.clip.ref, self.clip.result
        ref.check()
        cloth = _find(doc["source"]["clothId"], "pyrCloth", tr("衣件"))
        target = _find(doc["receiver"]["shapeId"], "mesh", tr("低模"))
        require(type(preview) is str and preview and cmds.objExists(preview), tr("请选择已创建的独立预览。"))
        self._reset(ref.project)
        self.seam_padding = seam_padding
        key = uuid4().hex
        self.clip_ref = ref
        self.target, self.phase = preview, "mapCapture"
        raw = cmds.pyrCaptureFitClip(begin=key, cloth=cloth, target=target, preview=preview,
                                     clipId=ref.id, manifestHash=ref.stamp)
        self._capture = key
        try:
            info = json.loads(raw)
            req, data = doc["request"], info["capture"]
            first, last = req["firstFrame"], req["lastFrame"]
            self.total = 1+(last-first)*doc["substeps"]
            require(info["id"] == ref.id and info["manifestSha256"] == ref.stamp
                    and info["job"] == doc["source"]["jobId"] and info["snapshot"] == doc["snapshotId"]
                    and info["firstFrame"] == first and info["lastFrame"] == last
                    and info["substeps"] == doc["substeps"] and info["checkMidpoints"] is True
                    and info["total"] == self.total and info["completed"] == 0 and data["id"] == key
                    and data["snapshotSha256"] == doc["snapshotSha256"]
                    and all(data[k] == doc["receiver"][k] for k in ("vertices", "triangles", "uvSet")),
                    tr("采集目标或采样区间不匹配。"))
            self._begin = info
            self._first, self._count = first, last-first+1
            self.target = data["preview"]
            self.timer.start(1)
        except Exception:
            self._abort()
            raise

    def _abort(self):
        self.timer.stop()
        if self._capture:
            try:
                cmds.pyrCaptureFitClip(abort=self._capture)
            except RuntimeError:
                pass
            self._capture = None

    def _tick(self):
        try:
            require(not self.stale and self.project == current(), tr("场景或工程已切换。"))
            if self.completed < self.total:
                value = cmds.pyrCaptureFitClip(sample=self._capture)
                require(value == self.completed+1, tr("采集进度不连续。"))
                self.completed = value
                self.message = StatusText("第 {} 帧", self._first+(value-1)/self._begin["substeps"])
                self.changed.emit()
                return
            self._fresh()
            result = json.loads(cmds.pyrCaptureFitClip(finish=self._capture))
            self._capture = None
            self.timer.stop()
            start = dict(self._begin, completed=self.total)
            capture, previous = result["capture"], start.pop("capture")
            require(all(result[k] == v for k, v in start.items())
                    and all(capture[k] == v for k, v in previous.items())
                    and result["sceneChecked"] is True and result["integerFrames"] == self._count
                    and result["midpoints"]["samples"] == (self.total-1)*result["targets"]
                    and 0 <= capture["maxErrorMm"] <= .001
                    and self._first <= capture["worstFrame"] < self._first+self._count, tr("现场采集不完整。"))
            self.proof = result
            self._origin = capture["id"], token(capture["sha256"])
            self.directory = meta.receiver(self.project, *self._origin)
            doc = self.clip.result
            self.watch.reset(dict(Input=capture["preview"], Reader=capture["reader"],
                                  Template=_find(doc["receiver"]["shapeId"], "mesh", tr("低模")),
                                  Source=_find(doc["source"]["shapeId"], "mesh", tr("高模")),
                                  Cloth=_find(doc["source"]["clothId"], "pyrCloth", tr("衣件"))))
            self._run("inspect")
        except Exception as exc:
            self._end("failed", str(exc))

    def _matches(self, report):
        doc, capture = self.clip.result, self.proof["capture"]
        return (("seamPadding" in report) == self.seam_padding
                and report["clipId"] == self.clip_ref.id and report["clipSha256"] == self.clip_ref.stamp
                and (report["receiverId"], report["receiverSha256"]) == self._origin
                and all(report[k] == doc[k] for k in ("source", "fps", "substeps", "snapshotId",
                                                       "snapshotSha256"))
                and report["template"] == doc["receiver"] and report["firstFrame"] == self._first
                and report["count"] == self._count and report["readerId"] == capture["readerId"]
                and report["previewId"] == capture["previewId"])

    def reviewed(self):
        return bool(self.approval and self.inspection and not self.parent().active
                    and not self.watch.changed and not self.stale and self.clip_ref == self.clip.ref
                    and self.clip.verified() and self.project == current())

    def ready(self):
        return bool(self._verified and self.ref == self._verified and self.result
                    and not self.parent().active and not self.stale and self.project == current()
                    and self.result["id"] == self.ref.id and self.result["batchSha256"] == self.ref.stamp)

    def render(self, approval):
        require(approval and approval == self.approval, tr("请先确认本次检查结果。"))
        self.approval = None
        try:
            self._fresh()
            data = self.proof["capture"]
            _find(data["previewId"], "mesh", tr("拟合预览"))
            _find(data["readerId"], "pyrFitClip", tr("片段读取节点"))
            report = self.inspection["report"]
            require(self.inspection == self._header and self._matches(report), tr("审核结果已改变。"))
            meta.sources(self.project, report)
            self._key = uuid4().hex
            self._run("render")
        except Exception as exc:
            self.watch.close()
            self.phase, self.message = "failed", str(exc)
            self.changed.emit()
            raise

    def verify(self, ref):
        require(isinstance(ref, meta.Ref), tr("请选择当前工程的连续贴图。"))
        ref.check()
        self._reset(ref.project)
        self.ref, self.directory, self.target = ref, ref.folder, ref.id[:8]
        self.phase = "mapReading"
        self.process = Operation(self, None)
        self.process.launch(self.program, meta.inspect_args(ref))

    def _run(self, mode):
        nonce = uuid4().hex
        key, stamp = self._origin
        args = [mode+"-motion", "--project", str(self.project), "--receiver", key, "--expect", stamp]
        if mode == "verify":
            self.ref.check()
            args.extend(["--id", self.ref.id, "--batch", self.ref.stamp])
        if mode == "render":
            args.extend(["--id", self._key, "--review", self._header["reviewSha256"]])
        if mode != "verify" and self.seam_padding:
            args.append("--seam-padding")
        self._marker = meta.receiver(self.project, key, stamp) / ("cancel-" + nonce + ".request")
        self.phase, self.message = "validating", ""
        self.completed, self.total = 0, self._count
        self.process = Operation(self, meta.Timeline(mode, self._first, self._count))
        self.process.launch(self.program, args+["--request", nonce])

    def progress(self, row, timeline):
        if self.cancel_pending:
            return
        self.phase = row["phase"]
        self.completed = row["completed"]
        self.message = StatusText("第 {} 帧", row["frame"]) if row["total"] else ""
        self.changed.emit()

    def finished(self, process, problem, cancelled):
        if self.process is not process:
            return
        self.process = self._marker = None
        if self.cancel_pending or cancelled:
            self._end("cancelled", StatusText("已停止，未授予复核结果。已写完的贴图包可以重新复核。"))
            return
        try:
            if problem:
                raise RuntimeError(problem)
            self._fresh()
            reply = process.reply
            if process.timeline is None:
                self.ref.check()
                meta.check_summary(reply, self.ref)
                report = reply["report"]
                self._first, self._count = report["firstFrame"], report["count"]
                self._origin = report["receiverId"], report["receiverSha256"]
                self.seam_padding = "seamPadding" in report
                self._header = reply
                self._run("verify")
            elif process.timeline.mode == "inspect":
                meta.report_check(reply["report"])
                meta.sources(self.project, reply["report"])
                require(self._matches(reply["report"]), tr("回执来源与拟合预览不一致。"))
                self.inspection = reply
                self._header = json.loads(json.dumps(reply, allow_nan=False))
                self.approval = uuid4().hex
                self.completed = self.total
                self._end("mapReview", StatusText("请检查实际风险和文件大小，再确认整组烘焙。"))
                return
            else:
                require(reply["report"] == self._header["report"] and
                        reply["reviewSha256"] == self._header["reviewSha256"], tr("贴图结果与检查内容不符。"))
                meta.sources(self.project, reply["report"])
                if process.timeline.mode == "render":
                    require(reply["id"] == self._key, tr("贴图输出编号不一致。"))
                    self.ref = meta.Ref(self.project, self._key, reply["batchSha256"])
                    self._issued, self.directory = reply, self.ref.folder
                    self._run("verify")
                else:
                    self.ref.check()
                    require(reply["id"] == self.ref.id and reply["batchSha256"] == self.ref.stamp and
                            (not self._issued or dict(self._issued, verified=True) == reply),
                            tr("贴图复算结果与原件有差异。"))
                    self.result, self._verified = reply, self.ref
                    self.completed = self.total
                    self._end("mapVerified", StatusText("已复核 {} 帧 · {}", self.total, self.ref.id[:8]))
                    return
            self.changed.emit()
        except Exception as exc:
            self._end("failed", str(exc))

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        if self.timer.isActive():
            self._end("cancelled", StatusText("已停止采集拟合预览。"))
            return
        self.cancel_pending = True
        self.message = StatusText("等待后台程序停止。")
        if self._marker:
            try:
                plain(self.project, self._marker.parent)
                with self._marker.open("xb"):
                    pass
            except (OSError, RuntimeError, ValueError) as exc:
                self.message = tr("取消标记写入失败，将忽略结果 · ") + str(exc)
        self.changed.emit()

    def _end(self, phase, message):
        self._abort()
        if phase != "mapReview":
            self.approval = None
            self.watch.close()
        self.phase, self.message, self.cancel_pending = phase, message, False
        self.changed.emit()
        self.ended.emit()
