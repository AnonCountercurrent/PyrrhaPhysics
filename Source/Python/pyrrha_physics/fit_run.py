"""Asynchronous single-frame fits pinned to an inspected direct receiver."""
from hashlib import sha256
import json
import math
from uuid import uuid4

from maya import cmds
from PySide2 import QtCore

from . import baking, pose_fit, worker_path
from .i18n import StatusText, tr


def executable():
    path = worker_path().with_name("PyrrhaFitWorker.exe")
    if not path.is_file():
        raise RuntimeError(tr("请先安装配套拟合程序 PyrrhaFitWorker.exe。"))
    return path


def options(info, frame, clearance=1., budget=80., maximum=5., locked=(), refine=False):
    if info["receiver"]["kind"] != "mesh":
        raise ValueError(tr("只支持同源的独立三角低模，回绑网格请先换为独立低模。"))
    if type(frame) is not int or frame not in info["frames"]:
        raise ValueError(tr("请选择已采集的整数帧。"))
    for value, limit in ((clearance, 1000), (budget, 10000), (maximum, 10000)):
        if type(value) not in (int, float) or not 0 < value <= limit or not math.isfinite(value):
            raise ValueError(tr("请核对间隙、位移预算和误差上限。"))
    n = info["receiver"]["vertices"]
    ids = list(locked)
    if any(type(i) is not int or not 0 <= i < n for i in ids) or ids != sorted(set(ids)):
        raise ValueError(tr("锁定点必须来自当前接收低模，按索引递增且不重复。"))
    if type(refine) is not bool:
        raise ValueError(tr("精细拟合选项无效。"))
    request = dict(schemaVersion=1, frame=frame, clearanceMm=clearance,
                   budgetMm=budget, maximumP95Mm=maximum, locked=ids)
    if refine:
        request.update(schemaVersion=2, refinement="bind-area")
    return request


