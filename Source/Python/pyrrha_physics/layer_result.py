"""Read the shared receipt for schema 7. Explicit Maya attachment verifies all positions."""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from typing import NamedTuple

from maya import cmds

from . import scene
from .i18n import tr
from .subframes import frame_at


ERRORS = (OSError, RuntimeError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError)


def require(ok, reason=None):
    if not ok:
        raise ValueError(reason or tr("联合版本的两份记录不一致。"))


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{32}", value))


def digest(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{64}", value))


def _direct(root, path):
    expected = root.resolve(strict=True) / path.relative_to(root)
    require(path.resolve(strict=True) == expected and path.is_file(), tr("联合缓存路径被重定向。"))


def _document(root, path):
    _direct(root, path)
    require(path.stat().st_size <= 128 * 1024 * 1024, tr("联合清单过大。"))
    data = path.read_bytes()
    doc = json.loads(data.decode("utf-8"))
    require(isinstance(doc, dict))
    return doc, sha256(data).hexdigest()


def _minimum(info, axis, low, high, entries, thickness):
    require(isinstance(info, dict) and type(info[axis]) is int and low <= info[axis] <= high)
    gap = info["distance"]
    require(type(gap) in (int, float) and math.isfinite(gap) and gap >= thickness - .000001)
    for key, member in zip(("firstFace", "secondFace"), entries):
        require(type(info[key]) is int and 0 <= info[key] < member["faceCount"])


def material(settings):
    values = settings["material"]
    keys = ("arealDensity", "thickness", "stretch", "shear", "bending")
    require(isinstance(values, dict) and set(values) - {"bendPlasticity"} == set(keys))
    require(all(type(values[k]) in (float, int) and math.isfinite(values[k]) and values[k] > 0 for k in keys))
    return {k: values[k] for k in keys}


def friction(settings):
    bodies = settings.get("colliders", ())
    result = {}
    for body in bodies:
        value = body["friction"]
        require(type(value) in (float, int) and math.isfinite(value) and value >= 0)
        require(body["id"] not in result and "secondFriction" not in body)
        result[body["id"]] = value
    return result


def shared_bodies(settings):
    return [{k: v for k, v in body.items() if k != "friction"} for body in settings.get("colliders", ())]


def ranges(data, group):
    """Ranges are identical for a published mapping and a reconstructed failed pair."""
    version = data["schemaVersion"]
    require(type(version) is int and version in (1, 2) and data["groupId"] == group)
    require(digest(data["combinedInputHash"]) and digest(data["combinedTopologyHash"]))
    entries = data["members"]
    require(isinstance(entries, list) and len(entries) == 2 and all(isinstance(m, dict) for m in entries))
    for item in entries:
        require(valid_id(item["jobId"]) and isinstance(item["clothId"], str) and item["clothId"])
        require(digest(item["inputHash"]) and digest(item["topologyHash"]))
    require(entries[0]["clothId"] < entries[1]["clothId"])
    require(len({group, entries[0]["jobId"], entries[1]["jobId"]}) == 3)
    for kind, floor in (("vertex", 3), ("face", 1), ("channel", 0)):
        base = 0
        for item in entries:
            count = item[kind + "Count"]
            require(type(count) is int and count >= floor and type(item[kind + "Base"]) is int)
            require(item[kind + "Base"] == base)
            base += count
    start, end = data["startFrame"], data["endFrame"]
    require(type(start) is int and type(end) is int and 1 <= end - start < 1000000)
    require(math.isfinite(data["fps"]) and data["fps"] > 0)
    gap, thickness = data["initialGap"], data["thickness"]
    require(math.isfinite(gap) and math.isfinite(thickness) and gap > thickness > 0)
    if version == 2:
        a, b = (material(entry) for entry in entries)
        require(a == entries[0]["material"] and b == entries[1]["material"])
        x, y = (entry.get("friction", {}) for entry in entries)
        require(isinstance(x, dict) and isinstance(y, dict) and x.keys() == y.keys())
        require(all(type(v) in (int, float) and math.isfinite(v) and v >= 0
                    for values in (x, y) for v in values.values()))
        require(a != b or x != y)
        require(thickness == .5 * (a["thickness"] + b["thickness"]))
    else:
        require(all("material" not in entry and "friction" not in entry for entry in entries))
    return entries


def _mapping(data, group):
    entries = ranges(data, group)
    start, end, thickness = data["startFrame"], data["endFrame"], data["thickness"]
    require(digest(data["gapHash"]))
    _minimum(data["minimum"], "frame", start, end, entries, thickness)
    if any(name in data for name in ("stepHash", "stepSamples", "stepMinimum", "substeps")):
        sub = data["substeps"]
        require(type(sub) is int and 1 <= sub <= 128)
        count = (end - start) * sub + 1
        require(data["stepSamples"] == count)
        require(digest(data["stepHash"]))
        _minimum(data["stepMinimum"], "step", 0, count - 1, entries, thickness)
        require(data["stepMinimum"]["distance"] <= data["minimum"]["distance"])
    return entries


def _check(path, doc, other, mapping, checksum, index):
    current, peer = mapping["members"][index], mapping["members"][1-index]
    for key in ("jobId", "clothId", "topologyHash", "inputHash", "vertexCount"):
        require(doc[key] == current[key])
    for key in ("startFrame", "endFrame", "fps"):
        require(doc[key] == mapping[key])
    info = doc["layers"]
    require(doc["schemaVersion"] == 7 and isinstance(info, dict))
    schema = info["memberSchema"]
    require(type(schema) is int and schema in (5, 6, 10) and type(info["index"]) is int)
    require(info == dict(index=index, memberSchema=schema, groupId=mapping["groupId"],
                         peerJob=peer["jobId"], mappingHash=checksum,
                         combinedInputHash=mapping["combinedInputHash"]))
    require(schema == other["layers"]["memberSchema"] and doc["backendVersion"] == other["backendVersion"])
    p, q = doc["physics"], other["physics"]
    require(isinstance(p, dict) and isinstance(q, dict))
    require(p["selfContact"] is True and "secondMaterial" not in p and "initialization" not in p)
    if mapping["schemaVersion"] == 2:
        require(material(p) == current["material"])
        require(friction(p) == current.get("friction", {}) and shared_bodies(p) == shared_bodies(q))
        require(p["material"].get("bendPlasticity") == q["material"].get("bendPlasticity"))
    else:
        require(p["material"] == q["material"] and p["material"]["thickness"] == mapping["thickness"])
        require(p.get("colliders") == q.get("colliders"))
    for key in ("substeps", "gravityY", "solver"):
        require(p.get(key) == q.get(key))
    require(("subframePositions" in doc) == ("subframePositions" in other))
    require(p["substeps"] == mapping.get("substeps", p["substeps"]))
    require(len(p.get("drives", ())) == current["channelCount"])
    require(digest(doc["outputHash"]) and len(doc["frameHashes"]) == doc["endFrame"]-doc["startFrame"]+1)
    _direct(path.parent.parent, path.parent / "output" / "positions.bin")
    scene.validate_summary(path, doc, current["clothId"], schema)


class Record(NamedTuple):
    path: Path
    doc: dict
    peer: dict
    mapping: dict

    @property
    def group(self):
        return self.path.parent.parent / self.mapping["groupId"]

    @property
    def fingerprints(self):
        return {m["clothId"]: m["inputHash"] for m in self.mapping["members"]}

    def matches(self, fingerprints):
        if not fingerprints or not all(uid in fingerprints for uid in self.fingerprints):
            return None
        return all(fingerprints[uid] == value for uid, value in self.fingerprints.items())

    def garments(self):
        """Resolve in requested order, ignoring parameter edits when replaying old versions."""
        names = []
        for doc in (self.doc, self.peer):
            matches = cmds.ls(doc["clothId"], type="pyrCloth", long=True) or []
            require(len(matches) == 1, tr("缺少联合版本中的一件衣服。"))
            info = scene.validation_info(cmds.pyrValidate(cloth=matches[0]))
            require(info["clothId"] == doc["clothId"] and info["topologyHash"] == doc["topologyHash"],
                    tr("{} 的拓扑或身份与联合版本不符。").format(matches[0]))
            names.append(matches[0])
        return tuple(names)

    def drive_table(self):
        """Resolve the combined table in solver order and retain each local address."""
        docs = (self.doc, self.peer)
        channels = []
        for owner,doc in sorted(enumerate(docs), key=lambda entry:entry[1]["layers"]["index"]):
            index = doc["layers"]["index"]
            member = self.mapping["members"][index]
            drives = doc["physics"].get("drives", [])
            require(len(channels) == member["channelBase"] and len(drives) == member["channelCount"])
            seen = set()
            for j,source in enumerate(drives):
                uid,kind,count = source["id"], source["kind"], source["pointCount"]
                require(isinstance(uid,str) and uid and uid not in seen)
                require(kind in ("grab","pin","follow","attach","goal","surface","hold"))
                require(type(count) is int and 0 < count <= member["vertexCount"])
                seen.add(uid)
                # The worker compiles Follow to a driven attachment. IDs are
                # local channel ordinals, independent of Maya selection order.
                channels.append(dict(id="layer{}_{:03d}".format(index,j),
                                     kind="attach" if kind=="follow" else kind,
                                     pointCount=count, original=source, owner=owner,
                                     base=member["vertexBase"], vertices=member["vertexCount"]))
        parent = self.group/"simulation"
        if channels:
            _direct(self.group.parent,parent/"drives.csv")
        return parent,channels

    def closest(self):
        data = self.mapping
        info = data.get("stepMinimum", data["minimum"])
        frame = (frame_at(data["startFrame"], info["step"], data["substeps"])
                 if "step" in info else info["frame"])
        faces = (info["firstFace"], info["secondFace"])
        if self.doc["layers"]["index"] == 1:
            faces = tuple(reversed(faces))
        return dict(frame=frame, faces=faces, gapMm=info["distance"]*1000,
                    requiredMm=data["thickness"]*1000, step=info.get("step"))


def record(path, cloth_id):
    path = Path(path)
    root = path.parent.parent
    require(path.name == "result.json" and root.name == "pyrrha" and root.parent.name == "cache")
    require(valid_id(path.parent.name))
    doc, own = _document(root, path)
    require(doc["schemaVersion"] == 7 and doc["clothId"] == cloth_id and doc["jobId"] == path.parent.name)
    tag = doc["layers"]
    require(isinstance(tag, dict) and valid_id(tag["groupId"]) and valid_id(tag["peerJob"]))
    group = root / tag["groupId"]
    receipt, _ = _document(root, group / "complete.json")
    mapping, checksum = _document(root, group / "mapping.json")
    require(checksum == tag["mappingHash"])
    _mapping(mapping, group.name)
    other = root / tag["peerJob"] / "result.json"
    peer, partner = _document(root, other)
    index = tag["index"]
    require(type(index) is int and index in (0, 1))
    checks = [own, partner] if index == 0 else [partner, own]
    require(receipt == dict(schemaVersion=1, groupId=group.name, mappingHash=checksum, results=checks),
            tr("共同完成记录与两件结果不符。"))
    _check(path, doc, peer, mapping, checksum, index)
    _check(other, peer, doc, mapping, checksum, 1-index)
    return Record(path, doc, peer, mapping)
