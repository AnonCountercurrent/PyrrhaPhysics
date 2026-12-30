"""Discover a failed group once and bind review to its two original captures."""
from hashlib import sha256
import json

from . import failure, layer_result, scene
from .failure import integer, number, require


def _request(directory):
    path = directory / "pair.json"
    require(layer_result.valid_id(directory.name) and path.stat().st_size <= 16384)
    require(path.resolve(strict=True) == directory.parent.resolve() / directory.name / path.name)
    raw = path.read_bytes()
    doc = json.loads(raw)
    probe = "probe" in doc
    require(set(doc) == {"groupId", "schemaVersion", "members"} | ({"probe"} if probe else set()))
    version = doc["schemaVersion"]
    require(doc["groupId"] == directory.name and integer(version, 1, 4))
    require(version == 3 or version == (2 if probe else 1))
    if probe:
        require(isinstance(doc["probe"], dict))
    items = doc["members"]
    require(isinstance(items, list) and len(items) == 2)
    for item in items:
        require(set(item) == {"clothId", "jobId", "inputHash", "topologyHash"})
        require(layer_result.valid_id(item["jobId"]) and isinstance(item["clothId"], str) and item["clothId"])
        require(layer_result.digest(item["inputHash"]) and layer_result.digest(item["topologyHash"]))
    require(len({directory.name, items[0]["jobId"], items[1]["jobId"]}) == 3)
    require(items[0]["clothId"] != items[1]["clothId"])
    return sorted(items, key=lambda m: m["clothId"]), sha256(raw).hexdigest()


def discover(directory, uid):
    """Status-only entries also matter for a failure before the first solver step."""
    try:
        if (directory / "complete.json").exists() or (directory / "mapping.json").exists():
            return None
        items, checksum = _request(directory)
        own, = (item for item in items if item["clothId"] == uid)
        if any((directory.parent / m["jobId"] / "result.json").exists() for m in items):
            return None
        return failure.candidate(directory, uid, own["inputHash"], checksum)
    except failure.ERRORS:
        return None


def address(info, face):
    jobs = info["members"]
    index = int(face >= jobs[1]["faceBase"])
    local = face - jobs[index]["faceBase"]
    require(integer(local, 0, jobs[index]["faceCount"]))
    return index, local


class Capture:
    def __init__(self, directory, entry):
        self.root = directory.parent
        self.group = directory
        self.entry = entry
        if discover(directory, entry.cloth) != entry:
            raise ValueError(failure.CHANGED)
        self.items, checksum = _request(directory)
        require(checksum == entry.request_hash)
        self.folders = [self.root / m["jobId"] for m in self.items]
        self.paths = [directory / "pair.json", directory / "status.json"]
        for folder in self.folders + [directory / "simulation"]:
            self.paths.extend([folder / "job.json", folder / "worker.log"])
            self.paths.extend(sorted((folder / "input").glob("*.bin")))
        self.check_paths()
        self.docs = [scene.read_json(folder / "job.json") for folder in self.folders]
        for item, doc in zip(self.items, self.docs):
            require(all(doc[k] == v for k, v in item.items()))
        self.state = scene.read_json(directory / "status.json")

    def check_paths(self):
        # Maya can open a Unicode project using its short Windows alias.
        project = self.root.parent.parent
        resolved = project.resolve(strict=True)
        require(all(p.resolve(strict=True) == resolved / p.relative_to(project) for p in self.paths))

    def stamps(self):
        if (any((self.group / key).exists() for key in ("complete.json", "mapping.json", "cancel.request"))
                or any((folder / "result.json").exists() for folder in self.folders)):
            raise ValueError(failure.CHANGED)
        return tuple(failure.stamp(p) for p in self.paths)

    def validate(self, event, doc, state):
        info = event["layers"]
        require(info["requestSha256"] == self.entry.request_hash)
        require(self.state["phase"] == "failed" and self.state["message"] == self.entry.message)
        for field in ("completed", "total"):
            require(self.state[field] == state[field])
        jobs = layer_result.ranges(info, self.group.name)
        require(info["combinedInputHash"] == doc["inputHash"])
        require(info["combinedTopologyHash"] == doc["topologyHash"])
        require(doc["jobId"] == "simulation" and doc["physics"]["selfContact"] is True)
        params = doc["physics"]
        if info["schemaVersion"] == 2:
            require(layer_result.material(params) == jobs[0]["material"])
            require(params["secondMaterial"] == dict(jobs[1]["material"], faceBase=jobs[1]["faceBase"],
                                                      vertexBase=jobs[1]["vertexBase"]))
            for src, job in zip(self.docs, jobs):
                require(layer_result.material(src["physics"]) == job["material"])
                require(layer_result.friction(src["physics"]) == job.get("friction", {}))
            for body in params.get("colliders", []):
                require(body["friction"] == jobs[0]["friction"][body["id"]])
                require(body.get("secondFriction", body["friction"]) == jobs[1]["friction"][body["id"]])
        else:
            require("secondMaterial" not in params)
            number(info["thickness"], params["material"]["thickness"])
        for item, member, source in zip(self.items, jobs, self.docs):
            require(all(member[k] == v for k, v in item.items()))
            require(member["vertexCount"] == source["vertexCount"])
            require(member["faceCount"] == source["triangles"]["shape"][0])
            require(member["channelCount"] == len(source["physics"].get("drives", ())))
            for field in ("startFrame", "endFrame", "fps"):
                require(source[field] == info[field] == doc[field])
        for name, count in (("vertex", doc["vertexCount"]), ("face", doc["triangles"]["shape"][0]),
                            ("channel", len(doc["physics"].get("drives", ())))):
            require(sum(job[name + "Count"] for job in jobs) == count)
        failure_data = event["failure"]
        first = failure_data["colliders"][failure_data["failedIndex"]]
        for mode in ("target", "proxy"):
            i, local = address(info, first[mode]["clothFace"])
            require(integer(info[mode]["member"], 0, 2) and integer(info[mode]["face"], 0, jobs[i]["faceCount"]))
            require(info[mode] == dict(member=i, face=local))
        gap = info["gap"]
        number(gap["mm"])
        for job, key in zip(jobs, ("firstFace", "secondFace")):
            require(integer(gap[key], 0, job["faceCount"]))
