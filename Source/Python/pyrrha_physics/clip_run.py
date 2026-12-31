"""Background fit and replay, then separate scene review and approval."""
import json
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om
from PySide2 import QtCore

from . import clip_meta as meta, fit_run
from .atlas_meta import current, require, token
from .clip_process import Operation
from .environment import identity
from .i18n import StatusText, tr


LABELS = dict(clipChecking="核对快照", clipTargets="读取碰撞目标", clipFitting="连续拟合",
              clipPublishing="写入片段", clipReading="读取片段摘要", clipReplay="独立重算",
              clipComparing="比对片段", clipVerified="片段已复核", clipRejected="片段超限",
              clipAuditing="核对场景", clipReviewed="请确认预览", clipPreview="已创建独立预览")


def _find(key, kind, label):
    nodes = cmds.ls(key, long=True, type=kind) or []
    require(len(nodes) == 1 and identity(nodes[0]) == key, tr("当前场景找不到唯一的{} · {}").format(label, key))
    return nodes[0]


class ClipTask(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.bake = parent.bake
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.process = self.directory = self.ref = self.project = None
        self.result = self.proof = self.preview = self.request = self.submission = None
        self.token = self.approval = self._audit = self._verified_ref = None
        self.phase, self.target, self.message = "idle", "", ""
        self.completed = self.total = 0
        self.cancel_pending = self.stale = False
        self._ids = [om.MSceneMessage.addCallback(event, self._leave)
                     for event in (om.MSceneMessage.kBeforeNew, om.MSceneMessage.kBeforeOpen)]
        self._ids.append(om.MEventMessage.addEventCallback("workspaceChanged", self._workspace))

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
        self.proof = self.approval = None
        if self._audit and not self.active:
            QtCore.QTimer.singleShot(0, self._release_stale)

    def _release_stale(self):
        if self.stale and self._audit and not self.active:
            self.release()

    def _current(self):
        return (not self.stale and self.project == current() and
                (not self.request or (self.request is self.bake.request and self.bake.ready()
                 and self.review == self.bake.review and self.snapshot == self.bake.snapshot
                 and self.expected == self.bake.report["snapshotSha256"])))

    def _fresh(self):
        require(self._current(), tr("工程、场景或输入有变，请重新选择片段并复核。"))

    def _reset(self, project, key, program):
        require(not self.active, tr("已有连续任务。"))
        self.release()
        self.project, self.key, self.program = project, key, program
        self.directory = project / "data" / "pyrrha" / "fitClips" / key
        self._verified_ref = self.ref = self.result = self.preview = self.request = self.submission = None
        self._summary = self._receipt = self._marker = self.token = None
        self.completed, self.total = 0, 1
        self.target, self.message = key[:8], ""
        self.cancel_pending = self.stale = False

    def begin(self, settings):
        bake = self.bake
        require(bake.ready(), tr("请先采集并检查连续的独立低模姿势。"))
        info = bake.request.capture.info
        params = meta.options(info, **settings)
        expected = token(bake.report["snapshotSha256"])
        project = bake.request.project
        source = meta.snapshot(project, info["id"], expected)
        require(source == bake.snapshot, tr("请重新采集同一工程下的快照。"))
        body = json.dumps(params, allow_nan=False, separators=(",", ":")).encode("ascii")
        self._reset(project, uuid4().hex, fit_run.executable())
        self.request, self.target = bake.request, bake.request.node
        self.review, self.snapshot, self.expected = bake.review, source, expected
        self.submission = dict(params, locked=tuple(params["locked"]))
        self._params = meta.compact(params)
        self._compute(False, body)

    def verify(self, ref):
        require(isinstance(ref, meta.Ref), tr("请选择当前工程的连续片段。"))
        ref.check()
        self._reset(ref.project, ref.id, fit_run.executable())
        self.ref = ref
        self._read_summary()

    def _read_summary(self):
        self.phase, self.message = "clipReading", ""
        self._marker = None
        self.process = Operation(self, None)
        self.process.launch(self.program, meta.inspect_args(self.ref))

    def _compute(self, replay, body=None):
        params = self._params
        timeline = meta.Timeline(self.key, self.expected, params, replay)
        self.phase = "clipReplay" if replay else "clipChecking"
        self.message = StatusText("{} 至 {} 帧", timeline.first, timeline.last)
        self.completed, self.total = 0, timeline.total
        args = ["verify-clip" if replay else "fit-clip", "--input", str(self.snapshot),
                "--expect", self.expected, "--id", self.key]
        nonce = self.key
        if replay:
            nonce = uuid4().hex
            args.extend(["--manifest", self.ref.stamp, "--request", nonce])
        self._marker = self.snapshot.parent / ("cancel-fit-" + nonce + ".request")
        self.process = Operation(self, timeline)
        self.process.launch(self.program, args, body)

    def progress(self, row, timeline):
        if self.cancel_pending:
            return
        phase = row["phase"]
        self.phase = ("clipReplay" if timeline.replay and phase != "comparing"
                      else "clip" + phase.capitalize())
        self.completed = max(0, timeline.completed)
        if "frame" in row:
            self.message = StatusText("第 {} 帧", row["frame"])
            if timeline.rejected is not None:
                self.message += tr(" · 首次超限在第 {} 帧").format(timeline.rejected)
        self.changed.emit()

    def finished(self, process, problem, cancelled):
        if self.process is not process:
            return
        self.process = self._marker = None
        if self.cancel_pending or cancelled:
            self._end("cancelled", StatusText("已取消，已有文件保持不变。"))
            return
        try:
            if problem:
                raise RuntimeError(problem)
            self._fresh()
            if process.timeline is None:
                self._start_replay(process.reply)
            elif process.timeline.replay:
                self._verified(process.reply)
                return
            else:
                self._receipt = process.reply
                self.ref = meta.Ref(self.project, self.key, self._receipt["manifestSha256"])
                self.ref.check()
                self._read_summary()
            self.changed.emit()
        except (KeyError, ValueError, TypeError, RuntimeError, OSError, OverflowError) as exc:
            self._end("failed", str(exc))

    def _start_replay(self, summary):
        self.ref.check()
        path = meta.check_summary(summary, self.ref)
        if self.request:
            info = self.request.capture.info
            require(path == self.snapshot and self._params == summary["request"]
                    and self.expected == summary["snapshotSha256"]
                    and self._receipt == meta.receipt(summary, False)
                    and info["source"] == summary["source"] and info["receiver"] == summary["receiver"],
                    tr("拟合报告与已检查的采集或选项不同。"))
        self._params = summary["request"]
        self.snapshot, self.expected = path, summary["snapshotSha256"]
        self._summary = summary
        self._compute(True)

    def _verified(self, reply):
        self.ref.check()
        require(reply == meta.receipt(self._summary, True), tr("独立重算与片段摘要不符。"))
        self.completed = self.total
        self.result = self._summary
        if reply["accepted"]:
            self._verified_ref = meta.Ref(self.project, reply["id"], reply["manifestSha256"])
            self.token = uuid4().hex
            self._end("clipVerified", StatusText("请核对当前衣件、接收面与碰撞目标。"))
        else:
            self._end("clipRejected", StatusText("第 {} 帧首次超出误差上限，只有诊断信息。", reply["firstRejectedFrame"]))

    def ready(self):
        return bool(self.token and not self.parent().active and self.verified())

    def verified(self):
        """Verification survives consumption of the preview installation token."""
        return bool(self.ref and self.result and self.result["accepted"]
                    and self._verified_ref == self.ref and self.result["id"] == self.ref.id
                    and self.result["manifestSha256"] == self.ref.stamp and self._current())

    def reviewed(self):
        return bool(self.approval and self._audit and self.proof and self.ready())

    def audit(self, session):
        require(session == self.token and self.ready(), tr("请先复核同一片段。"))
        self.ref.check()
        doc = self.result
        cloth = _find(doc["source"]["clothId"], "pyrCloth", tr("衣件"))
        target = _find(doc["receiver"]["shapeId"], "mesh", tr("接收面"))
        self.release()
        uid = uuid4().hex
        raw = cmds.pyrCheckFitClip(begin=uid, cloth=cloth, target=target, clipId=self.ref.id,
                                   manifestHash=self.ref.stamp, midpoints=True)
        self._audit = uid
        try:
            info = json.loads(raw)
            req = doc["request"]
            n = 1 + (req["lastFrame"] - req["firstFrame"])*doc["substeps"]
            require(info["id"] == self.ref.id and info["manifestSha256"] == self.ref.stamp
                    and info["job"] == doc["source"]["jobId"] and info["snapshot"] == doc["snapshotId"]
                    and info["total"] == n and info["completed"] == 0 and info["checkMidpoints"] is True
                    and info["firstFrame"] == req["firstFrame"] and info["lastFrame"] == req["lastFrame"]
                    and info["substeps"] == doc["substeps"], tr("核对场景时片段信息不符。"))
            self._begin = info
            self.completed, self.total = 0, n
            self.target, self.phase, self.message = cloth, "clipAuditing", StatusText("核对采样点和中点")
            self.timer.start(1)
        except Exception:
            self.release()
            raise

    def _tick(self):
        try:
            self._fresh()
            if self.completed < self.total:
                count = cmds.pyrCheckFitClip(sample=self._audit)
                require(count == self.completed+1, tr("场景检测进度不连续。"))
                self.completed = count
                start, steps = self._begin["firstFrame"], self._begin["substeps"]
                self.message = StatusText("第 {} 帧", start + (count-1)/steps)
                self.changed.emit()
                return
            proof = json.loads(cmds.pyrCheckFitClip(review=self._audit))
            expected = dict(self._begin, completed=self.total)
            require(all(proof[k] == v for k, v in expected.items()) and proof["sceneChecked"] is True
                    and proof["integerFrames"] == proof["lastFrame"]-proof["firstFrame"]+1
                    and proof["midpoints"]["samples"] == (self.total-1)*proof["targets"],
                    tr("场景核对不完整，请重新检查。"))
            self.proof, self.approval = proof, uuid4().hex
            self._end("clipReviewed", StatusText("请检查报告，再确认创建独立预览。"))
        except Exception as exc:
            self._end("failed", str(exc))

    def install(self, approval):
        require(approval and approval == self.approval, tr("请先检查本次片段的实际场景。"))
        try:
            require(self.reviewed(), tr("工程或输入已变更，请重新复核。"))
            self.ref.check()
            audit, self._audit = self._audit, None
            try:
                cmds.undoInfo(openChunk=True, chunkName="Pyrrha motion preview")
                try:
                    raw = cmds.pyrPreviewFitClip(audit=audit)
                finally:
                    cmds.undoInfo(closeChunk=True)
            except Exception:
                self._audit = audit
                raise
            result = json.loads(raw)
            require(result["id"] == self.ref.id and result["manifestSha256"] == self.ref.stamp,
                    tr("已创建的预览与检查不符，请撤销并重新检查。"))
        except Exception as exc:
            self.release()
            self.phase, self.message = "failed", str(exc)
            self.changed.emit()
            raise
        self.approval = self.token = None
        self.preview = result
        self.phase, self.message = "clipPreview", tr("已创建 ") + result["transform"]
        return result

    def release(self):
        require(not self.active, tr("请先取消正在运行的任务。"))
        if self._audit:
            try:
                cmds.pyrCheckFitClip(abort=self._audit)
            except RuntimeError:
                pass
        self._audit = self.approval = self.proof = None
        if self.phase == "clipReviewed":
            self.phase, self.message = "clipVerified", StatusText("检查已释放，请重新核对场景。")

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        if self.timer.isActive():
            self._end("cancelled", StatusText("已停止核对，未创建预览。"))
            return
        self.cancel_pending = True
        self.message = StatusText("正在等待后台任务结束。")
        if self._marker:
            try:
                meta.plain(self.project, self._marker.parent)
                with self._marker.open("xb"):
                    pass
            except (OSError, ValueError, RuntimeError) as exc:
                self.message = tr("取消标记写入失败，将忽略进程结果 · ") + str(exc)
        self.changed.emit()

    def _end(self, phase, message):
        self.timer.stop()
        if phase != "clipReviewed":
            self.release()
        self.cancel_pending = False
        self.phase, self.message = phase, message
        self.changed.emit()
        self.ended.emit()