class Fitting(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.bake = parent.bake
        self.process = self.request = self.snapshot = None
        self.params = self.proof = self.result = self.receipt = None
        self.folder = None
        self.phase = "idle"
        self.message = self.target = ""
        self.completed = self.total = 0
        self.cancel_pending = False

    @property
    def active(self):
        return self.process is not None

    @property
    def directory(self):
        if self.folder and self.folder.is_dir():
            return self.folder
        return self.snapshot.parent if self.snapshot else None

    def current(self):
        bake = self.bake
        return bool(self.request and self.request is bake.request and self.review == bake.review
                    and self.snapshot == bake.snapshot and bake.ready()
                    and self.expected == bake.report["snapshotSha256"])

    def ready(self):
        return bool(self.phase == "fitted" and self.result and self.result["accepted"]
                    and not self.parent().active and self.current())

    def begin(self, settings):
        bake = self.bake
        if self.active or not bake.ready():
            raise RuntimeError(tr("请先在输出页采集并检查独立低模。"))
        params = options(bake.request.capture.info, **settings)
        program = executable()
        expected = baking.digest(bake.report["snapshotSha256"])
        if baking.checksum(bake.snapshot.with_suffix(".sha256")) != expected:
            raise ValueError(tr("快照校验信息有变，请重新采集。"))
        self.request = bake.request
        self.target = self.request.node
        self.snapshot, self.review, self.expected = bake.snapshot, bake.review, expected
        self.params, self.program = params, program
        self.proof = self.result = self.receipt = None
        self.token = uuid4().hex
        self.folder = self.request.project / "data" / "pyrrha" / "fits" / self.token
        self.total, self.completed = 8, 0
        self.cancel_pending = False
        self._start(False)

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        self.cancel_pending = True
        try:
            (self.snapshot.parent / ("cancel-fit-" + self.token + ".request")).touch()
        except OSError as exc:
            self.message = tr("取消标记写入失败，将忽略进程结果 · ") + str(exc)
        self.changed.emit()

    def _start(self, replay):
        self.replay = replay
        self.phase = "refitting" if replay else "checking"
        self.message = StatusText("第 {} 帧", self.params["frame"])
        self._phases = ["checking", "targets", "fitting", "comparing" if replay else "publishing"]
        self._buffer, self._reply, self._error = bytearray(), None, ""
        args = ["verify" if replay else "fit", "--input", str(self.snapshot),
                "--expect", self.expected, "--id", self.token]
        if replay:
            args.extend(["--manifest", self.receipt["manifestSha256"]])
        process = self.process = QtCore.QProcess(self)
        process.setWorkingDirectory(str(self.program.parent))
        process.readyReadStandardOutput.connect(self._read)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._process_error)
        process.start(str(self.program), args)
        if not replay:
            process.write(json.dumps(self.params).encode("ascii"))
        process.closeWriteChannel()

    def _process_error(self, code):
        if self.process is not None and code == QtCore.QProcess.FailedToStart:
            self._end("failed", self.process.errorString())

    def _read(self):
        if self.process is None:
            return
        self._buffer.extend(bytes(self.process.readAllStandardOutput()))
        end = self._buffer.rfind(b"\n")
        if end < 0:
            return
        lines = self._buffer[:end].splitlines()
        del self._buffer[:end+1]
        try:
            for line in lines:
                record = json.loads(line)
                phase = record["phase"]
                if self._reply is not None:
                    raise ValueError(tr("拟合程序返回了多份结果。"))
                if phase in ("complete", "failed", "cancelled"):
                    self._reply = record
                    continue
                if not self._phases or self._phases.pop(0) != phase:
                    raise ValueError(tr("无法确认拟合计算阶段。"))
                self.phase = "refitting" if self.replay and phase != "comparing" else phase
                self.completed = (8 if self.replay else 4) - len(self._phases) - 1
            self.changed.emit()
        except (KeyError, TypeError, ValueError) as exc:
            self._error = str(exc)

    def _finished(self, code, status):
        if self.process is None:
            return
        try:
            self._read()
            if self.cancel_pending:
                self._end("cancelled", StatusText("已取消，不使用本次结果。"))
                return
            if self._error or self._buffer:
                raise ValueError(self._error or tr("拟合程序意外停止。"))
            result = self._reply or {}
            if status == QtCore.QProcess.NormalExit:
                if code == 2 and result.get("phase") == "cancelled":
                    self._end("cancelled")
                    return
                if code == 0 and result.get("phase") == "complete":
                    self._accept(result)
                    return
            detail = bytes(self.process.readAllStandardError()).decode("utf-8", "replace").strip()
            self._end("failed", result.get("message") or detail or tr("拟合程序异常退出。"))
        except (KeyError, TypeError, ValueError, RuntimeError, OSError) as exc:
            self._end("failed", str(exc))

    def _accept(self, reply):
        if not self.current():
            raise RuntimeError(tr("工程、场景或输入已改变，请重新采集。"))
        if (self._phases or reply["id"] != self.token or reply["snapshotSha256"] != self.expected
                or reply["frame"] != self.params["frame"] or type(reply["accepted"]) is not bool
                or reply["verified"] is not self.replay):
            raise ValueError(tr("拟合返回的帧、快照或任务不一致。"))
        baking.digest(reply["manifestSha256"])
        if not self.replay:
            self.receipt = reply
            self.completed = 4
            self.process.deleteLater()
            self._start(True)
            self.changed.emit()
            return
        if reply != dict(self.receipt, verified=True):
            raise ValueError(tr("重算结果与拟合回执不一致。"))
        self.result = self._manifest()
        self.completed = self.total
        if self.result["accepted"]:
            self._end("fitted", StatusText("请查看局部误差并核对当前网格。"))
        else:
            self._end("rejected", StatusText("拟合超出误差上限，未生成可安装点列。"))

    def _manifest(self):
        path = self.folder / "fit.json"
        stamp = self.receipt["manifestSha256"]
        if path.stat().st_size > 128 << 20 or baking.checksum(path.with_suffix(".sha256")) != stamp:
            raise ValueError(tr("拟合清单校验文件有变。"))
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != stamp:
            raise ValueError(tr("拟合清单与回执不一致。"))
        doc = json.loads(raw)
        info = self.request.capture.info
        if (doc["format"] != "pyrrha.poseFit" or doc["version"] != 1 or doc["id"] != self.token
                or doc["snapshotId"] != self.snapshot.parent.name or doc["snapshotSha256"] != self.expected
                or doc["request"] != self.params or doc["accepted"] is not self.receipt["accepted"]
                or doc["source"] != info["source"] or doc["receiver"] != info["receiver"]
                or (doc["arrays"] is not None) != doc["accepted"]):
            raise ValueError(tr("拟合清单与已检查的输入不一致。"))
        return doc

    def _arguments(self, token):
        if not self.ready() or token != self.token:
            raise RuntimeError(tr("本次拟合已过期或未通过，请核对输入。"))
        if cmds.currentTime(query=True) != self.params["frame"]:
            raise RuntimeError(tr("请先跳到拟合姿势帧。"))
        if self.result != self._manifest():
            raise ValueError(tr("拟合报告已改变，请重新计算。"))
        return self.target, self.request.shape, self.token, self.receipt["manifestSha256"]

    def inspect(self, token):
        self.proof = None
        self.proof = pose_fit.inspect(*self._arguments(token))
        return self.proof

    def install(self, token):
        if not self.proof or self.proof["id"] != token:
            raise RuntimeError(tr("请先核对当前网格。"))
        args = self._arguments(token)
        self.proof = None
        result = pose_fit.install(*args)
        self.bake.review = None
        self.request.close()
        self.phase = "installed"
        self.message = StatusText("已安装 {}，请重新采集并检查后再烘焙。", result["deformer"])
        return result

    def _end(self, phase, message=""):
        self.process.deleteLater()
        self.process = None
        self.cancel_pending = False
        self.phase, self.message = phase, message
        self.changed.emit()
        self.ended.emit()
