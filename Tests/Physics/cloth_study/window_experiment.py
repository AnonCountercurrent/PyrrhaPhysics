"""Run the contact-window probe on fresh copies of captured inputs only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

from study_trace import read_json, require


def duplicate(manifest, destination):
    require(manifest.name in ("pair.json", "job.json"), "Expected a job or pair")
    root = manifest.parent
    require(not destination.exists(), "Use a new directory")
    cache = destination / "cache/pyrrha"
    cache.mkdir(parents=True)
    members = [root.name]
    if manifest.name == "pair.json":
        members = [m["jobId"] for m in read_json(manifest)["members"]]
        (cache/root.name).mkdir()
        shutil.copyfile(manifest, cache/root.name/manifest.name)
    for member in members:
        require(member and Path(member).name == member and member not in (".", ".."), "Invalid member")
        a, b = root.parent/member, cache/member
        b.mkdir()
        shutil.copyfile(a/"job.json", b/"job.json")
        for p in (a/"input").iterdir():
            require(p.is_file() and not p.is_symlink(), "Expected flat file inputs")
        shutil.copytree(a/"input", b/"input")
    return cache/root.name/manifest.name


def request_for(manifest, first, last, grab, body):
    parent = manifest.parent
    # Joint runs replay the original, independently verified combined input.
    job = read_json(parent/"simulation/job.json" if manifest.name == "pair.json" else manifest)
    return dict(schema=1, input=job["inputHash"], topology=job["topologyHash"],
                first=first, last=last, grab=grab, body=body)


def run(build, source, destination, request, substeps=False, cancel_after=None, control=False):
    require(not control or request is None, "Control cannot capture a window")
    path = duplicate(source, destination)
    worker = "PyrrhaWindowProbe" if request is not None or control else "PyrrhaCudaWorker"
    cmd = [build/"Release"/(worker+".exe"), "layers" if path.name == "pair.json" else "run",
           "--job", path]
    if substeps:
        cmd.append("--record-substeps")
    payload = b"null" if control else b""
    if request is not None:
        payload = json.dumps(request, sort_keys=True).encode()
        (destination/"request.json").write_bytes(payload)
    runtime = (build/"runtime.txt").read_text().strip().splitlines()
    env = dict(os.environ, PATH=os.pathsep.join(runtime+[os.environ["PATH"]]))
    with (destination/"engine.log").open("xb") as log:
        start = time.perf_counter()
        with subprocess.Popen(cmd, cwd=destination, env=env, stdin=subprocess.PIPE,
                              stdout=log, stderr=subprocess.STDOUT) as proc:
            try:
                proc.communicate(input=payload, timeout=cancel_after or 600)
            except subprocess.TimeoutExpired:
                (path.parent/"cancel.request").touch()
                try:
                    proc.communicate(timeout=60)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise
        elapsed = time.perf_counter()-start
    report = dict(rc=proc.returncode, worker=worker, wallS=elapsed, substeps=substeps,
                  manifest=path.relative_to(destination).as_posix())
    (destination/"trial.json").write_text(json.dumps(report), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("build", "source", "destination"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--steps", type=int, nargs=2)
    parser.add_argument("--body")
    parser.add_argument("--grab")
    parser.add_argument("--substeps", action="store_true")
    parser.add_argument("--control", action="store_true", help="Same test backend without recording")
    a = parser.parse_args()
    source = a.source.resolve()
    q = None
    if a.steps:
        require(a.grab and a.body, "Choose a combined Grab id and a collider id")
        q = request_for(source, *a.steps, a.grab, a.body)
    trial = run(a.build.resolve(), source, a.destination.resolve(), q, a.substeps, control=a.control)
    print(trial)
    raise SystemExit(trial["rc"])
