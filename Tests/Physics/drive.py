"""Measure drive energy, timing, superposition and release in isolated CUDA worlds."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile


def solve(exe, sdk, root, mode, hz, *params):
    modules = sdk / "Release/bin"
    deps = sdk / "vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules), str(deps), env["PATH"]])
    extra = [str(p) for p in params]
    run = root / "-".join([mode + str(hz)] + extra)
    log = run.with_suffix(".log")
    with log.open("xb") as stream:
        code = subprocess.call([str(exe), str(modules), str(run), mode, str(hz)] + extra,
                               env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=180)
    if code:
        raise RuntimeError(log.read_bytes()[-3000:].decode("utf-8", "replace"))
    with (run / "drive.csv").open(newline="") as stream:
        rows = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
    assert [r["step"] for r in rows] == list(range(1, hz * 3 // 4 + 1))
    assert all(math.isfinite(v) for r in rows for v in r.values())
    return {int(r["step"]): r for r in rows}


def sweep(exe, sdk, root):
    with (root / "sweep.csv").open("x", newline="") as file:
        table = csv.writer(file)
        table.writerow(["hz", "omega", "vertices_per_side", "peak_mm", "hold_mm",
                        "right_mm", "left_fall_mm", "iterations", "total_ms"])
        for hz in (120, 240):
            for omega in (240, 480, 720, 960, 1200):
                for rows in (1, 2, 3):
                    data = solve(exe, sdk, root, "pair", hz, omega, rows)
                    peak = max(r["max_error_m"] for i, r in data.items()
                               if i <= 0.35 * hz or i >= 0.4 * hz)
                    end = data[int(hz * 0.75)]
                    fall = data[int(hz * 0.4)]["left_m"] - end["left_m"]
                    table.writerow([hz, omega, rows * (rows + 2), 1000 * peak,
                                    1000 * data[int(hz * 0.35)]["max_error_m"],
                                    1000 * end["max_error_m"], 1000 * fall,
                                    sum(int(r["newton"]) for r in data.values()),
                                    sum(r["seconds"] for r in data.values()) * 1000])
                    file.flush()


def test(exe, sdk, root):
    def run(mode, hz=120):
        return solve(exe, sdk, root, mode, hz)

    def max_error(a, b):
        return max(abs(a[i]["y_m"] - b[i]["y_m"]) for i in a)

    free, off = run("free"), run("off")
    report = {"off_vs_free_m": max_error(free, off)}
    assert report["off_vs_free_m"] < 1e-5, report
    assert abs(free[90]["y_m"] - (0.3 - 9.81*90*91/(2*120**2))) < 0.002
    driven = {}
    for hz in (60, 120, 240):
        data = driven[hz] = run("hold", hz)
        release = hz // 2
        steady = data[hz * 2 // 5]
        delta = 0.42 - steady["y_m"]
        after = data[release + 1]
        fall = data[release]["y_m"] - data[hz * 3 // 4]["y_m"]
        jump = abs(data[release]["v_mps"] - data[release-1]["v_mps"] + 9.81 / hz)
        report[str(hz)] = dict(lag_m=delta, velocity_residual_mps=jump, free_drop_m=fall,
                               release_speed_mps=data[release]["v_mps"])
        assert abs(delta - 9.81 / 960**2) < 3e-6, report
        assert 0.27 < fall < 0.4 and jump < 0.002, report
        assert data[release]["active"] == after["active"] == 0
        assert steady["active"] == 49
        assert data[hz//20]["active"] == 0
    light, mix, away = run("light"), run("mix"), run("away")
    report["quarter_lag_m"] = 0.42 - light[48]["y_m"]
    report["mixture_error_m"] = max_error(driven[120], mix)
    report["released_target_error_m"] = max_error(driven[120], away)
    assert abs(report["quarter_lag_m"] - 4 * 9.81 / 960**2) < 4e-6, report
    assert report["mixture_error_m"] < 1e-5 and report["released_target_error_m"] < 1e-5
    moving = run("moving")
    report["moving_release_mps"] = moving[60]["v_mps"]
    assert 0.4 < report["moving_release_mps"] < 0.6, report
    assert moving[62]["y_m"] > moving[60]["y_m"] and moving[90]["y_m"] < moving[60]["y_m"]
    pair = run("pair")
    assert pair[42]["active"] == 16 and pair[48]["active"] == 8
    assert max(r["pin_error_m"] for r in pair.values()) < 1e-6
    assert pair[42]["left_m"] > pair[42]["right_m"] + 0.02
    report["both_active_error_m"] = pair[42]["max_error_m"]
    report["right_active_error_m"] = pair[90]["max_error_m"]
    report["left_fall_m"] = pair[48]["left_m"] - pair[90]["left_m"]
    assert report["left_fall_m"] > 0.03, report
    assert report["right_active_error_m"] < 0.003 and report["both_active_error_m"] < 0.005, report
    summary = json.dumps(report, indent=2)
    (root / "summary.json").write_text(summary, encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("project", nargs="?")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    check = sweep if args.sweep else test
    if args.output:
        args.output.mkdir(parents=True)
        check(args.executable.resolve(), args.sdk.resolve(), args.output)
    else:
        base = Path(args.project) / "data" if args.project else None
        if base:
            base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="Pyrrha Drive ", dir=base) as tmp:
            check(args.executable.resolve(), args.sdk.resolve(), Path(tmp))
