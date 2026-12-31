"""Non-blocking Maya capture, pose inspection and confirmed batch publication."""
import json
from pathlib import Path
from uuid import uuid4

from maya import cmds
from PySide2 import QtCore

from . import poses, scene, worker_path, wrap_scene
from .delivery import owner
from .environment import identity
from .locate import handle, node_name
from .watch import InputWatch
from .i18n import StatusText, tr


def executable():
    path = worker_path().with_name("PyrrhaBakeWorker.exe")
    if not path.is_file():
        raise RuntimeError(tr("请先安装配套烘焙程序 PyrrhaBakeWorker.exe。"))
    return str(path)


def checksum(path):
    if path.stat().st_size != 65:
        raise ValueError(tr("校验文件不完整。"))
    return path.read_text(encoding="ascii").strip()


def digest(value):
    if (not isinstance(value, str) or len(value) != 64 or
            set(value).difference("0123456789abcdef")):
        raise ValueError(tr("烘焙程序返回的指纹无效。"))
    return value


class Request:
    def __init__(self, node, frames, **settings):
        self.capture = poses.Capture(node, frames, **settings)
        self.node = node
        self.cloth = owner(node)
        if not self.cloth or self.cloth != scene.current():
            raise RuntimeError(tr("请选择当前衣件或它的回绑目标。"))
        self.project = scene.project().resolve()
        self.cache = scene.cache_for(self.cloth)
        self.ref = handle(node)
        self.source = wrap_scene.display(self.cache)
        if node != self.cloth:
            raw = settings.get("receive_input", False)
            self.shape = wrap_scene.source(node, "inMesh" if raw else "resultShape")
            if not raw and cmds.getAttr(node + ".contactMode") == 0:
                raise RuntimeError(tr("请先在回绑页检查间隔，或选择回绑前的蒙皮。"))
        else:
            target = settings.get("target")
            if not target or not cmds.objExists(target):
                raise RuntimeError(tr("请选择一张独立的低模网格。"))
            if cmds.nodeType(target) == "mesh":
                names = cmds.ls(target, long=True)
            else:
                names = cmds.listRelatives(target, shapes=True, noIntermediate=True,
                                           type="mesh", fullPath=True)
            self.shape = names[0] if names and len(names) == 1 else None
        if not self.source or not self.shape:
            raise RuntimeError(tr("请核对高模缓存与目标网格的连接。"))
        self.watch = InputWatch()

    def begin(self):
        try:
            if not self.same_scene() or scene.current() != self.cloth:
                raise RuntimeError(tr("衣件已改变，请重新选择。"))
            info = self.capture.begin()
            if (info["receiver"]["shapeId"] != identity(self.shape)
                    or info["source"]["shapeId"] != identity(self.source)):
                raise RuntimeError(tr("实际采集对象已改变，请重新选择。"))
            self.watch.reset(dict(Input=self.shape, Driver=self.source, Cloth=self.cloth,
                                  Target=self.node, Mounted=self.cache))
            return info
        except Exception:
            self.close()
            raise

    def same_scene(self):
        return (node_name(self.ref) == self.node and self.project == scene.project().resolve())

    def current(self):
        if (not self.watch.ids or self.watch.changed or not self.same_scene()
                or scene.current() != self.cloth or owner(self.node) != self.cloth):
            return False
        src = self.capture.info["source"]
        path = self.project / "cache" / "pyrrha" / src["jobId"] / "result.json"
        return (identity(self.shape) == self.capture.info["receiver"]["shapeId"]
                and identity(self.source) == src["shapeId"] and identity(self.cache) == src["cacheId"]
                and cmds.getAttr(self.cache + ".enabled")
                and path == self.project / cmds.getAttr(self.cache + ".manifestPath"))

    def close(self):
        self.watch.close()
        self.capture.cancel()


