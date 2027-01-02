"""Independent verifier for a native window probe. Never read an unsealed trial in Maya."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import struct

import numpy as np

from force_audit import barrier_force, blend, coefficients, length, resistance_from_log
from grip_window import features_by_position
from study_trace import capture, published_steps, read_json, require, stream

POINT = np.dtype([("x", "<f4", 3), ("aim", "<f4", 3), ("face", "<u4"), ("targetFace", "<u4"),
                  ("triangle", "<f4", (3, 3)), ("bary", "<f8", 3),
                  ("gap", "<f8"), ("targetGap", "<f8"), ("normal", "<f8"), ("tangent", "<f8"),
                  ("ambiguous", "<i4"), ("targetAmbiguous", "<i4"), ("side", "<i4"),
                  ("segment", "<u4"), ("increment", "<f8", 2), ("status", "S16")])
FEATURE = np.dtype([("primitive", "<i4"), ("ids", "<i4", 4), ("p", "<f8", (4, 3))])


def samples(data, n, lo, hi, total):
    """Rows are indexed by accepted position, followed by the next update's frozen set."""
    poses = []
    events = []
    known = set()
    cursor = 0
    require(1 <= n and 0 <= lo <= hi <= total and hi-lo < 4096
            and n*(hi-lo+1) <= 1000000, "Excessive diagnostic range")
    for k in range(lo, hi+1):
        require(cursor + 16 + n*POINT.itemsize <= len(data), "Truncated window")
        step, strength = struct.unpack_from("<if", data, cursor)
        require(step == k and 0 <= strength <= 1, "Pose out of order")
        points = np.frombuffer(data, POINT, n, cursor+8)
        cursor += 8 + n*POINT.itemsize
        update, count = struct.unpack_from("<ii", data, cursor)
        cursor += 8
        poses.append((k, strength, points))
        if k == total:
            require(update == count == -1, "Inferred support without the following update")
            continue
        require(update == k+1 and 0 <= count <= 262144
                and cursor + count*FEATURE.itemsize <= len(data), "Missing or shifted frozen set")
        known.add(k)
        if count:
            records = np.frombuffer(data, FEATURE, count, cursor)
            events.append((update, records))
        cursor += count*FEATURE.itemsize
    require(cursor == len(data), "Trailing observation")
    return poses, events, known


def contacts(events, patch, cloth, proxy, thickness, body, kappa, second):
    """Use the signed weights of the finite feature, including its edge mollifier."""
    if not events:
        return []
    result = []
    rest = np.vstack([cloth, proxy]).astype(float)
    records = np.concatenate([r for _, r in events])
    update = np.repeat([i for i, _ in events], [len(r) for _, r in events])
    require(np.all(np.isin(records["primitive"], range(4))) and np.isfinite(records["p"]).all(),
            "Bad frozen feature")
    for prim, count in enumerate((4, 4, 3, 2)):
        use = records["primitive"] == prim
        part = records[use]
        if not len(part):
            continue
        ids, x = part["ids"], part["p"]
        a = ids[:, :count]
        require(np.all((0 <= a) & (a < len(rest))) and np.all(ids[:, count:] == -1)
                and np.isin(a, patch).any(axis=1).all(), "Invalid owner or patch")
        split = 2 if prim == 1 else 1
        owner = a < len(cloth)
        require(np.all(np.diff(np.sort(a, axis=1), axis=1) > 0), "Duplicate stencil vertex")
        require((owner[:, :split] == owner[:, :1]).all()
                and (owner[:, split:] != owner[:, :1]).all(), "Mixed contact primitive")
        material = thickness
        friction = body["friction"]
        if second:
            block = a >= second["vertexBase"]
            require(np.all((block & owner).any(axis=1) == (block | ~owner).all(axis=1)),
                    "Feature crosses material blocks")
            if min(patch) >= second["vertexBase"]:
                material = second["thickness"]
                friction = body.get("secondFriction", friction)
        w, ratio = coefficients(x, rest[ids], prim)
        d = length(blend(w, x))
        load = barrier_force(d, body["radius"] + material*.5, kappa)
        require(np.isfinite(w).all() and np.isfinite(ratio).all() and np.isfinite(load).all(),
                "Undefined normal weight")
        result.append(dict(step=update[use], ids=ids, primitive=part["primitive"],
                           weights=w, ratio=ratio, load=load, limit=friction*load*(ratio >= 1),
                           body=np.zeros(len(part), int), coordinates=x))
    return result


