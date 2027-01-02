"""Create or verify a slot replay with another band's F29 Grab offsets.

For local experiments only. The Job serializer computes a fresh input
hash. Never copy a member mapping or a completion marker to the new job.
"""
import argparse
import os
from pathlib import Path
import subprocess

import numpy as np

from study_trace import read_json, require, stream


def band(job):
    j = read_json(job/"job.json")
    m = read_json(job.parent/"mapping.json")
    require(m["combinedInputHash"] == j["inputHash"] and m["combinedTopologyHash"] == j["topologyHash"],
            "Source mapping does not describe the combined job")
    members = sorted(m["members"], key=lambda v: v["vertexBase"])
    require(sorted(v["vertexCount"] for v in members) == [410, 1271] and
            members[0]["vertexBase"] == 0 and members[1]["vertexBase"] == members[0]["vertexCount"]
            and j["vertexCount"] == 1681, "Expected the two slot members")
    inner, = [row for row in members if row["vertexCount"] == 410]
    return inner["vertexBase"]


def brush(job):
    j = read_json(job/"job.json")
    base = band(job)
    p = j["physics"]
    require(sorted(d["kind"] for d in p["drives"]) == ["goal", "grab"], "Expected Grab and Goal")
    c, = [d for d in p["drives"] if d["kind"] == "grab"]
    f = j["driveStreams"]
    ids = stream(job, f["indices"], "<u4").astype(int)-base
    inner = (ids >= 0) & (ids < 410)
    start = 0 if c == p["drives"][0] else len(ids)-31
    require(inner.sum() == c["pointCount"] == 31 and inner[start:start+31].all()
            and len(set(ids[inner])) == 31 and c["bindFrame"] == 29, "Unexpected Grab")
    cols = np.flatnonzero(inner)[np.argsort(ids[inner])]
    return ids[cols], stream(job, f["weights"])[cols], cols


def reference_slices(held, free, tip):
    """Identify the retained collider by UUID. Face indices are local."""
    require(len(held) == 2 and len(free) == 1 and free[0]["id"] != tip,
            "Expected only the body in the no-tip reference")
    require(sum(c["id"] == tip for c in held) == 1 and [c for c in held if c["id"] != tip] == free,
            "Wrong fingertip or body reference")
    start = held.index(free[0])

    def span(count):
        offset = sum(c[count] for c in held[:start])
        return slice(offset, offset+free[0][count])

    return span("vertexCount"), span("faceCount")


def check_reference(source, base, tip):
    """Require the same scene without the tip or an active drive."""
    j, b = (read_json(root/"job.json") for root in (source, base))
    p, q = j["physics"], b["physics"]
    allowed = {"colliderTriangles", "driveStreams", "inputHash", "motion", "physics"}
    require(all(j.get(k) == b.get(k) for k in (j.keys() | b.keys())-allowed)
            and all(p.get(k) == q.get(k) for k in (p.keys() | q.keys())-{"colliders", "drives"}),
            "No-tip scene, sampling or material mismatch")
    for k, dtype in (("samples", "<f4"), ("triangles", "<u4")):
        require(np.array_equal(stream(source, j[k], dtype), stream(base, b[k], dtype)),
                "Different cloth input")
    verts, faces = reference_slices(p["colliders"], q["colliders"], tip)
    require(np.array_equal(stream(source, j["motion"])[:, verts], stream(base, b["motion"]))
            and np.array_equal(stream(source, j["colliderTriangles"], "<u4")[faces],
                               stream(base, b["colliderTriangles"], "<u4")), "Different body input")
    if q.get("drives"):
        require(not stream(base, b["driveStreams"]["strengths"]).any(), "Driven no-tip reference")


def check_controls(held, free):
    keys = ("steps", "substeps", "frictionVelocity", "requestedResistance", "minimumIterations",
            "velocityPrediction", "linearTolerance", "velocityTolerance", "newtonLimit",
            "animatedColliderStrainRate")
    require(all(k in held and k in free and held[k] == free[k] for k in keys),
            "Different no-tip solver controls")


def targets(source, reference):
    """Substitute only the Grab, ordered by local vertex rather than channel order."""
    j, ref = (read_json(k/"job.json") for k in (source, reference))
    require(all(j[k] == ref[k] for k in ("startFrame", "endFrame", "fps", "units", "space"))
            and j["physics"]["substeps"] == ref["physics"]["substeps"], "Different sampling")
    ids, weights, cols = brush(source)
    ids2, weights2, cols2 = brush(reference)
    require(np.array_equal(ids, ids2) and np.array_equal(weights, weights2), "Different brush")
    old = stream(source, j["driveStreams"]["targets"])
    other = stream(reference, ref["driveStreams"]["targets"])
    result = old.copy()
    result[:, cols] = other[:, cols2]
    displacement = result[:, cols].astype(float)-old[:, cols]
    require(np.linalg.norm(displacement-displacement[:1], axis=-1).max() <= 1.e-8,
            "Grip trajectory is not a constant offset per point")
    return result


def verify(source, reference, new):
    j, new_j = (read_json(k/"job.json") for k in (source, new))
    omit = {"inputHash", "jobId"}
    require({k: v for k, v in j.items() if k not in omit} ==
            {k: v for k, v in new_j.items() if k not in omit}, "Changed source metadata")
    for spec in ([j[k] for k in ("triangles", "colliderTriangles", "samples", "motion")]
                 + [v for k, v in j["driveStreams"].items() if k != "targets"]):
        require((source/spec["path"]).read_bytes() == (new/spec["path"]).read_bytes(),
                "Changed stream "+spec["path"])
    expected = targets(source, reference)
    actual = stream(new, new_j["driveStreams"]["targets"])
    require(actual.tobytes() == expected.tobytes(), "Wrong target stream")
    changed = actual.tobytes() != stream(source, j["driveStreams"]["targets"]).tobytes()
    require(changed == (j["inputHash"] != new_j["inputHash"]), "Wrong input identity")


def create(build, source, reference, folder):
    data = targets(source, reference)
    folder.mkdir(parents=True)
    input_file = folder/"targets.bin"
    with input_file.open("xb") as f:
        f.write(data.tobytes())
    new = folder/"simulation"
    env = os.environ.copy()
    runtime = (build/"runtime.txt").read_text(encoding="utf-8-sig").splitlines()
    env["PATH"] = os.pathsep.join(runtime+[env["PATH"]])
    exe = build/"Release/PyrrhaStudyInputs.exe"
    done = subprocess.run([exe, "targets", source/"job.json", input_file, new], env=env,
                          capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    (folder/"serializer.log").write_bytes(done.stdout+done.stderr)
    done.check_returncode()
    verify(source, reference, new)
    return new


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("build", "source", "reference", "output"):
        cli.add_argument(k, type=Path)
    arg = cli.parse_args()
    print(create(arg.build, arg.source, arg.reference, arg.output))