class Baking(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.process = self.request = self.snapshot = None
        self.report = self.review = self.batch = self.output = None
        self.frame = None
        self.phase = "idle"
        self.message = self.target = ""
        self.completed = self.total = 0
        self.cancel_pending = False

    @property
    def active(self):
        return self.timer.isActive() or self.process is not None

    @property
    def directory(self):
        return self.output or (self.snapshot.parent if self.snapshot else None)

    def ready(self):
        return bool(self.review and not self.active and not self.output and self.request.current())

    def begin(self, request):
        if self.active:
            raise RuntimeError(tr("已有烘焙任务。"))
        executable()
        info = request.begin()
        if self.request:
            self.request.close()
        self.request = request
        self.report = self.review = self.batch = self.output = self.snapshot = None
        self.target = request.node
        self.total = len(info["frames"])
        self.completed = 0
        self.frame = None
        self.phase = "capture"
        self.message = ""
        self.cancel_pending = False
        self.timer.start(1)

    def confirm(self, review):
        if not self.ready() or review != self.review:
            raise RuntimeError(tr("衣件、动画或审核信息有变，请重新采集并检查。"))
        if checksum(self.snapshot.with_suffix(".sha256")) != self.report["snapshotSha256"]:
            raise RuntimeError(tr("姿势快照已改变，请重新采集。"))
        self._start("render", ["--expect", self.report["snapshotSha256"], "--review", review])

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        if self.phase == "capture":
            self._end("cancelled")
            return
        try:
            (self.snapshot.parent / ("cancel-" + self.token + ".request")).touch(exist_ok=False)
            self.cancel_pending = True
        except OSError as exc:
            self.message = tr("写入取消请求失败 · ") + str(exc)
        self.changed.emit()

    def _tick(self):
        try:
            job = self.request.capture
            if self.completed < self.total:
                self.frame = job.info["frames"][self.completed]
                self.completed = job.step()
                self.message = StatusText("第 {} 帧", self.frame)
                self.changed.emit()
                return
            path = job.finish()
            parent = self.request.project / "data" / "pyrrha" / "bakes" / job.token
            if path.name != "snapshot.json" or not path.parent.samefile(parent):
                raise RuntimeError(tr("工程已切换，请重新采集。"))
            self.snapshot = path
            self._start("inspect", [])
            self.changed.emit()
        except Exception as exc:
            self._end("failed", str(exc))

    def _start(self, operation, args):
        program = executable()
        self.timer.stop()
        self.operation = operation
        self.phase = "validating"
        self.completed = 0
        self.message = ""
        self.frame = None
        self.token = uuid4().hex
        self._buffer = bytearray()
        self._reply = None
        self._error = ""
        self.process = QtCore.QProcess(self)
        self.process.setWorkingDirectory(str(Path(program).parent))
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.process.start(program, [operation, "--input", str(self.snapshot)]
                           + args + ["--request", self.token])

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
                    raise ValueError(tr("烘焙程序返回了多份结果。"))
                if phase in ("complete", "failed", "cancelled"):
                    self._reply = record
                    continue
                if phase not in ("validating", "mapping", "rasterizing", "inspecting",
                                 "rendering", "verifying", "publishing"):
                    raise ValueError(tr("未知的烘焙阶段。"))
                self.phase = phase
                self.completed = max(0, min(self.total, int(record["completed"])))
                if phase in ("inspecting", "rendering", "verifying"):
                    self.frame = int(record["frame"])
                    self.message = StatusText("第 {} 帧", self.frame)
                else:
                    self.message = ""
                    self.frame = None
            self.changed.emit()
        except (KeyError, TypeError, ValueError) as exc:
            self._error = str(exc)

    def _process_error(self, code):
        if self.process is not None and code == QtCore.QProcess.FailedToStart:
            self._end("failed", self.process.errorString())

    def _accept(self, result):
        report = result["report"]
        review = digest(result["reviewSha256"])
        info = self.request.capture.info
        if (report["capture"] != info or report["snapshotSha256"] != checksum(self.snapshot.with_suffix(".sha256"))
                or [p["frame"] for p in report["samples"]] != info["frames"]):
            raise ValueError(tr("烘焙程序返回了其他姿势或目标。"))
        if self.operation == "inspect":
            self.review = review
            self.report = report
            self._end("reviewed", StatusText("请核对低模和各帧风险后再烘焙。"))
            return
        folder = self.snapshot.parent / "textures"
        batch = digest(result["batchSha256"])
        if (review != self.review or report != self.report or checksum(folder / "batch.sha256") != batch
                or not (folder / "batch.json").is_file()):
            raise ValueError(tr("交付的贴图与已检查快照不一致。"))
        self.output = folder
        self.batch = batch
        self._end("baked", StatusText("已核对 {} 组姿势贴图", self.total))

    def _finished(self, code, status):
        if self.process is None:
            return
        try:
            self._read()
            if self._error or self._buffer:
                raise ValueError(self._error or tr("烘焙程序意外停止。"))
            result = self._reply or {}
            if status == QtCore.QProcess.NormalExit:
                if code == 2 and result.get("phase") == "cancelled":
                    self._end("cancelled")
                    return
                if code == 0 and result.get("phase") == "complete":
                    self._accept(result)
                    return
            detail = bytes(self.process.readAllStandardError()).decode("utf-8", "replace").strip()
            self._end("failed", result.get("message") or detail or tr("烘焙程序异常退出"))
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
            self._end("failed", str(exc))

    def _end(self, phase, message=""):
        self.timer.stop()
        if self.process is not None:
            self.process.deleteLater()
            self.process = None
        if phase in ("reviewed", "baked"):
            self.completed = self.total
            self.frame = None
        if phase == "failed" and self.frame is not None:
            message = tr("第 {} 帧 · {}").format(self.frame, message)
        if phase == "failed":
            self.review = None
        if not self.review or self.output:
            try:
                self.request.close()
            except RuntimeError as exc:
                phase, message = "failed", str(exc)
        self.phase, self.message = phase, message
        self.cancel_pending = False
        self.changed.emit()
        self.ended.emit()