def digest(path):
    hasher = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            hasher.update(block)
    return hasher.hexdigest()

def member_data(group, sim, q, head, job):
    """Resolve the selected member only after validating BOTH publications."""
    if group == sim:
        z = capture(sim)
        return z, 0, head["channel"], [sim]
    marker = read_json(group/"complete.json")
    pair = read_json(group/"pair.json")
    mapping = read_json(group/"mapping.json")
    require(len(mapping["members"]) == len(marker["results"]) == len(pair["members"]) == 2
            and marker["mappingHash"] == digest(group/"mapping.json")
            and marker["groupId"] == group.name == pair["groupId"] == mapping["groupId"]
            and mapping["combinedInputHash"] == job["inputHash"] == q["input"]
            and mapping["combinedTopologyHash"] == q["topology"], "Wrong joint completion")
    match = None
    roots = []
    vertices = channels = 0
    for i, m in enumerate(mapping["members"]):
        name = m["jobId"]
        require(name and Path(name).name == name and name not in (".", ".."), "Invalid job path")
        root = group.parent/name
        roots.append(root)
        result = read_json(root/"result.json")
        info = result["layers"]
        require(digest(root/"result.json") == marker["results"][i]
                and info["groupId"] == group.name and info["mappingHash"] == marker["mappingHash"]
                and info["index"] == i and info["peerJob"] == mapping["members"][1-i]["jobId"]
                and info["combinedInputHash"] == q["input"], "Invalid member result")
        z = capture(root)
        require(all(pair["members"][i][k] == m[k] == z.job[k] == result[k]
                    for k in ("jobId", "clothId", "inputHash", "topologyHash"))
                and m["vertexBase"] == vertices and m["vertexCount"] == z.job["vertexCount"]
                and m["channelBase"] == channels
                and m["channelCount"] == len(z.job["physics"].get("drives", [])), "Member mismatch")
        if channels <= head["channel"] < channels + m["channelCount"]:
            match = z, vertices, head["channel"]-channels
        vertices += m["vertexCount"]
        channels += m["channelCount"]
    require(vertices == job["vertexCount"] and channels == len(job["physics"]["drives"])
            and match is not None, "Missing member")
    return (*match, roots)


