"""Compare rebuilt small hem shots by semantic channel, independent of random Maya UUIDs."""
from pathlib import Path
import argparse
import json
import math
import statistics
import struct

from hem_metrics import Shot, separation_mm, xyz


def samples(data, stride, offset, count):
    for begin in range(offset, len(data), stride):
        yield data[begin:begin+count]


def bodies(meta, shot):
    mesh, motion = shot.read("colliderTriangles"), shot.read("motion")
    stride = sum(12*c["vertexCount"] for c in shot.p["colliders"])
    start = face = 0
    output = {}
    for c in shot.p["colliders"]:
        name = meta["colliders"][c["id"]]
        size, triangles = 12*c["vertexCount"], 12*c["faceCount"]
        assert name not in output
        output[name] = (mesh[face:face+triangles], b"".join(samples(motion,stride,start,size)),
                        c["radius"], c["strength"], c.get("friction", 0.35))
        face += triangles
        start += size
    assert face == len(mesh) and len(motion) == stride*(shot.steps+1)
    return output


def controls(meta, shot):
    roles = {meta["grip"]: "left", meta["other"]: "right", "follow": "follow"}
    streams = {}
    strengths = shot.read("strengths")
    count = len(shot.p["drives"])
    assert len(strengths) == 4*count*(shot.steps+1)
    for i, channel in enumerate(shot.p["drives"]):
        role = roles[channel["id"]]
        streams[role] = (b"".join(samples(strengths, 4*count, i*4, 4)), channel["bindFrame"])
    points = {(roles[node], v): i for (node,v),i in shot.offsets.items()}
    return streams, points


def distances(before, after, count, frames):
    assert len(before) == len(after) == 12*count*frames
    distances = [separation_mm(x,y) for x,y in zip(
        struct.iter_unpack("<fff",before),struct.iter_unpack("<fff",after))]
    assert all(math.isfinite(d) for d in distances)
    index = distances.index(max(distances))
    ordered = sorted(distances)
    return dict(peak_mm=distances[index], peak_frame=index//count, peak_vertex=index%count,
                p95_mm=ordered[math.ceil(len(ordered)*0.95)-1],
                p99_mm=ordered[math.ceil(len(ordered)*0.99)-1],
                rms_mm=math.sqrt(statistics.mean(v*v for v in distances)),
                over_mm=sum(d>1 for d in distances), total=len(distances))


def compare(project, earlier, current, key, replays):
    a, b = [Shot(project/"cache"/"pyrrha"/m["versions"][key]["job"]) for m in (earlier, current)]
    assert a.n == b.n and a.steps == b.steps
    for source in ("samples","triangles"):
        assert a.read(source) == b.read(source), source
    for attr in ("material","fixedWorldVertices","gravityY","driveFrequencyRadPerSec","initialVelocity"):
        assert a.p[attr] == b.p[attr]
    assert a.p.get("selfContact", True) == b.p["selfContact"]
    assert bodies(earlier, a) == bodies(current, b)
    curves, old = controls(earlier, a)
    new_curves, new = controls(current, b)
    assert curves == new_curves and set(old) == set(new)
    targets, weights = {}, {}
    for pair, i in old.items():
        j = new[pair]
        # Brush falloff depends on the visible pose at the bind frame.
        weights[pair[0]] = max(weights.get(pair[0], 0), abs(a.weights[i]-b.weights[j]))
        deviation = max(separation_mm(xyz(a.targets, t*len(old)+i),
                                      xyz(b.targets, t*len(new)+j)) for t in range(a.steps+1))
        targets[pair[0]] = max(targets.get(pair[0], 0), deviation)
    assert targets["follow"] == weights["follow"] == 0
    data = dict(target_mm=targets, weight_delta=weights, output=distances(a.positions,b.positions,b.n,121), repeats=[])
    if key == "lift":
        for folder in replays:
            summary = json.loads((folder/"summary.json").read_text())
            for name, case in summary.items():
                assert case["exit_code"] == 0 and case["input_hash"] == b.doc["inputHash"]
                poses = (folder/name/"poses.bin").read_bytes()
                diff = distances(b.positions, poses, b.n, 121)
                diff["settings"] = case["settings"]
                diff["max_hem_height_mm"] = max(1000*abs(statistics.mean(
                    xyz(poses,t*b.n+i)[1]-b.point(t,i)[1] for i in current["hem"])) for t in range(121))
                data["repeats"].append(diff)
    return data


def run(project, earlier, current, output, replays):
    first, second = [json.loads((project/"data"/label/"demo.json").read_text(encoding="utf-8"))
                     for label in (earlier,current)]
    assert first["verified"] and second["verified"]
    result = {key: compare(project,first,second,key,replays) for key in second["versions"]}
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    for key, metrics in result.items():
        print(key,metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("earlier")
    parser.add_argument("current")
    parser.add_argument("output", type=Path)
    parser.add_argument("--replays", nargs="+", type=Path, default=[])
    run(**vars(parser.parse_args()))
