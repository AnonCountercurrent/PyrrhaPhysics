"""Compare two separately captured sleeve sequences, including decoded PNGs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import struct
from uuid import uuid4

import numpy as np

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_map_delivery import read
from sleeve_motion_field import TIMES
from sleeve_selection import write


def source(project, reply):
    root = project/"data"/"pyrrha"
    folder = root/"clipMaps"/reply["id"]
    doc = json.loads(checked(folder/"motion.json", reply["batchSha256"]))
    review = doc["review"]
    require(reply["verified"] is True and doc["id"] == reply["id"] and review == reply["report"]
            and doc["reviewSha256"] == reply["reviewSha256"]
            and [row["frame"] for row in doc["frames"]] == TIMES, "Wrong output package")
    base = root/"clipReceivers"/review["receiverId"]
    capture = json.loads(checked(base/"receiver.json", review["receiverSha256"]))
    require(capture["clipSha256"] == review["clipSha256"] and capture["bytesPerFrame"] == 395092
            and [row["frame"] for row in capture["samples"]] == TIMES
            and (base/"receiver.bin").stat().st_size == 395092*len(TIMES), "Wrong receiver")
    return folder, doc["frames"], base, capture["samples"]


def frame(index, current, prior):
    def samples(data):
        folder, rows, base, records = data
        with (base/"receiver.bin").open("rb") as file:
            file.seek(index*395092)
            raw = file.read(395092)
        row = rows[index]
        require(records[index]["sha256"] == sha256(raw).hexdigest()
                and struct.unpack_from("<i", raw)[0] == row["frame"] and row["fileFrame"] == index+1,
                "Frame receipt changed")
        return raw, row, read(folder, row, "normal")

    new, a, ma = samples(current)
    old, b, mb = samples(prior)
    # Compare world points and normals bit-for-bit, then the two tangent axes.
    offset = 4+1702*24+9840*12
    require(new[:offset] == old[:offset], "Geometry or normals changed")
    x, y = (np.frombuffer(buf, "<f4", offset=offset).reshape(2, -1, 3).astype(float)
            for buf in (new, old))
    angles = np.rad2deg(np.arctan2(np.linalg.norm(np.cross(x, y), axis=2),
                                  np.sum(x*y, axis=2))).max(axis=1)
    require(np.isfinite(angles).all(), "Invalid frame")
    for channel in ("risk", "deviation"):
        require(a[channel] == b[channel] and
                np.array_equal(read(current[0], a, channel), read(prior[0], b, channel)),
                "Different "+channel)
    for name, value in a["stats"].items():
        if name not in ("maxFloatErrorDegrees", "minAbsDet"):
            require(value == b["stats"][name], "Risk changed at "+name)
    diff = np.abs(ma.astype(np.int32)-mb)
    return dict(frame=a["frame"], tangent=float(angles[0]), bitangent=float(angles[1]),
                maxCode=int(diff.max()), channels=int(np.count_nonzero(diff)),
                pixels=int(diff.any(axis=2).sum()), sameFile=a["normal"]["sha256"] == b["normal"]["sha256"])


def run(path, digest):
    task = json.loads(checked(path, digest))
    root = path.resolve().parents[2]
    previous = json.loads(checked(root/task["input"], task["sha256"]))
    current, prior = task["result"], previous["verify"]
    a, b = current["report"], prior["report"]
    require(task["regenerate"] and task["inspection"]["report"] == a
            and task["reopenedSamplesSha256"] == a["samplesSha256"]
            and a == dict(b, receiverId=a["receiverId"], receiverSha256=a["receiverSha256"],
                          samplesSha256=a["samplesSha256"]), "Source or review mismatch")
    first = source(root, current)
    second = source(root, prior)
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda i:frame(i, first, second), range(len(TIMES))))
    summary = {key:sum(row[key] for row in rows) for key in ("pixels", "channels", "sameFile")}
    summary.update({key:max(row[key] for row in rows) for key in ("maxCode", "tangent", "bitangent")})
    summary["worst"] = max((row["pixels"], row["frame"]) for row in rows)
    summary["total"] = len(TIMES)*1024*1024
    result = dict(version=1, task=digest, new=current["batchSha256"], original=prior["batchSha256"],
                  summary=summary, frames=rows)
    require(summary["maxCode"] <= 1 and max(summary["tangent"], summary["bitangent"]) < .00006,
            "Reopen variability exceeds the component and direction bounds")
    folder = root/"data"/("sleeve-reopen-"+uuid4().hex[:8])
    folder.mkdir()
    print(summary)
    print(folder.name, write(folder/"comparison.json", result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    run(**vars(parser.parse_args()))
