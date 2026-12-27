"""Check a deforming hand collider even if its internal contact is off.

The target is available as soon as the capture finishes. A finished job also
contains the tracked proxy at output times. Neither check covers the open
interval between two recorded samples.
"""
import argparse
from pathlib import Path
import tempfile

import numpy as np

from drape_body import run
from drape_grasp import field
from drape_metrics import csv_rows, read
from drape_vibration import check_faces, surfaces


def captured(job, spec, index):
    physics = spec["physics"]
    colliders = physics["colliders"]
    if not 0 <= index < len(colliders):
        raise ValueError("Choose a zero-based collider index from job.json")
    info = colliders[index]
    offset = sum(c["vertexCount"] for c in colliders[:index])
    start = sum(c["faceCount"] for c in colliders[:index])
    motion = field(job, spec["motion"])
    triangles = field(job, spec["colliderTriangles"])
    steps = (spec["endFrame"] - spec["startFrame"]) * physics["substeps"]
    if (motion.shape != (steps + 1, sum(c["vertexCount"] for c in colliders), 3)
            or triangles.shape != (sum(c["faceCount"] for c in colliders), 3)):
        raise ValueError("Expected motion captured at every substep")
    faces = triangles[start:start + info["faceCount"]]
    check_faces(info, faces)
    return motion[:, offset:offset + info["vertexCount"]], faces


def audit(tool, dest, label, positions, faces):
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        points = Path(folder) / "hand.xyz"
        mesh = Path(folder) / "hand.tri"
        faces.tofile(mesh)
        with points.open("wb") as handle:
            for i in range(0, len(positions), 32):
                chunk = np.ascontiguousarray(positions[i:i+32])
                if not np.isfinite(chunk).all():
                    raise ValueError("Non-finite positions on " + label)
                chunk.tofile(handle)
        rows = run(tool, mesh, points, positions.shape[1], 6)
    if [int(r["sample"]) for r in rows] != list(range(len(positions))):
        raise ValueError("Incomplete self-intersection check on " + label)
    csv_rows(dest / (label + ".csv"), rows)
    invalid = [r for r in rows if r["distance_if_within_range_m"]
               and not float(r["distance_if_within_range_m"]) > 1.e-9]
    if invalid:
        raise ValueError("Inspect " + label + " at sample " + invalid[0]["sample"])
    print(label, len(rows), "samples without detected self-intersection")


def inspect(tool, job, dest, index, target_only):
    spec = read(job / "job.json")
    motion, faces = captured(job, spec, index)
    dest.mkdir(parents=True, exist_ok=True)
    audit(tool, dest, "hand-target", motion, faces)
    if target_only:
        return
    data = read(job / "result.json")
    count = spec["endFrame"] - spec["startFrame"] + 1
    target, proxy, topology = surfaces(job, data, count, index)
    if (data["inputHash"] != spec["inputHash"] or not np.array_equal(topology, faces)
            or not np.array_equal(target, motion[::spec["physics"]["substeps"]])):
        raise ValueError("Contact cache disagrees with the captured hand")
    audit(tool, dest, "hand-proxy", proxy, faces)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("job", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--index", required=True, type=int)
    parser.add_argument("--target-only", action="store_true")
    args = parser.parse_args()
    inspect(args.audit.resolve(), args.job, args.dest, args.index, args.target_only)
