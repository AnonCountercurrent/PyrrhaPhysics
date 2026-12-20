"""Check free fall, fixed/animated contact, separation and an infeasible input."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile


def experiment(exe, sdk, root, mode, strength):
    modules = sdk / "Release/bin"
    dependencies = sdk / "vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules), str(dependencies), env["PATH"]])
    log = root / (mode + ".log")
    destination = root / mode
    with log.open("xb") as stream:
        code = subprocess.call([str(exe), str(modules), str(destination), mode, str(strength)],
                               env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=240)
    if mode == "impossible":
        assert code == 2 and b"step 39 vertex 0" in log.read_bytes()
        return []
    if code:
        raise RuntimeError(log.read_bytes()[-2400:].decode("utf-8", "replace"))
    with (destination / "contact.csv").open() as stream:
        data = [{k: float(v) for k, v in row.items() if v} for row in csv.DictReader(stream)]
    assert [r["step"] for r in data] == list(range(1, 65))
    assert all(math.isfinite(v) for row in data for v in row.values())
    return data


def run(exe, sdk, root, strength):
    free = experiment(exe, sdk, root, "free", strength)
    experiment(exe, sdk, root, "impossible", strength)
    report = {"free_edge_min_m": min(r["free_edge_m"] for r in free),
              "strength": strength, "blocked_step": 39}
    assert report["free_edge_min_m"] < 0.1
    for mode in ("fixed", "lift"):
        data = experiment(exe, sdk, root, mode, strength)
        worst = max(data, key=lambda r: r["tracking_m"])
        closest = min(data, key=lambda r: r["signed_margin_m"])
        report[mode] = dict(
            tracking_m=worst["tracking_m"], tracking_step=int(worst["step"]),
            tracking_vertex=int(worst["tracking_vertex"]),
            proxy_margin_m=min(r["proxy_margin_m"] for r in data),
            signed_margin_m=closest["signed_margin_m"], closest_step=int(closest["step"]),
            closest_vertex=int(closest["lowest_vertex"]), edge_before_m=data[21]["free_edge_m"],
            edge_high_m=data[44]["free_edge_m"], edge_end_m=data[-1]["free_edge_m"],
            separation_m=max(r["signed_margin_m"] for r in data[46:56]),
            max_newton=max(r["newton"] for r in data))
    (root / "summary.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    for mode in ("fixed", "lift"):
        row = report[mode]
        assert row["tracking_m"] <= 0.0005
        assert row["proxy_margin_m"] >= -1e-6 and row["signed_margin_m"] >= -1e-6
        assert row["signed_margin_m"] < 0.0006  # contact really occurred
    animated = report["lift"]
    assert animated["edge_high_m"] > report["fixed"]["edge_high_m"] + 0.03
    assert animated["separation_m"] > 0.015
    assert animated["edge_end_m"] < animated["edge_high_m"] - 0.04


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--strength", type=float, default=1000)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True)
        run(args.executable.resolve(), args.sdk.resolve(), args.output, args.strength)
    else:
        with tempfile.TemporaryDirectory(prefix="Pyrrha motion ") as tmp:
            run(args.executable.resolve(), args.sdk.resolve(), Path(tmp), args.strength)
