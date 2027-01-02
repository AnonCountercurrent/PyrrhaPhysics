"""One Maya time sample for both garments, then one read-only verification pass."""
import json
from pathlib import Path
from uuid import uuid4

from maya import cmds

from . import layer_result, layer_start, scene
from .locate import handle, node_name
from .i18n import tr


def inspect(first, second, order_stamp=False):
    if not first or not second or first == second:
        raise ValueError(tr("请选择两件不同的布料。"))
    try:
        options = {"orderStamp": True} if order_stamp else {}
        report = json.loads(cmds.pyrInspectLayers(first, second, **options))
    except RuntimeError as exc:
        reason = str(exc)
        for key, hint in (("enable self contact", tr("两件布料都要启用自接触。")),
                          ("different bending plasticity", tr("请统一两件布料的弯曲塑性设置。"))):
            if key in reason:
                raise ValueError(hint) from exc
        raise ValueError(scene.guidance(reason)) from exc
    if order_stamp:
        if not layer_result.digest(report["stamp"]):
            raise ValueError(tr("输入已更改，请重新检查两件。"))
        return layer_start.validate(report["report"]), report["stamp"]
    return layer_start.validate(report)


class Capture:
    def __init__(self, first, second, compare, probe=None, comparison=None):
        self.compare = compare
        self.comparison = comparison if compare else None
        if not first or not second or first == second:
            raise ValueError(tr("请选择两件不同的布料。"))
        # A changed material or self-contact setting must still be comparable.
        self.report = None if compare else inspect(first, second)
        if self.report is not None and not self.report["clear"]:
            raise ValueError(layer_start.warning(self.report))
        if compare:
            self.members = [scene.validation_info(cmds.pyrValidate(physics=True, cloth=name))
                            for name in (first, second)]
        else:
            self.members = self.report["members"]
        self.probe = None
        if probe is not None:
            from .layer_probe import for_capture
            if compare:
                raise ValueError(tr("核对输入时不能录制截面。"))
            self.probe = for_capture(self.report, probe)
        self.refs = [handle(info["cloth"]) for info in self.members]
        self.ids = [item["clothId"] for item in self.members]
        if len(set(self.ids)) != 2:
            raise ValueError(tr("两件布料的身份必须不同。"))
        self.root = scene.project()
        self.folder = self.root / "cache" / "pyrrha"
        self.directory = None if compare else self.folder / uuid4().hex
        self.jobs = [] if compare else [uuid4().hex, uuid4().hex]
        self.frames = self.members[0]["end"] - self.members[0]["start"] + 1
        self.total = self.frames * (1 if compare else 2)
        self.reading = compare
        self.sampled = 0
        self.fingerprints = {}
        self.captured = []
        self.materials = []
        self.result = None
        self.active = False

    @property
    def completed(self):
        return self.sampled + (self.frames if self.reading and not self.compare else 0)

    def names(self):
        names = [node_name(ref) for ref in self.refs]
        if (self.root != scene.project() or not all(names)
                or any(cmds.ls(name, uuid=True) != [uid] for name, uid in zip(names, self.ids))):
            raise RuntimeError(tr("工程或衣件已改变，已停止联合采集。"))
        return names

    def begin(self):
        first, second = self.names()
        flags = dict(compare=True) if self.reading else dict(begin=self.jobs[0], peerJob=self.jobs[1])
        if self.comparison:
            flags.update(self.comparison.flags(self.ids))
        cmds.pyrCapture(physics=True, cloth=first, peer=second, **flags)
        self.active = True

    def abort(self):
        if self.active:
            cmds.pyrCapture(abort=True)
            self.active = False

    def advance(self):
        if self.sampled < self.frames:
            self.sampled = cmds.pyrCapture(sample=True)
            return False
        data = cmds.pyrCapture(finish=True)
        self.active = False
        self.names()
        if len(data) != 2:
            raise ValueError(tr("未能同时采集两件布料。"))
        if not self.reading:
            for i, value in enumerate(data):
                path = Path(value)
                expected = self.folder / self.jobs[i] / "job.json"
                if not expected.samefile(path):
                    raise ValueError(tr("采集目录变化，未提交解算。"))
                doc = scene.read_json(path)
                if (doc["clothId"] != self.ids[i] or doc["jobId"] != self.jobs[i]
                        or doc["topologyHash"] != self.members[i]["topologyHash"]):
                    raise ValueError(tr("布料拓扑或身份已变化，请重新采集。"))
                params = doc["physics"]
                self.materials.append((layer_result.material(params), layer_result.friction(params)))
                self.captured.append({name: doc[name] for name in
                                      ("jobId", "clothId", "inputHash", "topologyHash")})
            self.sampled = 0
            self.reading = True
            self.begin()
            return False
        if self.comparison:
            data = [self.comparison.consume(uid, value) for uid, value in zip(self.ids, data)]
        if not all(layer_result.digest(value) for value in data):
            raise ValueError(tr("联合输入摘要无效。"))
        self.fingerprints = dict(zip(self.ids, data))
        if not self.compare:
            for info, value in zip(self.captured, data):
                if info["inputHash"] != value:
                    raise ValueError(tr("两次采集的输入不同，未提交解算。请检查绑定与动画。"))
        return True

    def submit(self):
        self.names()
        if self.compare or len(self.captured) != 2 or len(self.fingerprints) != 2:
            raise ValueError(tr("请先完成两件输入的采集与核对。"))
        doc = dict(schemaVersion=1, groupId=self.directory.name, members=self.captured)
        if self.probe is not None:
            doc.update(schemaVersion=2, probe=self.probe)
        if self.materials[0] != self.materials[1]:
            doc["schemaVersion"] = 3
        self.directory.mkdir()
        path = self.directory / "pair.json"
        with path.open("x", encoding="utf-8") as stream:
            json.dump(doc, stream, allow_nan=False)
        return path

    def finish(self):
        path = self.folder / self.jobs[0] / "result.json"
        result = layer_result.record(path, self.ids[0])
        if (result.group != self.directory or result.peer["jobId"] != self.jobs[1]
                or not result.matches(self.fingerprints) or "stepHash" not in result.mapping):
            raise ValueError(tr("完成记录与本次联合任务不一致。"))
        if result.mapping.get("probe", {}).get("settings") != self.probe:
            raise ValueError(tr("截面记录已变化。"))
        self.result = result
