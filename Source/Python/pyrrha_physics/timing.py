"""Optional timings. No result, identity or cache state is derived from these files."""
import json
import math
from time import perf_counter

from . import layer_result

HOST = ("prepare", "capture", "launch", "process", "accept", "total")
WORKER = ("worker", "input", "backend", "solve", "publish", "preflight", "setup", "worldInit",
          "advance", "submit", "sync", "retrieve", "readback", "contact", "drive", "pin", "output",
          "wait", "stepPeak", "framePeak", "frameP95")
LAYERS = ("layerPrepare", "layerDistance", "layerProbe", "layerWrite")
HOST_FILE = "maya-timing.json"


class Recorder:
    def __init__(self):
        self.origin = self.last = perf_counter()
        self.seconds = {}

    def mark(self, stage):
        now = perf_counter()
        self.seconds[stage] = now - self.last
        self.last = now

    def started(self):
        self.mark("launch")

    def save(self, folder, digest):
        self.mark("accept")
        self.seconds["total"] = self.last - self.origin
        try:
            if not all(k in self.seconds for k in HOST) or not layer_result.digest(digest):
                return
            data = dict(schemaVersion=1, id=folder.name, inputHash=digest, seconds=self.seconds)
            if folder.resolve(strict=True) != folder.parent.resolve(strict=True) / folder.name:
                return
            with (folder / HOST_FILE).open("x", encoding="utf-8") as stream:
                json.dump(data, stream, allow_nan=False)
        except layer_result.ERRORS:
            # Optional data cannot make an already published result fail.
            pass


def _require(ok):
    if not ok:
        raise ValueError("Incomplete or inconsistent timing data")


def _read(folder, name):
    path = folder / name
    _require(path.resolve(strict=True) == folder.parent.resolve(strict=True) / folder.name / name
             and path.is_file())
    with path.open("rb") as stream:
        if name == HOST_FILE:
            data = stream.read(4097)
            _require(len(data) <= 4096)
        else:
            # The final summary follows publication. Never read an unbounded engine log.
            stream.seek(max(0, path.stat().st_size - 65536))
            rows = [line[7:] for line in stream.read(65536).splitlines() if line.startswith(b"timing ")]
            _require(len(rows) == 1)
            data = rows[0]
    doc = json.loads(data.decode("utf-8"))
    _require(isinstance(doc, dict) and type(doc["schemaVersion"]) is int and doc["schemaVersion"] == 1)
    return doc


def _seconds(data, keys):
    values = data["seconds"]
    _require(isinstance(values, dict) and all(
        type(values[k]) in (int, float) and math.isfinite(values[k]) and values[k] >= 0 for k in keys))
    return values


def read(path, doc, joint=None):
    folder = joint.group if joint else path.parent
    digest = joint.mapping["combinedInputHash"] if joint else doc["inputHash"]
    count = doc["vertexCount"] + (joint.peer["vertexCount"] if joint else 0)
    sub = doc["physics"]["substeps"]
    frames = doc["endFrame"] - doc["startFrame"] + 1
    steps = (frames-1) * sub
    data = _read(folder, "worker.log")
    _require(layer_result.digest(digest) and data["inputHash"] == digest
             and data["backend"] == doc["backend"] == "uipc.cuda"
             and data["vertices"] == count and data["frames"] == frames and data["substeps"] == sub)
    _require(isinstance(data["device"], str) and 0 < len(data["device"]) <= 512
             and data["device"].isprintable() and type(data["velocityPrediction"]) is bool
             and data["preconditioner"] in ("mas", "diagonal")
             and data["velocityTolerance"] in (.005, .00025))
    for k in ("vertices", "triangles", "frames", "substeps", "colliders", "colliderTriangles",
              "channels", "peakActiveChannels", "newton", "linearIterations", "lineSearchTrials",
              "overlapSteps", "slowestStep"):
        _require(type(data[k]) is int and 0 <= data[k] < 2**64)
    budget_keys = ("maximumIterations", "peakNewtonIterations", "peakNewtonStep")
    if any(key in data for key in budget_keys):
        settings = doc["physics"].get("solver", {})  # Legacy captures used the standard settings.
        _require(data["velocityTolerance"] == settings.get("velocityTolerance", .005))
        limit = 320 if data["velocityTolerance"] == .00025 else settings.get("newtonLimit", 100)
        _require(all(type(data.get(key)) is int for key in budget_keys)
                 and data["maximumIterations"] == limit
                 and 1 <= data["peakNewtonStep"] <= steps
                 and 1 <= data["peakNewtonIterations"] <= min(limit,data["newton"])
                 and data["newton"] <= steps * data["peakNewtonIterations"])
    _require(data["peakActiveChannels"] <= data["channels"] and data["overlapSteps"] <= steps-(frames-1)
             and 1 <= data["slowestStep"] <= steps and type(data["slowestFrame"]) is int
             and doc["startFrame"] < data["slowestFrame"] <= doc["endFrame"])
    _require((joint and type(data["layerSamples"]) is int and data["layerSamples"] == steps + 1)
             or (not joint and "layerSamples" not in data))
    values = _seconds(data, WORKER + (LAYERS if joint else ()))
    _require(max(values["stepPeak"], values["frameP95"]) <= values["framePeak"] + 1.e-9
             and values["framePeak"] <= values["advance"] + 1.e-8)
    maya = None
    try:
        host = _read(folder, HOST_FILE)
        _require(host["id"] == folder.name and host["inputHash"] == digest)
        keys = HOST + (("verify",) if joint else ())
        durations = _seconds(host, keys)
        _require(math.isclose(sum(durations[k] for k in keys if k != "total"), durations["total"],
                              abs_tol=1.e-6))
        maya = {key: durations[key] for key in keys}
    except layer_result.ERRORS:
        pass
    return data, maya
