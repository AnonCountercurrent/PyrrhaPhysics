"""Interrupt a private save probe after its PT sidecar appears, then start fresh."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import time

from anchor_recovery import config, run, verified
from static_plate import request_job
from study_trace import require


def exercise(exe, build, modules, job, root, cut):
    scene = json.loads((job/"job.json").read_bytes())
    last = scene["physics"]["substeps"]*(scene["endFrame"]-scene["startFrame"])
    require(0 < cut < last, "Cut must be inside the replay")
    root.mkdir(parents=True)
    work, rejected = root/"interrupted", root/"refused"
    work.mkdir()
    rejected.mkdir()
    modules, job = modules.resolve(), job.resolve()
    runtime = (build/"runtime.txt").read_text(encoding="utf-8-sig").splitlines()
    request_job(work,job,.00005,True,True,True)
    (work/"prediction.in").touch(exist_ok=False)
    (work/"cut.in").write_text("save "+str(cut),encoding="ascii")
    opts = ["loads","job",".00001","predict"]
    settings = config(exe,modules,job,opts,work,cut)
    args = [exe,modules,job/"job.json",work/"trace"] + opts
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules)]+runtime+[env["PATH"]])
    with (work/"child.txt").open("xb") as log:
        proc = subprocess.Popen(args,cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            start = time.monotonic()
            while True:
                if proc.poll() is not None:
                    raise ValueError("Probe exited before cancellation")
                if time.monotonic()-start > 120:
                    raise TimeoutError("No checkpoint within two minutes")
                state = work/"anchor.state"
                if state.exists() and state.stat().st_size > 256:
                    proc.terminate()
                    proc.wait(timeout=15)
                    break
                try:
                    proc.wait(timeout=.025)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    require(proc.returncode != 0 and not (work/"trace/study.json").exists()
            and not (work/"checkpoint.json").exists(), "Probe did not stop mid-run")
    try:
        verified(settings,rejected,work)
    except FileNotFoundError as e:
        require(Path(e.filename).name=="checkpoint.json" and not list(rejected.iterdir()),
                "Expected an unpublished marker and an empty destination")
    else:
        raise ValueError("Partial state accepted")
    result = run(exe,runtime,modules,job,root/"fresh",pred="predict")
    with (root/"fresh/anchor-pairs.csv").open() as f:
        first = next(csv.DictReader(f))
    require(first["source"]=="0" and float(first["u0"])==0 and float(first["v0"])==0,
            "Unexpected state on first contact")
    return dict(cut=cut, exitCode=proc.returncode, bytes=state.stat().st_size, refused=True,
                freshSteps=result["steps"], firstStep=int(first["step"]), firstSource=int(first["source"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("exe","build","modules","job","root"):
        cli.add_argument(k,type=Path)
    cli.add_argument("--cut",type=int,default=240)
    opts = cli.parse_args()
    print(json.dumps(exercise(opts.exe.resolve(),opts.build,opts.modules,opts.job,opts.root.resolve(),opts.cut)))
