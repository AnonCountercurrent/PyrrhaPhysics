"""Session-owned deformation sampling and optional isolated Alembic readback."""
import json
from pathlib import Path
import sys

from maya import cmds
from PySide2 import QtCore

from pyrrha_sequence.exchange import Exchange
from . import scene, sequence, wrap_scene, shape_hold
from .environment import identity
from .locate import handle, node_name
from .watch import InputWatch
from .i18n import tr


def mayapy():
    path = Path(sys.executable).with_name("mayapy.exe")
    if not path.is_file():
        raise RuntimeError(tr("找不到此版 Maya 的 mayapy.exe。可单独输出变形序列。"))
    return str(path)


def owner(node):
    if node and cmds.objExists(node) and cmds.nodeType(node)=="pyrShapeHold":
        try:
            node = shape_hold.source_node(node)
        except (ValueError, TypeError, KeyError, RuntimeError):
            return None
    if node and cmds.objExists(node):
        if cmds.nodeType(node)=="pyrCloth":
            return node
        if cmds.nodeType(node)=="pyrWrap":
            return wrap_scene.source(node,"cloth")
    return None


class Request:
    """A single-use, checked choice of a mounted output and delivery options."""
    def __init__(self, node, alembic=True, **settings):
        cloth = owner(node)
        if not cloth or cloth!=scene.current():
            raise RuntimeError(tr("请先选择这件布料或它的回绑结果。"))
        held = cmds.nodeType(node)=="pyrShapeHold"
        source = shape_hold.source_node(node) if held else node
        unchecked = source!=cloth and cmds.getAttr(source+".contactMode")==0
        if unchecked and not settings.get("allow_unchecked"):
            raise RuntimeError(tr("请到回绑页检查间隔，或明确允许未检查的回绑。"))
        if settings.get("allow_unchecked") and not unchecked:
            raise RuntimeError(tr("请按当前间隔检查模式重新预检。"))
        self.node = node
        self.ref = handle(node)
        self.project = scene.project().resolve()
        self.alembic = alembic
        self._settings = dict(settings)
        self.info = sequence.preview(node,**settings)
        mesh = self.info["mesh"]
        if alembic:
            mayapy()
            if mesh["missingUvCorners"] and (mesh["uvCount"] or
                                              mesh["missingUvCorners"]!=mesh["cornerCount"]):
                raise RuntimeError(tr("Alembic 需要完整的 UV 或无 UV 的网格。也可只导出序列。"))
        self.shape = wrap_scene.display(node if node!=cloth else scene.cache_for(cloth))
        if not self.shape or identity(self.shape)!=self.info["target"]["resultId"]:
            raise RuntimeError(tr("无法唯一定位结果网格，请检查回绑和缓存连接。"))
        self.watch = InputWatch()
        try:
            watched = dict(Input=self.shape,Driver=cloth,Target=node,Mounted=scene.cache_for(cloth))
            if held:
                approval = json.loads(cmds.getAttr(node+".approval"))
                for i, name in enumerate(approval["ids"]):
                    watched["reviewed{}".format(i)] = name
            self.watch.reset(watched)
        except Exception:
            self.close()
            raise

    def close(self, *_):
        self.watch.close()

    def current(self):
        return (bool(self.watch.ids) and not self.watch.changed and
                node_name(self.ref)==self.node and owner(self.node)==scene.current() and
                self.project==scene.project().resolve() and
                identity(self.shape)==self.info["target"]["resultId"])

    def begin(self):
        job = sequence.Export(self.node,**self._settings)
        try:
            if not self.current():
                raise RuntimeError(tr("目标、动画或版本已变，请重新检查输出。"))
            actual = job.begin()
            if self.info!=dict(actual,id=self.info["id"]) or not self.current():
                raise RuntimeError(tr("预检后目标或缓存已变，请重新检查输出。"))
            return job
        except Exception:
            job.cancel()
            raise
        finally:
            self.close()


