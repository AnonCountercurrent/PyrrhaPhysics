"""Cross-process replay of small, immutable jobs with a versioned PT sidecar.

Run save and restore with separate work directories and identical options.
The JSON guards accidental mismatch, not untrusted checkpoint files.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from static_plate import request_job


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def tree(root):
    entries = {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob("*")) if p.is_file()}
    if not entries:
        raise ValueError("Missing or empty checkpoint tree "+str(root))
    return entries


def config(exe, modules, job, opts, work, step):
    scene = json.loads((job/"job.json").read_bytes())
    return dict(version="cloth-pt-3", step=step, scene=sha(job/"job.json"), samples=tree(job/"input"),
                arguments=opts, request=sha(work/"anchor.in"), executable=sha(exe),
                modules={p.name: sha(p) for p in sorted(modules.glob("*.dll"))},
                bodies=[scene["clothId"]]+[b["id"] for b in scene["physics"]["colliders"]])


def guard(settings, folder, engine):
    return dict(settings=settings, prefix=sha(folder/"prefix.bin"), anchors=sha(folder/"anchor.state"),
                world=tree(engine))


def verified(settings, folder, prior):
    manifest = json.loads((prior/"checkpoint.json").read_bytes())
    world = prior/"trace/engine"
    if manifest != guard(settings, prior, world):
        raise ValueError("Research checkpoint inputs or history changed")
    for name in ("prefix.bin", "anchor.state"):
        shutil.copyfile(prior/name, folder/name)
    shutil.copytree(world, folder/"prior-engine")
    if manifest != guard(settings, folder, folder/"prior-engine"):
        raise ValueError("Incomplete checkpoint transfer")


def run(exe, runtime, modules, job, work, step=0, prior=None, tol=".00001", pred="job", delta=.00005,
        bridge=True, mode="loads"):
    main = json.loads((job/"job.json").read_bytes())
    last = main["physics"]["substeps"]*(main["endFrame"]-main["startFrame"])
    if not 0 <= step < last or (prior and not step):
        raise ValueError("Cut must be inside the replay")
    work.mkdir(parents=True)
    request_job(work, job, delta, True, bridge, True)
    (work/"prediction.in").touch(exist_ok=False)
    opts = [mode, "job", tol, pred]
    if step:
        settings = config(exe, modules, job, opts, work, step)
        if prior:
            verified(settings, work, prior)
        (work/"cut.in").write_text(("restore " if prior else "save ")+str(step), encoding="ascii")
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(modules)]+list(runtime)+[env["PATH"]])
    with (work/"run.txt").open("xb") as f:
        args = [exe, modules, job/"job.json", work/"trace"]+opts
        subprocess.run(args, env=env, cwd=work, stdout=f, stderr=subprocess.STDOUT, check=True)
    with (work/"accepted-anchors.csv").open() as f:
        seen = [int(row["step"]) for row in csv.DictReader(f)]
    if seen != list(range(step+1 if prior else 1, last+1)):
        raise ValueError("Unexpected anchor commit sequence")
    if step and not prior:
        saved = guard(settings, work, work/"trace/engine")
        with (work/"checkpoint.json").open("x", encoding="utf8") as f:
            json.dump(saved, f, indent=2)
    return json.loads((work/"trace/study.json").read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ["exe", "build", "modules", "job", "work"]:
        cli.add_argument(key, type=Path)
    cli.add_argument("--step", type=int, default=0)
    cli.add_argument("--prior", type=Path)
    cli.add_argument("--tol", default=".00001")
    cli.add_argument("--pred", default="job", choices=("job", "cold", "predict"))
    a = cli.parse_args()
    print(run(a.exe.resolve(), (a.build/"runtime.txt").read_text("utf-8-sig").splitlines(),
              a.modules.resolve(), a.job.resolve(), a.work.resolve(), a.step, a.prior, a.tol, a.pred))
