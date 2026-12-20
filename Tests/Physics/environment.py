"""Controlled, quantitative checks on contact masks, gravity and friction."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time


def run(exe, sdk, root, tolerance):
    modules = sdk / "Release/bin"
    dependencies = sdk / "vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules), str(dependencies), env["PATH"]])
    report = {}

    def case(name, mode, gravity=-9.81, self_contact=True, mu=0.35, other=0.35, error=None):
        log = root / (name + ".log")
        dest = root/name
        start = time.monotonic()
        with log.open("xb") as stream:
            args = [exe, modules, dest, mode, gravity, int(self_contact), mu, other, 0.005, tolerance, 0]
            code = subprocess.call(list(map(str,args)), env=env, stdout=stream,
                                   stderr=subprocess.STDOUT, timeout=60)
        if error:
            assert code == 1 and error in log.read_bytes(), name
            return
        if code:
            raise RuntimeError(name + " " + log.read_bytes()[-2200:].decode("utf-8", "replace"))
        with (dest/"steps.csv").open(newline="") as rows:
            data = [{k: float(v) for k,v in r.items() if v} for r in csv.DictReader(rows)]
        assert [r["step"] for r in data] == list(range(1,81))
        assert all(math.isfinite(v) for row in data for v in row.values())
        end = data[-1]
        result = dict(dx_m=end["dx_m"], dx_other_m=end["dx_other_m"],
                      height_m=end["height_m"], lowest_m=min(r["lowest_m"] for r in data),
                      tracking_m=max(r["tracking_m"] for r in data),
                      peak_newton=max(r["newton"] for r in data),
                      step_seconds=sum(r["seconds"] for r in data),
                      process_seconds=time.monotonic()-start)
        if mode != "fall":
            result["external_gap_m"] = min(r["external_gap_m"] for r in data)
        if mode in ("slide","twin"):
            for key in ("dx_m","dx_other_m"):
                speeds = [(b[key]-a[key])*180 for a,b in zip(data[-17:-1],data[-16:])]
                result[key+"_end_speed_min"] = min(speeds)
                result[key+"_end_speed_max"] = max(speeds)
        report[name] = result
        print(name, result, flush=True)
        (root/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")

    case("negative", "slide", mu=-0.1, error=b"Invalid contact friction")
    case("nan", "slide", mu="nan", error=b"Invalid contact friction")
    case("invalid", "fall", gravity="inf", error=b"Invalid gravity")
    case("zero","fall",gravity=0)
    case("earth","fall")
    case("half","fall",gravity=-4.905)
    case("shelf","stack")
    case("through","stack",self_contact=False)
    case("slick","slide",mu=0)
    case("normal","slide")
    case("rough","slide",mu=0.7)
    case("twin","twin",mu=0,other=0.7)
    case("swap","twin",mu=0.7,other=0)
    case("again","twin",mu=0,other=0.7)
    case("no_self","twin",mu=0,other=0.7,self_contact=False)

    for name,result in report.items():
        assert result["tracking_m"] < 0.0005, name
        if "external_gap_m" in result:
            assert result["external_gap_m"] >= -1e-6, name
    assert abs(report["zero"]["height_m"]-0.014)<1e-6
    for key,gravity in (("earth",9.81),("half",4.905)):
        # Implicit Euler, 80 steps from zero velocity.
        expected = 0.014 - gravity*80*81/(2*180**2)
        assert abs(report[key]["height_m"]-expected) < 2e-5, key
    assert report["shelf"]["lowest_m"] >= 0.018999
    assert report["shelf"]["height_m"] < 0.020
    assert report["through"]["lowest_m"] >= 0.000999
    assert report["through"]["height_m"] < 0.002
    assert abs(report["slick"]["dx_m"]) < 0.001
    for key in ("normal","rough"):
        assert 0.035 < report[key]["dx_m"] < 0.065
    assert report["rough"]["dx_m"] > report["normal"]["dx_m"]+0.0004
    for key in ("normal", "rough", "swap"):
        assert 0.176 < report[key]["dx_m_end_speed_min"]
        assert report[key]["dx_m_end_speed_max"] < 0.184
    for key in ("twin","again","no_self"):
        assert 0.176 < report[key]["dx_other_m_end_speed_min"]
        assert report[key]["dx_other_m_end_speed_max"] < 0.184
        assert abs(report[key]["dx_m"]) < 0.001 and report[key]["dx_other_m"] > 0.035
    assert report["swap"]["dx_m"] > 0.035 and abs(report["swap"]["dx_other_m"]) < 0.001
    for field in ("dx_m","dx_other_m","height_m","tracking_m","external_gap_m"):
        assert abs(report["twin"][field]-report["again"][field]) < 1e-5


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("project", nargs="?")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--tolerance", type=float, default=1e-7)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True)
        run(args.executable.resolve(), args.sdk.resolve(), args.output, args.tolerance)
    else:
        base = Path(args.project) / "data" if args.project else None
        if base:
            base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="Pyrrha Contact ", dir=base) as tmp:
            run(args.executable.resolve(), args.sdk.resolve(), Path(tmp), args.tolerance)
