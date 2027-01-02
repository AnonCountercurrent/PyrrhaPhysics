"""Run one immutable physical job and retain the trace, module log and settings.

Use an empty, private output location. This does not publish a Worker result.
"""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess

from force_audit import resistance_from_log
from static_plate import request_job, rows
from study_trace import read_json, require


def positive(text):
    value = float(text)
    if not math.isfinite(value) or value <= 0.:
        raise ValueError("Expected a finite positive number")
    return value


def options(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("build", "job", "output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--mode", choices=("frames", "steps", "loads"), default="loads")
    cli.add_argument("--eps", type=positive, help="Friction smoothing velocity in m/s")
    convergence = cli.add_mutually_exclusive_group()
    convergence.add_argument("--tol", type=positive, help="Velocity tolerance only, keep the job iteration limit")
    convergence.add_argument("--strict", action="store_true", help="Use strict velocity tolerance and iteration limit")
    cli.add_argument("--kappa", type=positive, help="Requested contact resistance")
    cli.add_argument("--prediction", choices=("job", "cold", "predict"), default="job")
    cli.add_argument("--modules", type=Path, help="Explicit isolated CUDA bin directory")
    cli.add_argument("--policy", choices=("trace", "trace-skip", "trace-half"))
    cli.add_argument("--anchors", choices=("fixed", "moving", "watch"))
    cli.add_argument("--detail", action="store_true", help="Include individual point/triangle pairs")
    cli.add_argument("--bridge", action="store_true", help="Allow checked adjacent-face transfers")
    cli.add_argument("--delta", type=positive, help="Anchor yield displacement in metres (default 5e-5)")
    a = cli.parse_args(argv)
    if (a.anchors or a.policy) and not a.modules:
        cli.error("Specify the instrumented backend with --modules")
    if not a.anchors and (a.delta or a.detail or a.bridge):
        cli.error("Anchor settings require --anchors")
    return a


def verify(log, a, steps):
    if a.anchors:
        watch = a.anchors == "watch"
        records = rows(log/("watch-anchors.csv" if watch else "accepted-anchors.csv"))
        require([int(r["step"]) for r in records] == list(range(1, steps+1)),
                "Missing or duplicate accepted steps")
        if a.detail:
            with (log/("watch-pairs.csv" if watch else "anchor-pairs.csv")).open() as f:
                require(sum(1 for _ in f) == 1+sum(int(r["selected"]) for r in records),
                        "Incomplete pair recording")
    if a.policy:
        require((log/"trials.csv").stat().st_size > 0, "No predictor recording")


def replay(a):
    build, job, out = a.build.resolve(), a.job.resolve(), a.output.resolve()
    runtime = (build/"runtime.txt").read_text(encoding="utf-8-sig").splitlines()
    modules = a.modules.resolve() if a.modules else Path(runtime[0])
    require((modules/"uipc_backend_cuda.dll").is_file(), "Missing CUDA module")
    manifest = read_json(job/"job.json")
    require(not out.is_relative_to(job) and not out.is_relative_to(modules),
            "Keep output outside the job and the module directory")
    out.mkdir(parents=True)
    log, trace = out/"trace-log", out/"trace"
    log.mkdir()
    if a.anchors:
        request_job(log, job, a.delta or .00005, a.detail, a.bridge,
                    moving=a.anchors != "fixed", watch=a.anchors == "watch")
    if a.policy:
        (log/"prediction.in").write_text(a.policy, encoding="ascii")
    args = [build/"Release/PyrrhaContactStudy.exe", modules, job/"job.json", trace, a.mode,
            a.eps or "job", "strict" if a.strict else (a.tol or "job"), a.prediction]
    if a.kappa:
        args.append(a.kappa)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules)]+runtime+[env["PATH"]])
    record = dict(arguments=list(map(str, args)), options=vars(a), inputHash=manifest["inputHash"])
    with (log/"request.json").open("x", encoding="utf8") as f:
        json.dump(record, f, default=str, indent=2)
    path = log/"replay.txt"
    with path.open("xb") as f:
        proc = subprocess.run(record["arguments"], cwd=log, env=env, stdout=f,
                              stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise RuntimeError("Replay failed. Inspect "+str(path))
    info = read_json(trace/"study.json")
    require(info["inputHash"] == manifest["inputHash"], "Trace does not match the input")
    verify(log, a, info["steps"])
    info["effectiveResistance"] = resistance_from_log(path, info["requestedResistance"])
    with (out/"summary.json").open("x", encoding="utf8") as f:
        json.dump(info, f, allow_nan=False, indent=2)
    return info


if __name__ == "__main__":
    print(json.dumps(replay(options()), indent=2))
