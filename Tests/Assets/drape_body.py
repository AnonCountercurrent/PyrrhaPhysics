"""Audit the moving figure independently of the simulated garment."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile

# These objects are disjoint by design. Omit sculpt layers that deliberately
# overlap at the neck, forearm blend, nails, and belt details.
PAIRS = {
    "UpperBody": ("BeltProxy", "PleatedTrousers", "Calfskin", "SlantedPockets", "TailoredBand"),
    "L_Forearm": ("R_Forearm", "PleatedTrousers", "Calfskin", "SlantedPockets",
                  "TailoredBand", "Buckle", "Face", "Neck"),
    "R_Forearm": ("PleatedTrousers", "Calfskin", "SlantedPockets", "TailoredBand",
                  "Buckle", "Face", "Neck"),
}
SELF = ("UpperBody", "L_Forearm", "R_Forearm", "PleatedTrousers", "BeltProxy")


def run(tool, *args):
    result = subprocess.run([str(tool), *map(str, args)], capture_output=True, text=True)
    if result.returncode not in (0, 2):
        raise RuntimeError(result.stderr)
    return list(csv.DictReader(io.StringIO(result.stdout)))


def index(source):
    manifest = json.loads((source / "frames.json").read_bytes())
    names = sorted(set(SELF).union(*PAIRS.values()))
    samples = [s["frame"] for s in manifest["frames"]]
    if not samples or samples != list(range(len(samples))):
        raise ValueError("Expected consecutive snapshots starting at frame 0")
    lookup = {}
    for name in names:
        topology = (source / "0" / (name + ".tri")).read_bytes()
        size = (source / "0" / (name + ".xyz")).stat().st_size
        unique = {}
        for frame in samples:
            base = source / str(frame) / name
            points = base.with_suffix(".xyz").read_bytes()
            if len(points) != size or base.with_suffix(".tri").read_bytes() != topology:
                raise ValueError("Inconsistent topology: " + str(base))
            key = hashlib.sha256(points).digest()
            lookup[frame, name] = unique.setdefault(key, frame)
    return samples, lookup


def self_check(tool, source, samples, lookup, output, threads):
    hits = {}
    with tempfile.TemporaryDirectory(dir=output) as folder:
        path = Path(folder) / "unique.xyz"
        for name in SELF:
            first = source / "0" / name
            count = first.with_suffix(".xyz").stat().st_size // 12
            distinct = sorted({lookup[frame, name] for frame in samples})
            with path.open("wb") as stream:
                for frame in distinct:
                    stream.write((source / str(frame) / (name + ".xyz")).read_bytes())
            rows = run(tool, first.with_suffix(".tri"), path, count, threads)
            if [int(row["sample"]) for row in rows] != list(range(len(distinct))):
                raise RuntimeError("Incomplete self audit")
            for frame, row in zip(distinct, rows):
                value = row["distance_if_within_range_m"]
                hits[name, frame] = (float(value) * 1000 if value else "", row["face_a"], row["face_b"])
            print(name, len(distinct), "distinct poses", flush=True)
    return hits


def check(tool, source, target, threads):
    samples, lookup = index(source)
    self_hits = self_check(tool, source, samples, lookup, target.parent, threads)
    cache = {}
    errors = 0
    with target.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame", "first", "second", "distance_mm", "first_face", "second_face"])
        for frame in samples:
            for name in SELF:
                hit = self_hits[name, lookup[frame, name]]
                # A blank distance indicates no self contact within 1 nm.
                writer.writerow([frame, name, name, *hit])
                errors += bool(hit[0] != "" and hit[0] <= 1e-6)
            for name, others in PAIRS.items():
                poses = tuple(lookup[frame, part] for part in (name, *others))
                if (name, poses) not in cache:
                    base = source / str(frame)
                    rows = run(tool, "--pair", base / name, *(base / other for other in others))
                    if [row["surface"] for row in rows] != list(others):
                        raise RuntimeError("Missing body pairs")
                    cache[name, poses] = rows
                for row in cache[name, poses]:
                    gap = 1000 * float(row["distance_m"])
                    if not 0 <= gap < 1e5:
                        raise ValueError("Invalid geometry")
                    writer.writerow([frame, name, row["surface"], gap,
                                     row["source_face"], row["other_face"]])
                    errors += gap <= 1e-6
            if frame % 25 == 0:
                stream.flush()
                print(frame, errors, "contacts", flush=True)
    if errors:
        raise ValueError("Touching or intersecting surfaces: " + str(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    opts = parser.parse_args()
    check(opts.tool.resolve(), opts.source, opts.target, opts.threads)
