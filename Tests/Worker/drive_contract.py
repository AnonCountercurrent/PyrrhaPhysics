"""Exercise the drive schema independently of Maya and verify real worker playback."""
import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile


def corruptions(core, root):
    source = root / "driven"
    doc = json.loads((source / "job.json").read_bytes())
    assert doc["schemaVersion"] == 4 and "motion" not in doc
    assert doc["driveStreams"]["targets"]["shape"] == [93, 49, 3]
    assert doc["driveStreams"]["strengths"]["shape"] == [93, 2]
    for key, desc in doc["driveStreams"].items():
        assert desc["bytes"] == (source / desc["path"]).stat().st_size
    for case in ("count", "duplicate", "version", "kind", "shape", "redirect",
                 "truncated", "weight", "index", "nan", "retimed", "moved", "rate"):
        folder = root / case
        shutil.copytree(source, folder)
        path = folder / "job.json"
        bad = json.loads(path.read_bytes())
        drives = bad["physics"]["drives"]
        streams = bad["driveStreams"]
        if case == "count":
            drives[0]["pointCount"] = 50000000
        elif case == "duplicate":
            drives[1]["id"] = drives[0]["id"]
        elif case == "version":
            bad["schemaVersion"] = 2
        elif case == "kind":
            drives[1]["kind"] = "unknown"
        elif case == "shape":
            streams["targets"]["shape"][2] = 4
        elif case == "rate":
            bad["physics"]["driveFrequencyRadPerSec"] = 240
        elif case == "redirect":
            streams["weights"]["path"] = "../driven/input/driveWeights.bin"
        elif case == "truncated":
            truncated = folder / streams["strengths"]["path"]
            truncated.write_bytes(truncated.read_bytes()[:-4])
        else:
            name, index, value = {"weight": ("weights", 1, 0.2), "index": ("indices", 0, 49),
                                  "nan": ("targets", 34, float("nan")),
                                  "retimed": ("strengths", 110, 0), "moved": ("targets", 1, 0.002)}[case]
            with (folder / streams[name]["path"]).open("r+b") as stream:
                stream.seek(4 * index)
                stream.write(struct.pack("<I" if name == "indices" else "<f", value))
        path.write_text(json.dumps(bad))
        assert subprocess.call([core, "read", str(path)]) != 0, case


def validate_worker(core, worker, sdk, root):
    env = os.environ.copy()
    toolkit = Path(env.get("CUDA_PATH", "")) / "bin"
    env["PATH"] = os.pathsep.join([str(sdk / "Release/bin"), str(sdk / "vcpkg_installed/x64-windows/bin"),
                                    str(toolkit / "x64"), str(toolkit), env["PATH"]])
    for job in ("driven", "supported"):
        folder = root / job
        with (folder / "engine.log").open("xb") as stream:
            code = subprocess.call([str(worker), "run", "--job", str(folder / "job.json")],
                                   env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=210)
        if code:
            for name in ("engine.log", "worker.log"):
                if (folder / name).exists():
                    print((folder / name).read_bytes()[-1600:].decode("utf-8", "replace"))
            raise RuntimeError("Worker exited with {}".format(code))
        result = folder / "result.json"
        doc = json.loads(result.read_bytes())
        assert doc["inputHash"] == json.loads((folder / "job.json").read_bytes())["inputHash"]
        assert doc["schemaVersion"] == 4
        with (folder / "drives.csv").open(newline="") as file:
            rows = list(csv.DictReader(file))
        assert len(rows) == 92 * 2
        for i, row in enumerate(rows):
            step, side = i // 2 + 1, i % 2
            assert int(row["step"]) == step and float(row["frame"]) == step / 4
            assert row["id"] == ("hand-B" if side else "hand-A")
            if 6 < step < 60:
                assert int(row["active"]) == (21 if side else 28)
                assert float(row["weighted_rms_m"]) <= float(row["max_error_m"]) + 1e-8
            else:
                assert int(row["active"]) == 0 and not row["max_error_m"]
            if step in (9, 57):
                assert float(row["strength"]) == 0.5
        data = (folder / "output/positions.bin").read_bytes()
        y = [struct.unpack_from("<f", data, (frame*49*3+1)*4)[0] for frame in range(24)]
        assert abs(y[0] - 0.3) < 1e-6 and abs(y[12] - 0.42) < 2e-5
        if job == "driven":
            assert y[-1] < 0.10
        else:
            assert 0.18099 <= min(y) < 0.182, y
            with (folder / "contact.csv").open(newline="") as stream:
                contacts = list(csv.DictReader(stream))
            assert len(contacts) == 92 and min(float(r["target_margin_m"]) for r in contacts) >= -1e-6
        print(job, "step 48 y", y[12], "last y", y[-1], "minimum y", min(y))
        (folder / "input").rename(folder / "archived")
        subprocess.run([core, "verify", str(result)], check=True)


def test(args, root):
    subprocess.run([args.core, "create", str(root)], check=True)
    if args.worker:
        validate_worker(args.core, args.worker, args.sdk, root)
    else:
        corruptions(args.core, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("core")
    parser.add_argument("project", nargs="?")
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True)
        test(args, args.output)
    else:
        base = Path(args.project) / "data" if args.project else None
        if base:
            base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="Pyrrha Drive Job ", dir=base) as tmp:
            test(args, Path(tmp))
