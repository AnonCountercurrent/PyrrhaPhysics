"""One project-scoped worker for normal atlas jobs. No scene editing."""
import json
from uuid import uuid4

from maya.api import OpenMaya as om
from PySide2 import QtCore

from . import atlas, atlas_meta, baking
from .atlas_meta import current, require, token
from .i18n import StatusText, tr


PHASES = dict(validating="校验请求", checkingSource="核对姿势来源", verifying="回读原贴图",
              mapping="建立材料对应", checkingPixels="重算像素", encoding="编码法线差异",
              packing="打包图层", writingAtlas="写入图层", verifyingAtlas="解包核验",
              publishingAtlas="发布图层", mixing="混合法线", checkingMix="回读并重算",
              checkedMix="比对结果", publishingMix="发布序列")
LABELS = dict(PHASES, atlasReview="请核对图层", atlasPublished="已发布图层",
              atlasVerified="图层核验通过", mixed="已输出混合贴图", mixVerified="序列核验通过",
              detached="场景或项目已切换，需重新核验")


class AtlasTask(QtCore.QObject):
    changed = QtCore.Signal()
    ended = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.process = self.request = self.input = None
        self.directory = self.report = self.review = None
        self.verified = self.mixed = None
        self.completed = self.total = 0
        self.target = self.message = ""
        self.phase = "idle"
        self.cancel_pending = self._stale = False
        self.epoch = 0
        self._callbacks = [om.MSceneMessage.addCallback(event, self._invalidate)
                           for event in (om.MSceneMessage.kBeforeNew, om.MSceneMessage.kBeforeOpen)]

    @property
    def active(self):
        return self.process is not None

    @property
    def stale(self):
        return self._stale

    def _invalidate(self, *_):
        self.epoch += 1
        self._stale = True
        self.review = self.verified = self.mixed = None

    def _current(self):
        return not self._stale and self.request is not None and self.request.project == current()

    def ready(self):
        return bool(not self.active and self.review and self.phase == "atlasReview" and self._current())

    def can_mix(self, ref):
        return bool(not self.active and self.verified and self.verified == ref and self._current())

    def inspect(self, selection):
        require(isinstance(selection, atlas.Selection), tr("需要姿势列表。"))
        self._run("inspect-atlas", selection, len(selection.poses))

    def publish(self, review):
        require(self.ready() and review == self.review, tr("请对同一次检查进行确认。"))
        doc, _ = atlas_meta.read(self.request.project, self.input, "normalSelection", 32, self.stamp)
        require(doc == dict(self.request.data(), id=self.input.parent.name, version=1), tr("选择内容已改变。"))
        self._run("publish-atlas", self.request, len(self.request.poses))

    def verify(self, ref):
        require(isinstance(ref, atlas.AtlasRef) and ref.project == current(), tr("请选择本工程图层。"))
        ref.check()
        self._run("verify-atlas", ref, 1)

    def mix(self, request):
        require(isinstance(request, atlas.Mix) and self.can_mix(request.atlas), tr("请先核验同一份图层。"))
        self._run("mix-atlas", request, len(request.samples))

    def verify_mix(self, ref):
        require(isinstance(ref, atlas.MixRef) and ref.project == current(), tr("请选择本工程序列。"))
        ref.atlas.check()
        doc = ref.check()
        self._run("verify-mix", ref, len(doc["outputs"]))

    def _run(self, op, request, count):
        require(not self.active, tr("正在处理其他任务。"))
        exe = baking.executable()
        args = []
        if op == "publish-atlas":
            path, stamp = self.input, self.stamp
            args = ["--review", self.review]
        elif op in ("verify-atlas", "verify-mix"):
            path, stamp = request.path, request.stamp
        else:
            path, stamp = request.save()
        if op in ("mix-atlas", "verify-mix"):
            args += ["--atlas", str(request.atlas.path)]
        self.request, self.operation = request, op
        self.input, self.stamp = path, stamp
        self.directory = path.parent
        self.token = uuid4().hex
        self.target = StatusText("混合贴图") if op in ("mix-atlas", "verify-mix") else StatusText("褶皱图层")
        self.completed, self.total = 0, count
        self.phase, self.message = "starting", ""
        self._buffer, self._reply, self._error = bytearray(), None, None
        self.cancel_pending = self._stale = False
        self.mixed = None
        if op != "publish-atlas":
            self.review = self.report = None
        if op != "mix-atlas":
            self.verified = None
        proc = self.process = QtCore.QProcess(self)
        proc.readyReadStandardOutput.connect(self._read)
        proc.errorOccurred.connect(self._process_error)
        proc.finished.connect(self._finished)
        proc.start(exe, [op, "--input", str(path), "--expect", stamp] +
                   args + ["--request", self.token])

    def cancel(self):
        if not self.active or self.cancel_pending:
            return
        try:
            folder = atlas_meta.plain(self.request.project, self.input.parent)
            (folder / ("cancel-" + self.token + ".request")).touch(exist_ok=False)
            self.cancel_pending = True
        except (OSError, ValueError) as exc:
            self.message = str(exc)
        self.changed.emit()

    def _read(self):
        if not self.active:
            return
        chunk = bytes(self.process.readAllStandardOutput())
        if self._error:
            return
        try:
            start = len(self._buffer)
            self._buffer.extend(chunk)
            require(len(self._buffer) <= 64 << 20, tr("程序回执超过上限。"))
            end = self._buffer.rfind(b"\n", start)
            if end < 0:
                return
            for line in self._buffer[:end].splitlines():
                row = json.loads(line)
                phase = row["phase"]
                require(self._reply is None, tr("收到重复的程序回执。"))
                if phase in ("complete", "failed", "cancelled"):
                    self._reply = row
                    continue
                require(phase in PHASES and 0 <= row["completed"] <= row["total"], tr("无效的任务进度。"))
                self.phase = phase
                self.completed, self.total = row["completed"], max(1, row["total"])
                frame = phase in ("checkingSource", "verifying", "checkingPixels", "encoding",
                                  "mixing", "checkingMix")
                self.message = StatusText("第 {} 帧", row["frame"]) if frame else ""
            del self._buffer[:end+1]
            self.changed.emit()
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            self._error = str(exc)

    def _process_error(self, code):
        if self.active and code == QtCore.QProcess.FailedToStart:
            self._end("failed", self.process.errorString())

    def _finished(self, code, status):
        if not self.active:
            return
        try:
            self._read()
            require(not self._error and not self._buffer, self._error or tr("程序回执不完整。"))
            reply = self._reply or {}
            if status == QtCore.QProcess.NormalExit:
                if code == 2 and reply.get("phase") == "cancelled":
                    self._end("cancelled")
                    return
                if code == 0 and reply.get("phase") == "complete":
                    if not self._current():
                        self._end("detached", StatusText("未采用结果，文件可能已发布。请切回原工程核验。"))
                    elif self.operation in ("mix-atlas", "verify-mix"):
                        self._accept_mix(reply)
                    else:
                        self._accept_atlas(reply)
                    return
            detail = bytes(self.process.readAllStandardError()).decode("utf8", "replace").strip()
            self._end("failed", reply.get("message") or detail or tr("程序异常退出。"))
        except (OSError, KeyError, TypeError, ValueError, RuntimeError, IndexError) as exc:
            self._end("failed", str(exc))

    def _accept_atlas(self, reply):
        request = self.request
        report, review = reply["report"], token(reply["reviewSha256"])
        if self.operation != "verify-atlas":
            key = self.input.parent.name
            require(report["selectionSha256"] == self.stamp and report["id"] == key and
                    report["regions"] == list(request.regions) and
                    report["allowDistinctNodes"] == request.allow_distinct_nodes and
                    len(report["poses"]) == len(request.poses), tr("图层选择与回执不符。"))
            for pose, (entry, label) in zip(report["poses"], request.poses):
                require(all(pose[k] == v for k, v in entry.entry(label).items()), tr("姿势来源或顺序已变。"))
            if self.operation == "inspect-atlas":
                self.report, self.review = report, review
                self._end("atlasReview", StatusText("核对中立层、来源和旋转风险后再发布。"))
                return
            require(report == self.report and review == self.review, tr("发布与已检查内容不符。"))
            ref, doc = atlas.atlas_info(request.project, key, token(reply["atlasSha256"]))
            phase = "atlasPublished"
        else:
            ref, doc = request, request.check()
            phase = "atlasVerified"
        require(ref.stamp == reply["atlasSha256"] and doc["report"] == report and
                doc["reviewSha256"] == review, tr("包与图层回执不符。"))
        self.report, self.verified, self.directory = report, ref, ref.path.parent
        self._end(phase, StatusText("{} 层 · {} 个区域", len(ref.poses), len(ref.regions)))

    def _accept_mix(self, reply):
        request = self.request
        stamp = token(reply["mixSha256"])
        report = reply["report"]
        if self.operation == "mix-atlas":
            ref = atlas.MixRef(request.atlas, self.input.parent.name, stamp)
            require(report["requestSha256"] == self.stamp and report["version"] == 2 and
                    report["request"] == dict(request.data(), id=ref.id, version=2) and
                    [(v["fileFrame"], v["frame"]) for v in report["outputs"]] ==
                    [(i, frame) for i, (frame, _) in enumerate(request.samples, 1)],
                    tr("混合系数或顺序已变。"))
            phase = "mixed"
        else:
            ref = request
            phase = "mixVerified"
        require(ref.stamp == stamp and ref.check() == report, tr("序列文件与回执不符。"))
        self.report, self.mixed, self.verified = report, ref, ref.atlas
        self.directory = ref.path.parent
        self._end(phase, StatusText("共 {} 帧", len(report["outputs"])))

    def _end(self, phase, message=""):
        self.process.deleteLater()
        self.process = None
        if phase not in ("failed", "cancelled", "detached"):
            self.completed = self.total
        if phase != "atlasReview":
            self.review = None
        if phase in ("failed", "detached"):
            self.verified = None
            if self.operation in ("publish-atlas", "mix-atlas"):
                folder = self.directory / ("atlas" if self.operation == "publish-atlas" else "textures")
                if folder.exists():
                    message += tr(" 已有输出目录，请重新核验。")
        self.cancel_pending = False
        self.phase, self.message = phase, message
        self.changed.emit()
        self.ended.emit()
