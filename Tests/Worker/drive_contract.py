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


def validate_hold(folder, case, data):
    doc = json.loads((folder / "job.json").read_bytes())
    fields = doc["driveStreams"]
    assert fields["slideNormals"]["shape"] == [93, 49, 3]
    targets = (folder / fields["targets"]["path"]).read_bytes()
    normals = (folder / fields["slideNormals"]["path"]).read_bytes()
    with (folder / "drives.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 92 and all(r["kind"] == "hold" and int(r["active"]) == 49 for r in rows)

    def frame(raw, t):
        return struct.unpack_from("<147f", raw, 147*t*4)

    x = [frame(data, i) for i in range(24)]
    for i in range(1, 24):
        c, n = frame(targets, 4*i), frame(normals, 4*i)
        gaps = [max(0., sum((c[k]-x[i][k])*n[k] for k in range(j,j+3))) for j in range(0,147,3)]
        row = rows[4*i-1]
        assert abs(max(gaps)-float(row["max_error_m"])) < 1e-7
        assert abs(float(row["painted_area_m2"])-.12**2) < 1.e-8
        assert float(row["peak_weight"]) == 1.
        assert float(row["area_rms_m"]) <= max(gaps)+1.e-7
        assert abs((sum(g*g for g in gaps)/49)**.5-float(row["weighted_rms_m"])) < 1e-7
    with (folder / "steps.csv").open(newline="") as stream:
        steps = list(csv.DictReader(stream))
    assert len(steps) == 92 and min(int(s["iterations"]) for s in steps) >= 2
    y = [f[1] for f in x]
    if case == "slideAway":
        # The plane moves sideways 120 mm. Then it moves down faster than free fall.
        assert max(abs(f[0]-x[0][0]) for f in x) < .0001
        assert .2999 < y[10] < .30001 and .26 < y[12] < .30 and .099 < y[-1] < .101
        assert float(rows[47]["max_error_m"]) == 0.
    elif case == "lift":
        # Four free BDF1 steps after the plane stops at 0.30 m/s.
        rise = sum((.30 - k*9.81/120)/120 for k in range(1, 5))
        assert .3599 < y[10] < .36 and abs(y[11]-y[10]-rise) < 1.e-5
        assert max(y[11:]) > .361 and .3599 < y[-1] < .3601
    elif case == "side":
        assert x[6][0] > x[0][0]+.039 and y[12] < 0.
    elif case == "ceiling":
        assert y[12] < 0. and all(float(r["max_error_m"]) < 1.e-6 for r in rows)
    print(case, "first vertex x,y at F6 F10 F12 F23", [x[t][:2] for t in (6,10,12,23)])


def validate_worker(core, worker, sdk, root):
    env = os.environ.copy()
    toolkit = Path(env.get("CUDA_PATH", "")) / "bin"
    env["PATH"] = os.pathsep.join([str(sdk / "Release/bin"), str(sdk / "vcpkg_installed/x64-windows/bin"),
                                    str(toolkit / "x64"), str(toolkit), env["PATH"]])
    for job in ("driven", "supported", "slideAway", "lift", "side", "ceiling"):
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
        if job not in ("driven", "supported"):
            validate_hold(folder, job, (folder / "output/positions.bin").read_bytes())
            subprocess.run([core, "verify", str(result)], check=True)
            continue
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
                assert not row["area_rms_m"] and not row["peak_weight"]
            assert abs(float(row["painted_area_m2"]) - (.006 if side else .0084)) < 1.e-8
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
