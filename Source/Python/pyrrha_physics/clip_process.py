"""Run one motion operation without waiting on the Maya thread."""
import json

from ._qt import QtCore

from .atlas_meta import require
from .i18n import tr


def _number(value):
    raise ValueError(tr("后台程序返回无效数值 {}").format(value))


def _object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), tr("后台回执含重复字段。"))
    return result


class Operation(QtCore.QProcess):
    """Decode bounded newline JSON. Only normal exit commits a reply."""
    def __init__(self, owner, timeline):
        super().__init__(owner)
        self.timeline = timeline
        self.buffer = bytearray()
        self.reply = None
        self.problem = ""
        self.stderr = b""
        self.done = False
        self.readyReadStandardOutput.connect(self.read_lines)
        self.readyReadStandardError.connect(self.read_errors)
        self.finished.connect(self.finish)
        self.errorOccurred.connect(self.failed)

    def launch(self, program, args, body=None):
        self.setWorkingDirectory(str(program.parent))
        self.start(str(program), args)
        if body is not None and not self.done:
            self.write(body)
        if not self.done:
            self.closeWriteChannel()

    def read_errors(self):
        self.stderr = (self.stderr + bytes(self.readAllStandardError()))[-2048:]

    def read_lines(self):
        raw = bytes(self.readAllStandardOutput())
        if self.done or self.problem:
            return
        try:
            self.buffer.extend(raw)
            end = self.buffer.rfind(b"\n")
            if end >= 0:
                lines = self.buffer[:end].splitlines()
                del self.buffer[:end+1]
                for line in lines:
                    require(len(line) <= 32768 and self.reply is None, tr("片段回执过长或重复。"))
                    row = json.loads(line, object_pairs_hook=_object, parse_constant=_number)
                    phase = row["phase"]
                    if phase in ("failed", "cancelled"):
                        self.reply = row
                    elif self.timeline is None:
                        require(phase == "summary", tr("无法读取片段摘要。"))
                        self.reply = row
                    else:
                        self.timeline.feed(row)
                        if phase == "complete":
                            self.reply = row
                        else:
                            self.parent().progress(row, self.timeline)
            require(len(self.buffer) <= 32768, tr("片段回执过长。"))
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            self.problem = tr("无法核对片段进度 · {}").format(exc)

    def failed(self, error):
        if error == QtCore.QProcess.FailedToStart and not self.done:
            self.complete(self.errorString())

    def finish(self, code, status):
        if self.done:
            return
        self.read_lines()
        self.read_errors()
        if self.problem or self.buffer:
            self.complete(self.problem or tr("后台程序返回了不完整的记录。"))
            return
        if status == QtCore.QProcess.NormalExit and self.reply:
            if code == 2 and self.reply.get("phase") == "cancelled":
                self.complete("", True)
                return
            if code == 0 and self.reply.get("phase") == ("complete" if self.timeline else "summary"):
                self.complete("")
                return
        detail = (self.reply or {}).get("message")
        self.complete(str(detail or self.stderr.decode("utf8", "replace").strip() or tr("后台程序异常退出。")))

    def complete(self, problem, cancelled=False):
        self.done = True
        self.deleteLater()
        self.parent().finished(self, problem, cancelled)