def verify_poses(z, head, job, sim, poses, base, local_channel):
    q = head["request"]
    bi, ch = head["body"], head["channel"]
    ids = np.asarray(head["vertices"], dtype=int)
    p = job["physics"]
    body = p["colliders"][bi]
    f = job["driveStreams"]
    index = stream(sim, f["indices"], "<u4")
    weights = stream(sim, f["weights"])
    strengths = stream(sim, f["strengths"])
    targets = stream(sim, f["targets"])
    first = sum(d["pointCount"] for d in p["drives"][:ch])
    r = np.arange(first, first+p["drives"][ch]["pointCount"])
    r = r[(weights[r] > 0) & ~np.isin(index[r], p.get("fixedWorldVertices", []))]
    local = ids - base
    require(np.array_equal(ids, index[r]) and np.all(np.diff(ids) > 0)
            and np.all((0 <= local) & (local < z.cloth.shape[1])), "Invalid patch")
    channel, vi, w, g, aim = list(z.drives())[local_channel]
    used = (w > 0) & ~np.isin(vi, z.job["physics"].get("fixedWorldVertices", []))
    require(channel["kind"] == "grab" and np.array_equal(vi[used], local)
            and np.array_equal(w[used], weights[r])
            and np.array_equal(g, strengths[z.steps, ch])
            and np.array_equal(aim[:, used], targets[z.steps][:, r])
            and z.job["physics"]["colliders"][bi]["id"] == body["id"], "Wrong member channel")
    result = read_json(z.root/"result.json")
    dense = None
    if "subframePositions" in result:
        dense = published_steps(result, (z.root/"output/substeps.bin").read_bytes(), z.cloth)
    counts = [b["vertexCount"] for b in p["colliders"]]
    start = sum(counts[:bi])
    goal = stream(sim, job["motion"])[:, start:start+counts[bi]]
    second = p.get("secondMaterial")
    material = second if second and min(ids) >= second["vertexBase"] else p["material"]
    radius = body["radius"] + material["thickness"]*.5
    for k, strength, points in poses:
        require(strength == strengths[k, ch] and np.array_equal(points["aim"], targets[k, r])
                and np.isfinite(points["x"]).all() and np.isfinite(points["gap"]).all(),
                "Drive mismatch or invalid position")
        face = z.faces[bi][points["face"]]
        triangle = points["triangle"]
        if not k % p["substeps"]:
            t = k//p["substeps"]
            require(np.array_equal(points["x"], z.cloth[t, local])
                    and np.array_equal(goal[k], z.target[bi][t])
                    and np.array_equal(triangle, z.observed[bi][t, face]), "Frame mismatch")
        if dense is not None:
            require(np.array_equal(points["x"], dense[k, local]), "Substep mismatch")
        bary = points["bary"]
        closest = blend(bary, triangle)
        require(np.max(abs(bary.sum(axis=1)-1)) < 1.e-10 and np.min(bary) > -1.e-9
                and np.max(abs(length(points["x"]-closest) - radius - points["gap"])) < 1.e-10,
                "Invalid material projection")
        ambiguous = points["ambiguous"] != 0
        require(np.isnan(points["normal"][ambiguous]).all() and np.isnan(points["tangent"][ambiguous]).all(),
                "Ambiguous material point has a yield value")
        valid = np.isfinite(points["normal"])
        delta = closest - blend(bary, goal[k,face])
        yield_length = np.hypot(points["normal"], points["tangent"])
        require(np.allclose(yield_length[valid], length(delta[valid]), rtol=0, atol=1.e-10),
                "Proxy correspondence error")
    rest = stream(sim, job["samples"])[p["restFrame"]-job["startFrame"]]
    return rest, goal[0]


def confirmed_kappa(log):
    lines = log.read_bytes().splitlines()
    require(any(b"Contact default kappa " in line and b" is clamped to [" in line
                for line in lines), "Missing explicit effective stiffness")
    return resistance_from_log(log)


