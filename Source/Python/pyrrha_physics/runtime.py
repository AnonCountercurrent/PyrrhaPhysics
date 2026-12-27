"""Prepare a private environment for the optional native solver child process."""
import os
from pathlib import Path

from PySide2 import QtCore

from . import worker_path
from .i18n import tr


def location():
    return worker_path().parent / "cuda"


def installed():
    return (location() / "PyrrhaCudaWorker.exe").is_file()


def environment():
    root = location()
    executable = root / "PyrrhaCudaWorker.exe"
    if not executable.is_file():
        raise RuntimeError(tr("CUDA Worker 未安装。诊断与缓存回放仍可用。"))
    # Only developer installations reference an external SDK. A portable
    # installation keeps native DLLs beside the worker, private to its process.
    paths = [root]
    manifest = root / "runtime.txt"
    if manifest.is_file():
        paths = [Path(p) for p in manifest.read_text(encoding="utf-8").splitlines() if p]
        if len(paths) != 3 or any(not p.is_absolute() or not p.is_dir() for p in paths):
            raise RuntimeError(tr("CUDA 运行目录无效，请检查 Worker 安装。"))
        if (paths[2] / "x64").is_dir():
            paths.insert(2, paths[2] / "x64")
    for module in ("uipc_core", "uipc_geometry", "uipc_constitution", "uipc_backend_cuda"):
        if not (paths[0] / (module + ".dll")).is_file():
            raise RuntimeError(tr("缺少原生模块 ") + module)
    env = QtCore.QProcessEnvironment.systemEnvironment()
    windows = Path(env.value("SystemRoot"))
    paths.extend((windows / "System32", windows))
    env.insert("PATH", os.pathsep.join(map(str, paths)))
    return executable, env


def configure(process, settings):
    executable, env = settings
    process.setProcessEnvironment(env)
    process.setWorkingDirectory(str(executable.parent))
    return str(executable)


class Probe(QtCore.QObject):
    """Check driver visibility and SDK loading outside Maya's address space."""
    changed = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.device = ""
        self.issue = ""
        self.process = QtCore.QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.timeout = QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self._stop)

    def start(self):
        if self.process.state() != QtCore.QProcess.NotRunning:
            return
        self.device, self.issue = "", ""
        if not installed():
            self.changed.emit()
            return
        try:
            worker = configure(self.process, environment())
        except (OSError, RuntimeError, ValueError) as exc:
            self.issue = str(exc)
            self.changed.emit()
            return
        self.timeout.start(30000)
        self.process.start(worker, ["--check"])

    def _error(self, error):
        if error == QtCore.QProcess.FailedToStart:
            self.timeout.stop()
            self.issue = self.process.errorString()
            self.changed.emit()

    def _stop(self):
        self.issue = tr("CUDA 检查超时。")
        self.process.kill()

    def _finished(self, code, status):
        self.timeout.stop()
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        line = next((v for v in text.splitlines() if v.startswith("uipc.cuda ")), "")
        if code == 0 and status == QtCore.QProcess.NormalExit and line:
            self.device = line[len("uipc.cuda "):]
        else:
            error = bytes(self.process.readAllStandardError()).decode("utf-8", "replace").strip()
            self.issue = self.issue or error or tr("CUDA 检查退出，代码 {}").format(code)
        self.changed.emit()
