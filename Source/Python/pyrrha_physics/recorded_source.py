"""Mounted physical job and optional joint peer, shared across inspections."""
from pathlib import Path

from maya import cmds
from . import layer_result, motion, scene
from .i18n import tr
from .locate import node_name
from .review_process import ERRORS


def mount_state(cloth):
    cache = scene.cache_for(cloth)
    return (cache,) + tuple(cmds.getAttr(cache + "." + name) for name in
                            ("enabled", "manifestPath", "boundClothId", "boundOutputHash",
                             "boundSubstepHash", "layerGroup"))


def _files(directory):
    yield directory / "job.json"
    yield directory / "result.json"
    for key in ("samples", "triangles", "motion", "colliderTriangles", "driveVertices",
                "driveWeights", "strengths", "targets", "slideNormals"):
        yield directory / "input" / (key + ".bin")
    for key in ("positions", "substeps", "contact"):
        yield directory / "output" / (key + ".bin")


def _stamp(path):
    try:
        return motion._stamp(path)
    except FileNotFoundError:
        return None


class RecordedSource(motion.MountedSource):
    stale = "检查结果已变化，请重新检查。"

    def __init__(self):
        self.files = ()
        super().__init__(allow_single=True)
        paths = list(_files(self.path.parent))
        layer = self.document.get("layers")
        if layer:
            root = self.path.parent.parent
            paths.extend(_files(root / layer["peerJob"]))
            paths.extend(root / layer["groupId"] / name for name in ("mapping.json", "complete.json"))
        self.files = tuple(paths)
        self.recorded = tuple(map(_stamp, self.files))
        self.verify()

    def verify_peer(self, cloth, info):
        # Bind both *displayed* members to the verified receipt. A matching
        # directory suffix or group alone cannot identify the displayed output.
        if "layers" not in self.document:
            raise ValueError(tr(self.stale))
        peer = layer_result.record(self.path, self.identity).peer
        cache, enabled, path, owner, output, substeps, group = mount_state(cloth)
        result = info["result"]
        if not (enabled and Path(path or "") == Path("cache", "pyrrha", peer["jobId"], "result.json")
                and owner == info["clothId"] == peer["clothId"]
                and info["topologyHash"] == peer["topologyHash"] and output == peer["outputHash"]
                and (substeps or "") == peer.get("subframePositions", {}).get("indexHash", "")
                and group == self.document["layers"]["groupId"]
                and cmds.isConnected(cache+".outMesh", result+".inMesh")
                and cmds.isConnected(result+".message", cache+".resultShape")
                and cmds.getAttr(cache+".outStatus") == "cache"):
            raise ValueError(tr(self.stale))

    def current(self):
        if not super().current():
            return False
        try:
            cache = node_name(self.cache)
            return ((cmds.getAttr(cache+".boundSubstepHash") or "") ==
                    self.document.get("subframePositions", {}).get("indexHash", "")
                    and (cmds.getAttr(cache+".layerGroup") or "") ==
                    self.document.get("layers", {}).get("groupId", "")
                    and (not self.files or self.recorded == tuple(map(_stamp, self.files))))
        except ERRORS:
            return False