def inspect(trial, seal=False):
    """Create one completion receipt, or demand an exact match on every read."""
    receipt = trial/"window.json"
    trial = trial.resolve()
    if not seal:
        require(receipt.is_file(), "No completed window")
    report = read_json(trial/"trial.json")
    require(report["worker"] == "PyrrhaWindowProbe" and report["rc"] == 0, "Unsuccessful run")
    manifest = (trial/report["manifest"]).resolve()
    require(manifest.is_relative_to(trial.resolve()) and manifest.name in ("pair.json", "job.json"),
            "Invalid manifest")
    group = manifest.parent
    status = read_json(group/"status.json")
    require(status["phase"] == "complete" and status["completed"] == status["total"]
            and not (group/"cancel.request").exists(), "No verified result")
    sim = group/"simulation" if manifest.name == "pair.json" else group
    raw = sim/"window.pending"
    require(raw.stat().st_size <= 256*1024*1024, "Oversized window")
    data = raw.read_bytes()
    header, buf = data.split(b"\n", 1)
    head = json.loads(header)
    job = read_json(sim/"job.json")
    p = job["physics"]
    q = read_json(trial/"request.json")
    body = p["colliders"][head["body"]]
    drive = p["drives"][head["channel"]]
    sub = p["substeps"]
    total = (job["endFrame"]-job["startFrame"])*sub
    ids = head["vertices"]
    require(head["version"] == q["schema"] == 1 and q == head["request"]
            and head["substeps"] == sub and head["fps"] == job["fps"]
            and head["firstFrame"] == job["startFrame"] and head["endFrame"] == job["endFrame"]
            and q["input"] == job["inputHash"] and q["topology"] == job["topologyHash"]
            and q["body"] == body["id"] and q["grab"] == drive["id"] and drive["kind"] == "grab",
            "Wrong diagnostic recording")
    z, base, ch, roots = member_data(group, sim, q, head, job)
    paths = [trial/"request.json", trial/"engine.log", trial/"trial.json", group/"status.json"]
    if group != sim:
        paths.extend(group/k for k in ("pair.json", "complete.json", "mapping.json"))
    for root in set(roots+[sim]):
        paths.extend([root/"job.json", *(root/"input").iterdir()])
    for root in roots:
        paths.extend([root/"result.json", *(root/"output").iterdir()])
    hashes = {p.relative_to(trial.resolve()).as_posix(): digest(p) for p in paths}
    hashes[raw.relative_to(trial.resolve()).as_posix()] = sha256(data).hexdigest()
    # A warning printed by this SDK build is a study-specific source.
    # Absence of any such message cannot certify a numerical coefficient.
    log = trial/"engine.log"
    kappa = confirmed_kappa(log)
    expected = dict(schema=1, files=hashes, member=z.job["clothId"], vertexBase=base,
                    grab=z.job["physics"]["drives"][ch]["id"], kappa=kappa,
                    substeps=sub, fps=job["fps"], request=q, source="SDK warning")
    if not seal:
        require(read_json(receipt) == expected, "Changed inputs, results, request or attachment")
    lo, hi = q["first"], q["last"]
    poses, events, known = samples(buf, len(ids), lo, hi, total)
    x, y = verify_poses(z, head, job, sim, poses, base, ch)
    features = contacts(events, ids, x, y, p["material"]["thickness"], body, kappa, p.get("secondMaterial"))
    support = features_by_position(features, 0, set(ids), lo, hi)
    by_vertex = {v: i for i, v in enumerate(ids)}
    for step, entries in events:
        points = poses[step-1-lo][2]
        for rec in entries:
            for v, position in zip(rec["ids"], rec["p"]):
                if v in by_vertex:
                    require(np.array_equal(position.astype("<f4"), points["x"][by_vertex[v]]),
                            "Feature does not match the accepted state")
    if seal:
        require(not receipt.exists(), "A completed recording already exists")
        temporary = trial/"receipt.pending"
        with temporary.open("x", encoding="utf8") as out:
            json.dump(expected, out, indent=2, sort_keys=True, allow_nan=False)
        temporary.rename(receipt)
    return head, poses, known, features, support


def coverage(window):
    head, poses, known, features, counts = window
    patch = head["vertices"]
    for k, strength, readings in poses:
        for v, point in zip(patch, readings):
            yield dict(step=k, vertex=v, strength=strength,
                       update=k+1 if k in known else None,
                       support=bool(counts.get((k, v))) if k in known else None,
                       status=point["status"].decode(), gapMm=point["gap"]*1000)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--seal", action="store_true")
    a = parser.parse_args()
    rows = list(coverage(inspect(a.trial.resolve(), a.seal)))
    full = [r for r in rows if r["strength"] == 1.]
    for points in (rows, full):
        known = [r for r in points if r["support"] is not None]
        print("positions", len(points), "observed", len(known),
              "positive", sum(r["support"] for r in known))
