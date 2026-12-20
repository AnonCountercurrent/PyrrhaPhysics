"""Run the C++ CUDA smoke test in a dedicated process with local-only DLL paths."""
import argparse
import csv
import json
import math
import os
import re
from pathlib import Path
import statistics
import subprocess
import tempfile


def run(executable, sdk, destination):
    modules = sdk / "Release/bin"
    dependencies = sdk / "vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    toolkit = Path(env.get("CUDA_PATH", "")) / "bin"
    env["PATH"] = os.pathsep.join([str(modules), str(dependencies), str(toolkit / "x64"),
                                 str(toolkit), env.get("PATH", "")])
    probe = destination / "fixed"
    with (destination / "engine.log").open("wb") as log:
        code = subprocess.call([str(executable), str(modules), str(probe)],
                               env=env, stdout=log, stderr=subprocess.STDOUT, timeout=240)
    if code:
        tail = (destination / "engine.log").read_bytes()[-3000:].decode("utf-8", "replace")
        raise RuntimeError("Native probe exited {}\n{}".format(code, tail))
    logs = (destination / "engine.log").read_text(encoding="utf-8", errors="replace")
    device = re.search(r"Device: \[\d+\] ([^\r\n]+)", logs)
    with (probe / "steps.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert [int(row["step"]) for row in rows] == list(range(1, 37))
    assert all(math.isfinite(float(v)) for row in rows for v in row.values())
    error = max(float(r["fixed_error_m"]) for r in rows)
    drop = float(rows[-1]["free_drop_m"])
    assert error < 1e-6 and 0.01 < drop < 0.6
    times = [float(r["seconds"]) for r in rows]
    report = {"steps": len(rows), "fixed_error_m": error, "free_drop_m": drop,
              "solve_seconds": sum(times), "median_step_ms": 1000 * statistics.median(times),
              "peak_newton_iterations": max(int(r["iterations"]) for r in rows)}
    if device:
        report["device"] = device.group(1).strip()
    with (destination / "summary.json").open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True)
        run(args.executable.resolve(), args.sdk.resolve(), args.output)
    else:
        with tempfile.TemporaryDirectory(prefix="Pyrrha CUDA ") as folder:
            run(args.executable.resolve(), args.sdk.resolve(), Path(folder))
