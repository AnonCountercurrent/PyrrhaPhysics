"""Run the C++ CUDA smoke test in a dedicated process with local-only DLL paths."""
import argparse
from array import array
import csv
import json
import math
import os
import re
from pathlib import Path
import statistics
import subprocess
import tempfile


def run(executable, sdk, destination, mode=None):
    modules = sdk / "Release/bin"
    dependencies = sdk / "vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    toolkit = Path(env.get("CUDA_PATH", "")) / "bin"
    env["PATH"] = os.pathsep.join([str(modules), str(dependencies), str(toolkit / "x64"),
                                 str(toolkit), env.get("PATH", "")])
    if mode:
        destination = destination / mode
        destination.mkdir()
    probe = destination / "fixed"
    with (destination / "engine.log").open("wb") as log:
        command = [str(executable), str(modules), str(probe)]
        if mode:
            command.append(mode)
        code = subprocess.call(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=240)
    if code:
        tail = (destination / "engine.log").read_bytes()[-3000:].decode("utf-8", "replace")
        raise RuntimeError("Native probe exited {}\n{}".format(code, tail))
    logs = (destination / "engine.log").read_text(encoding="utf-8", errors="replace")
    device = re.search(r"Device: \[\d+\] ([^\r\n]+)", logs)
    with (probe / "steps.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert [int(row["step"]) for row in rows] == list(range(1, 9 if mode else 37))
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
    return probe / "points.bin"


def compare_large(executable, sdk, destination):
    # Run the same implicit steps with independent preconditioners. Include
    # every coordinate, even in the tail of the final CUDA thread block.
    reference, candidate = (array("f", run(executable, sdk, destination, mode).read_bytes())
                            for mode in ("diagonal", "mas"))
    assert len(reference) == len(candidate) == 8 * 183 * 181 * 3
    assert all(math.isfinite(x) for values in (reference, candidate) for x in values)
    error = max(abs(a - b) for a, b in zip(reference, candidate))
    print("Maximum coordinate difference (m)", error)
    assert error < 1e-5
    cache = (sdk / "CMakeCache.txt").read_text(encoding="utf-8")
    if "PYRRHA_STOCK_CUDA:BOOL=ON" in cache or "CMAKE_PROJECT_uipc_INCLUDE:" not in cache:
        return
    predicted = array("f", run(executable, sdk, destination, "predict").read_bytes())
    assert len(predicted) == len(candidate) and all(math.isfinite(v) for v in predicted)
    step = 183 * 181 * 3
    # Both start cold. Independent GPU reductions can differ by a float ULP.
    assert max(abs(a - b) for a, b in zip(candidate[:step], predicted[:step])) < 1e-6
    error = max(abs(a - b) for a, b in zip(candidate, predicted))
    print("Maximum prediction difference (m)", error)
    assert error < 1e-4


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--large", action="store_true")
    args = parser.parse_args()
    check = compare_large if args.large else run
    if args.output:
        args.output.mkdir(parents=True)
        check(args.executable.resolve(), args.sdk.resolve(), args.output)
    else:
        with tempfile.TemporaryDirectory(prefix="Pyrrha CUDA ") as folder:
            check(args.executable.resolve(), args.sdk.resolve(), Path(folder))
