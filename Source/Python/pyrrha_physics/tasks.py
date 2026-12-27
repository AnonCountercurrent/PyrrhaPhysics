"""One non-blocking capture/process controller per Maya session."""
from pathlib import Path
from uuid import uuid4

from maya import cmds
from PySide2 import QtCore

from . import diagnostics, layer_capture, layer_result, runtime, scene, worker_path
from .locate import Targets
from .delivery import Delivery
from .baking import Baking
from .fit_run import Fitting
from .clip_run import ClipTask
from .clip_maps import MapTask
from .material_task import MaterialTask
from .atlas_run import AtlasTask
from .i18n import tr


class Controller(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.process = None
        self.layers = None
        self.probe = runtime.Probe(self)
        self.delivery = Delivery(self)
        self.bake = Baking(self)
        self.fit = Fitting(self)
        self.clip = ClipTask(self)
        self.maps = MapTask(self)
        self.material = MaterialTask(self)
        self.atlas = AtlasTask(self)
        self.outputs = (self.delivery, self.bake, self.fit, self.clip, self.maps, self.material, self.atlas)
        self._output_task = None
        for out in self.outputs:
            out.changed.connect(self._export_changed)
            out.ended.connect(self.ended.emit)
        self.fitting = self.baking = self.exporting = self.is_atlas = self.clipping = self.mapping = self.shading = False
        self.phase = "idle"
        self.message = ""
        self.target = ""
        self.directory = None
        self.completed = self.total = 0
        self.cancel_pending = False
        self.info = None
        self.colliders = {}
        self.targets = self.issue = self.substeps = None
        self.compare = False
        self.physics = False
        self.runtime = None
        self.fingerprint = None

    @property
    def active(self):
        return (any(out.active for out in self.outputs)
                or self.timer.isActive() or self.process is not None)

    def start(self, compare=False, physics=False):
        self._start(compare, physics, None)

    def start_layers(self, first, second, compare=False):
        self._start(compare, True, (first, second))

    def _start(self, compare, physics, pair):
        if self.active:
            raise RuntimeError("Another task is running.")
        self.clip.release()
        self.maps.release()
        self.material.release()
        from . import paint, review
        paint.stop()
        review.stop()
        self.runtime = runtime.environment() if physics and not compare else None
        layers = layer_capture.Capture(*pair, compare=compare) if pair else None
        self.info = layers.members[0] if layers else scene.validate(physics=physics)
        if physics and not layers and scene.stitch_peers(self.info["cloth"]):
            raise RuntimeError(tr("跨布缝线需在运行页联合解算两件布料。"))
        self.layers = layers
        self.physics = physics
        self.colliders = {cmds.ls(node, uuid=True)[0]: node for node in scene.colliders(active_only=True)} if physics else {}
        mode = {"physics": True} if physics else {}
        self.target = self.info["cloth"]
        self.issue = None
        self.targets = Targets(self.target,self.info["fps"])
        self.substeps = cmds.getAttr(scene.first("pyrSolver") + ".substeps") if physics else 1
        mode["cloth"] = self.target
        self.total = self.info["end"] - self.info["start"] + 1
        self.completed = 0
        self.cancel_pending = False
        self.message = ""
        self.compare = compare
        self.fingerprint = None
        if layers:
            self.target = " + ".join(info["cloth"] for info in layers.members)
            self.directory = layers.directory
            self.total = layers.total
            layers.begin()
        elif compare:
            self.directory = None
            cmds.pyrCapture(compare=True, **mode)
        else:
            job_id = uuid4().hex
            self.directory = scene.project() / "cache" / "pyrrha" / job_id
            cmds.pyrCapture(begin=job_id, **mode)
        self.fitting = self.baking = self.exporting = self.is_atlas = self.clipping = self.mapping = self.shading = False
        self._output_task = None
        self.phase = "capture"
        self.timer.start(1)
        self.changed.emit()

    def start_export(self, request):
        self._output(self.delivery, self.delivery.begin, request)

    def inspect_poses(self, request):
        self._output(self.bake, self.bake.begin, request)

    def render_poses(self, review):
        self._output(self.bake, self.bake.confirm, review)

    def fit_pose(self, **settings):
        self._output(self.fit, self.fit.begin, settings)

    def fit_clip(self, **settings):
        self._output(self.clip, self.clip.begin, settings)

    def verify_clip(self, ref):
        self._output(self.clip, self.clip.verify, ref)

    def audit_clip(self, session):
        self._output(self.clip, self.clip.audit, session)

    def preview_clip(self, approval):
        result = self._output(self.clip, self.clip.install, approval)
        self.ended.emit()
        return result

    def release_clip(self):
        self.clip.release()
        if self.clipping:
            self._export_changed()

    def release_maps(self):
        self.maps.release()
        if self.mapping:
            self._export_changed()

    def inspect_maps(self, preview, seam_padding=False):
        self._output(self.maps, lambda target:self.maps.inspect(target, seam_padding), preview)

    def render_maps(self, approval):
        self._output(self.maps, self.maps.render, approval)

    def verify_maps(self, ref):
        self._output(self.maps, self.maps.verify, ref)

    def check_material(self, ref):
        self._output(self.material, self.material.begin, ref)

    def install_material(self, approval):
        self._output(self.material, self.material.confirm, approval)

    def release_material(self):
        self.material.release()
        if self.shading:
            self._export_changed()

    def install_pose(self, token):
        result = self._output(self.fit, self.fit.install, token)
        self.ended.emit()
        return result

    def inspect_atlas(self, selection):
        self._output(self.atlas, self.atlas.inspect, selection)

    def publish_atlas(self, review):
        self._output(self.atlas, self.atlas.publish, review)

    def verify_atlas(self, ref):
        self._output(self.atlas, self.atlas.verify, ref)

    def mix_atlas(self, request):
        self._output(self.atlas, self.atlas.mix, request)

    def verify_mix(self, ref):
        self._output(self.atlas, self.atlas.verify_mix, ref)

    def _output(self, task, begin, argument):
        if self.active:
            raise RuntimeError(tr("当前任务完成后再输出。"))
        if task is not self.clip:
            self.clip.release()
        if task is not self.material:
            self.material.release()
        if task is not self.maps:
            self.maps.release()
        if task is not self.atlas:
            from . import paint, review
            paint.stop()
            review.stop()
        result = begin(argument)
        self._output_task = task
        self.layers = None
        self.clipping = task is self.clip
        self.mapping = task is self.maps
        self.shading = task is self.material
        self.is_atlas = task is self.atlas
        self.fitting = task is self.fit
        self.exporting = task is self.delivery
        self.baking = task is self.bake
        self.issue = self.targets = None
        self.compare = self.physics = False
        self.fingerprint = None
        self.info = None if self.is_atlas or self.clipping or self.mapping or self.shading else (
            task.export.info if self.exporting else task.request.capture.info)
        self.target = task.target
        self._export_changed()
        return result

    def _export_changed(self):
        out = self._output_task
        if out is None:
            return
        self.phase,self.message = out.phase,out.message
        self.total,self.completed = out.total,out.completed
        self.cancel_pending = out.cancel_pending
        self.directory, self.target = out.directory, out.target
        self.changed.emit()

    def cancel(self):
        for out in self.outputs:
            if out.active:
                out.cancel()
                return
        if not self.active or self.cancel_pending:
            return
        if self.phase == "capture":
            if self.layers:
                self.layers.abort()
            else:
                cmds.pyrCapture(abort=True)
            self._end("cancelled")
            return
        try:
            (self.directory / "cancel.request").touch()
            self.cancel_pending = True
        except OSError as exc:
            self.message = str(exc)
        self.changed.emit()

    def _tick(self):
        if self.phase != "capture":
            self._read_status()
            return
        try:
            if self.layers:
                done = self.layers.advance()
                self.completed = self.layers.completed
                if not done:
                    self.changed.emit()
                elif self.compare:
                    self._end("checked")
                else:
                    self.total = self.layers.frames
                    self._launch(self.layers.submit())
                return
            if self.completed < self.total:
                self.completed = cmds.pyrCapture(sample=True)
                self.changed.emit()
                return
            if self.compare:
                self.fingerprint = cmds.pyrCapture(finish=True)
                self._end("checked")
                return
            manifest = Path(cmds.pyrCapture(finish=True))
            if not self.directory.samefile(manifest.parent):
                raise RuntimeError("Project changed during capture.")
            self._launch(manifest)
        except Exception as exc:
            if self.layers:
                self.layers.abort()
            self._end("failed", str(exc))

    def _launch(self, manifest):
        self.completed = 0
        self.phase = "starting"
        self.process = QtCore.QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.timer.start(125)
        if self.physics:
            worker = runtime.configure(self.process, self.runtime)
            self.process.setStandardOutputFile(str(self.directory / "engine.log"))
        else:
            worker = str(worker_path())
        action = "layers" if self.layers else "run"
        self.process.start(worker, [action, "--job", str(manifest)])
        self.changed.emit()

    def _read_status(self):
        try:
            status = scene.read_json(self.directory / "status.json")
            if status["phase"] in ("validating", "processing", "verifying"):
                self.phase = status["phase"]
                self.completed = max(0, min(self.total, int(status["completed"])))
            elif status["phase"] in ("support","factorize","equilibrium") and self.physics and not self.layers:
                done,total = int(status["completed"]),int(status["total"])
                if 0<=done<=total<=100000:
                    self.fit_steps = done,total
                    self.phase = status["phase"]
            elif status["phase"] == "failed":
                self.message = str(status["message"])
        except (OSError, KeyError, TypeError, ValueError):
            return
        self.changed.emit()

    def _process_error(self, code):
        if self.process is not None and code == QtCore.QProcess.FailedToStart:
            self._end("failed", self.process.errorString())

    def _finished(self, code, exit_status):
        if self.process is None:
            return
        self._read_status()
        normal = exit_status == QtCore.QProcess.NormalExit
        if normal and code == 0:
            try:
                if self.layers:
                    self.layers.finish()
                else:
                    scene.result_summary(self.directory / "result.json", self.info["clothId"])
                self.completed = self.total
                self._end("complete")
            except layer_result.ERRORS as exc:
                self._end("failed", str(exc))
            return
        final = "complete.json" if self.layers else "result.json"
        if normal and code == 2 and not (self.directory / final).exists():
            self._end("cancelled")
            return
        detail = bytes(self.process.readAllStandardError()).decode("utf-8", "replace").strip()
        self._end("failed", self.message or detail or "Worker stopped ({})".format(code))

    def _end(self, phase, message=""):
        self.timer.stop()
        if self.process is not None:
            self.process.deleteLater()
            self.process = None
        self.cancel_pending = False
        self.phase, self.message = phase, message
        if phase == "failed":
            self.issue = diagnostics.problem(message, self.colliders, self.info["start"],
                                             self.info["end"], self.substeps, joint=bool(self.layers))
        self.changed.emit()
        self.ended.emit()


_controller = None


def instance():
    global _controller
    if _controller is None:
        _controller = Controller()
    return _controller
