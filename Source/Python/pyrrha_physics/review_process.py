"""A single non-blocking, cancellable invocation of PyrrhaReviewWorker."""
import json
from pathlib import Path

from ._qt import QtCore

from .i18n import tr
from . import worker_path

ERRORS = (KeyError, IndexError, OSError, TypeError, ValueError, RuntimeError, OverflowError, AttributeError, RecursionError)


class ReadOnlyReview(QtCore.QObject):
    live = set()
    limit = 65536

    @property
    def invalid(self):
        return tr("无法完成检查，请核对缓存文件和版本。")

    @property
    def verifying(self):
        return tr("正在校验全部缓存帧…")

    def payload(self):
        return b""

    def validate(self, result):
        raise NotImplementedError()

    def describe(self, item):
        if item["phase"] == "verifying":
            return self.verifying
        raise ValueError("Unknown progress phase")

    progress = QtCore.Signal(str)
    finished = QtCore.Signal(str,object)

    def __init__(self,source):
        super().__init__()
        self.source = source
        self.active = False
        self.stopping = False
        self.cancelled = False
        self.error = ""
        self.final = None
        self.buffer = bytearray()
        self.process = QtCore.QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._end)
        self.process.errorOccurred.connect(self._error)
        self.timeout = QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.process.kill)
        self.temp = None

    def start(self):
        tool = worker_path().with_name("PyrrhaReviewWorker.exe")
        if self.temp is not None:
            raise RuntimeError(tr("请创建新的检查任务。"))
        if not tool.is_file():
            raise RuntimeError(tr("请安装与本模块配套的 PyrrhaReviewWorker。"))
        payload = self.payload()
        self.temp = QtCore.QTemporaryDir()
        if not self.temp.isValid():
            raise OSError(tr("无法创建独立的取消目录。"))
        self.marker = Path(self.temp.path())/"cancel"
        self.active = True
        self.live.add(self)
        self.process.setWorkingDirectory(str(tool.parent))
        self.process.start(str(tool),[self.mode,"--input",str(self.source.path),
                                      "--cancel-file",str(self.marker)])
        if self.active:
            if payload and self.process.write(payload)!=len(payload):
                self.error = tr("发送检查参数失败。")
                self.process.kill()
            self.process.closeWriteChannel()

    def cancel(self):
        if self.active and not self.stopping:
            self.stopping = True
            try:
                self.marker.touch()
            except OSError:
                self.process.kill()
            self.timeout.start(1800)

    def _error(self,code):
        if code==QtCore.QProcess.FailedToStart:
            self.error = tr("无法启动检查，请检查工具安装。")
            self._end(-1,QtCore.QProcess.CrashExit)

    def _read(self):
        # Large previews arrive in many pipe fragments. Search only the new
        # bytes, without copying an accumulated JSON line on every signal.
        start = len(self.buffer)
        self.buffer.extend(bytes(self.process.readAllStandardOutput()))
        try:
            while True:
                end = self.buffer.find(b"\n", start)
                if end < 0:
                    break
                line = self.buffer[:end]
                del self.buffer[:end+1]
                start = 0
                if self.final is not None or len(line)>self.limit:
                    raise ValueError()
                item = json.loads(line)
                phase = item["phase"]
                if phase in ("complete","failed","cancelled"):
                    self.final = item
                else:
                    self.progress.emit(self.describe(item))
            if len(self.buffer)>self.limit:
                raise ValueError()
        except ERRORS:
            self.error = tr("复核工具返回了无法识别的数据。")
            self.process.kill()

    def _end(self,code,status):
        if not self.active:
            return
        self._read()
        self.active = False
        self.timeout.stop()
        self.temp.remove()
        self.live.discard(self)
        result = self.final or {}
        if self.stopping or (code==2 and result.get("phase")=="cancelled"):
            self.cancelled = True
            self.finished.emit(tr("已取消检查。"),None)
            return
        if not self.error:
            try:
                if code or status!=QtCore.QProcess.NormalExit or self.buffer.strip():
                    detail = str(result.get("message",""))[:280]
                    raise RuntimeError(self.invalid+" "+detail)
                self.validate(result)
                self.source.verify()
            except ERRORS as exc:
                self.error = str(exc) or tr("无法读取检查结果。")
        self.finished.emit(self.error,None if self.error else result)
