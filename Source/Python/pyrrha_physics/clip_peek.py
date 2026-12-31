"""Read one selected motion summary off the UI thread, without granting approval."""
from PySide2 import QtCore

from . import clip_meta, fit_run
from .clip_process import Operation
from .i18n import tr


class Peek(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, parent, meta, executable):
        super().__init__(parent)
        self.meta, self.executable = meta, executable
        self.process = self.desired = self.current = self.summary = None
        self.error = ""
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._read)

    def select(self, ref):
        self.timer.stop()
        self.desired, self.summary, self.error = ref, None, ""
        if not self.process and ref:
            self.timer.start(120)

    def _read(self):
        ref = self.desired
        if ref is None:
            return
        try:
            ref.check()
            program = self.executable()
            self.current = ref
            self.process = Operation(self, None)
            self.process.launch(program, self.meta.inspect_args(ref))
        except (RuntimeError, OSError, ValueError) as exc:
            self.error = str(exc)
            self.changed.emit()

    def finished(self, process, problem, cancelled):
        self.process = None
        if self.current != self.desired:
            if self.desired is not None:
                self.timer.start(120)
            return
        try:
            if problem or cancelled:
                raise ValueError(problem or tr("读取已取消。"))
            self.current.check()
            self.meta.check_summary(process.reply, self.current)
            self.summary = process.reply
        except (RuntimeError, OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
            self.error = str(exc)
        self.changed.emit()


def reader(job, meta=clip_meta, executable=fit_run.executable):
    # A short read can outlive the dialog. Keep at most one process
    # and one debounced request per Maya controller.
    if not hasattr(job, "_peek"):
        job._peek = Peek(job, meta, executable)
    return job._peek