class Delivery(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.export = self.worker = self.process = None
        self.sequence = self.package = self.receipt = None
        self.phase = "idle"
        self.target = self.message = ""
        self.completed = self.total = 0
        self.cancel_pending = False

    @property
    def active(self):
        return self.timer.isActive() or self.process is not None

    @property
    def directory(self):
        if self.worker and self.worker.work.is_dir():
            return self.worker.work
        return self.sequence.parent if self.sequence else None

    def begin(self, request):
        if self.active:
            raise RuntimeError(tr("已有输出任务。"))
        self.export = request.begin()
        self.alembic = request.alembic
        self.ref = request.ref
        self.project = request.project
        self.mesh = request.shape
        self.sequence = self.package = self.receipt = self.worker = None
        self.phase = "capture"
        self.target = request.node
        self.message = ""
        self.total = self.export.info["sampleCount"]
        self.completed = 0
        self.cancel_pending = False
        self.timer.start(1)

    def same_scene(self):
        return (self.export is not None and node_name(self.ref) is not None and
                self.project==scene.project().resolve())

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        if self.phase=="capture":
            self._end("cancelled")
            return
        self.cancel_pending = True
        self.timer.start(20)
        self._poll()
        self.changed.emit()

    def _tick(self):
        if self.process is not None:
            self._poll()
            return
        try:
            if self.completed<self.total:
                self.completed = self.export.step()
                self.changed.emit()
                return
            self.sequence = self.export.finish()
            if not self.alembic:
                self._end("exported")
                return
            self._launch()
        except Exception as exc:
            self._end("failed",str(exc))

    def _launch(self):
        self.worker = Exchange(self.sequence)
        executable = mayapy()
        self.process = QtCore.QProcess(self)
        env = QtCore.QProcessEnvironment.systemEnvironment()
        for key in ("MAYA_MODULE_PATH","MAYA_SCRIPT_PATH","MAYA_PLUG_IN_PATH","PYTHONHOME","PYTHONPATH"):
            env.remove(key)
        for key,value in (("MAYA_SKIP_USERSETUP_PY","1"),("PYTHONNOUSERSITE","1"),("PYTHONIOENCODING","utf-8")):
            env.insert(key,value)
        self.process.setProcessEnvironment(env)
        self.process.setWorkingDirectory(str(Path(executable).parent))
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.phase = "exchange"
        self.completed = self.total = 0
        self.timer.start(100)
        self.process.start(executable,self.worker.arguments())
        self.changed.emit()

    def _status(self):
        state = self.worker.status()
        if state["id"]!=self.worker.identifier or state["source"]!=self.worker.source_id:
            raise ValueError(tr("后台状态与输出任务不符。"))
        return state

    def _poll(self):
        if self.cancel_pending:
            try:
                if self.worker.work.is_dir() and not (self.worker.work/"cancel").exists():
                    self.worker.cancel()
            except OSError as exc:
                self.cancel_pending = False
                self.message = tr("取消请求写入失败 · ")+str(exc)
                self.changed.emit()
        try:
            state = self._status()
            phase = state["phase"]
            if phase in ("write","read"):
                self.completed = state["index"]
                self.total = state["count"]
                self.phase = "writing" if phase=="write" else "reading"
                self.message = (tr("绑定输入") if state["reference"] else tr("运动")) + tr(" · 第 {} 帧").format(state["frame"])
            elif phase=="open":
                self.phase = "opening"
                self.completed = self.total = 0
                self.message = ""
            else:
                return
        except (OSError,KeyError,TypeError,ValueError):
            return
        self.changed.emit()

    def _process_error(self, code):
        if self.process is not None and code==QtCore.QProcess.FailedToStart:
            self._end("failed",self.process.errorString())

    def _finished(self, code, exit_status):
        if self.process is None:
            return
        try:
            status = self._status()
            if exit_status==QtCore.QProcess.NormalExit:
                if code==2 and status["phase"]=="cancelled" and not self.worker.output.exists():
                    self._end("cancelled")
                    return
                if code==0 and status["phase"]=="published":
                    folder = self.worker.output
                    # The child has already verified large files. Only inspect its
                    # publication receipt and small checksums on Maya's UI thread.
                    if (status["package"]!=folder.name or
                            status["sequenceHash"]!=(self.sequence.parent/"sequence.sha256").read_text().strip() or
                            status["packageHash"]!=(folder/"exchange.sha256").read_text().strip() or
                            not (folder/"exchange.json").is_file() or not (folder/"motion.abc").is_file() or
                            self.export.info["includeBindPose"]!=(folder/"bind.abc").is_file()):
                        raise ValueError(tr("输出清单与提交的序列不匹配。"))
                    self.receipt = status
                    self.package = folder
                    self._end("exported")
                    return
            reason = status.get("message")
        except (OSError,ValueError,TypeError,KeyError) as exc:
            reason = str(exc)
        detail = bytes(self.process.readAllStandardError()).decode("utf8","replace").strip()
        self._end("failed",reason or detail or tr("mayapy 异常退出 · {}").format(code))

    def _end(self, phase, message=""):
        self.timer.stop()
        try:
            self.export.cancel()
        except RuntimeError as exc:
            message = message or str(exc)
            phase = "failed"
        if self.process is not None:
            self.process.deleteLater()
            self.process = None
        if phase=="exported":
            self.completed = self.total = self.export.completed
            message = tr("已通过 Alembic 回读") if self.package else tr("已生成变形序列")
        elif self.sequence:
            message = tr("已保留变形序列") + (" · "+message if message else "")
        self.phase = phase
        self.message = message
        self.cancel_pending = False
        self.changed.emit()
        self.ended.emit()
