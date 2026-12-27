"""Measure the visible thumb and index finger against a moving grab patch."""
import argparse
from pathlib import Path
import tempfile

import numpy as np

from anatomy import hand
from drape_body import run
from drape_grasp import field, positions
from drape_metrics import csv_rows, read
from drape_pairs import animated


def subset(triangles, mask):
    """Keep the original face numbers alongside a compact surface."""
    faces = np.flatnonzero(mask)
    if not len(faces):
        raise ValueError("Empty finger or grab patch")
    vertices, local = np.unique(triangles[faces], return_inverse=True)
    return vertices, local.reshape(-1, 3).astype("<u4"), faces


def digits(rest, triangles, side):
    # Classify at bind time. The visible vertices, including the curled
    # side of the index finger, keep their identity during the motion.
    prefix = side + "_"
    weights = hand(*(1000. * rest.astype(float)).T, 1 if side == "L" else -1)
    result = {}
    for digit in ("Thumb", "Index"):
        weight = sum(weights[prefix + digit + str(i)] for i in (1, 2, 3))
        result[digit] = subset(triangles, (weight[triangles] > .5).all(axis=1))
    return result


def points(path):
    data = np.fromfile(path, "<f4").reshape(-1, 3)
    if not np.isfinite(data).all():
        raise ValueError("Invalid snapshot positions")
    return data


def inspect(tool, job, source, dest, side):
    data, cloth = positions(job)
    spec = read(job / "job.json")
    captures = read(source / "frames.json")
    if ([s["frame"] for s in captures["frames"]] != list(range(len(cloth)))
            or not np.array_equal(field(job, spec["samples"])[0], cloth[0])
            or [d["kind"] for d in spec["physics"]["drives"]] != ["grab"]):
        raise ValueError("Supply all frames from a single-grab capture starting at zero")
    h = data["physics"]["substeps"]
    streams = spec["driveStreams"]
    ids = field(job, streams["indices"]).ravel()
    strength = field(job, streams["strengths"]).ravel()
    triangles = field(job, spec["triangles"])
    # Include the faces touching the edge of the painted area, so a grab
    # consisting solely of vertices along the bottom hem still has area.
    patch, local, original = subset(triangles, np.isin(triangles, ids).any(axis=1))
    arm = side + "_Forearm"
    first = source / "0" / arm
    topology = first.with_suffix(".tri").read_bytes()
    rest = points(first.with_suffix(".xyz"))
    pads = digits(rest, np.frombuffer(topology, "<u4").reshape(-1, 3), side)
    rows = []
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as name:
        temp = Path(name)
        local.tofile(temp / "Patch.tri")
        for digit, (_, tri, _) in pads.items():
            tri.tofile(temp / (digit + ".tri"))
        for f, jersey, folder in animated(source, captures):
            skin = points(folder / (arm + ".xyz"))
            if (skin.shape != rest.shape or (folder / (arm + ".tri")).read_bytes() != topology
                    or jersey.with_suffix(".tri").read_bytes() != triangles.tobytes()):
                raise ValueError("Snapshot topology changed at frame " + str(f))
            sampled = points(jersey.with_suffix(".xyz"))
            if (sampled.shape != cloth[f].shape
                    or np.max(np.abs(sampled - cloth[f])) > 1.e-6):
                raise ValueError("Snapshot does not match job at frame " + str(f))
            sampled[patch].tofile(temp / "Patch.xyz")
            for digit, (indices, _, _) in pads.items():
                skin[indices].tofile(temp / (digit + ".xyz"))
            gaps = run(tool, "--pair", temp / "Patch", *(temp / d for d in pads))
            if [row["surface"] for row in gaps] != list(pads):
                raise ValueError("Missing finger distance")
            item = dict(frame=f, strength=float(strength[h*f]))
            for row in gaps:
                digit = row["surface"]
                gap = 1000. * float(row["distance_m"])
                if not 0 <= gap < 1.e5:
                    raise ValueError("Invalid contact distance")
                item[digit + "Mm"] = gap
                item[digit + "ClothFace"] = int(original[int(row["source_face"])])
                item[digit + "ArmFace"] = int(pads[digit][2][int(row["other_face"])])
            rows.append(item)
    csv_rows(dest / "fingers.csv", rows)
    for digit in pads:
        closest = min(rows, key=lambda item: item[digit + "Mm"])
        print(digit, "minimum mm", closest[digit + "Mm"], "frame", closest["frame"])
    if any(row[d + "Mm"] <= 1.e-6 for row in rows for d in pads):
        raise ValueError("Inspect touching or intersecting fingers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("job", type=Path)
    parser.add_argument("snapshots", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--side", choices=["L", "R"], default="L")
    args = parser.parse_args()
    inspect(args.audit.resolve(), args.job, args.snapshots, args.dest, args.side)
