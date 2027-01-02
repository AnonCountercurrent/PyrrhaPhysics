"""Serial Worker runs for matched prediction and restart inputs.

No production directory is a destination. Outputs of research DLLs must
stay inside the experiment and must not be attached to a scene.
"""
import argparse
import csv
import hashlib
from pathlib import Path

from worker_timing import one, require, read_json

MODES = ("job", "predict", "off", "trace", "skip", "half")


def signature(job):
    return {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in (job/"input").glob("*.bin")}


def times(build, modules, shots, root, loops=6):
    root.mkdir(parents=True)
    writer = None
    with (root/"timing.csv").open("x", encoding="utf-8-sig", newline="") as f:
        for name, paths in shots.items():
            original, predicted = (Path(p).resolve() for p in paths)
            a = read_json(original/"job.json")["physics"]
            b = read_json(predicted/"job.json")["physics"]
            require(not a["solver"].get("velocityPrediction"),"Use a cold original")
            a["solver"]["velocityPrediction"] = True
            require(a == b and signature(original) == signature(predicted), "Different study inputs")
            for rep in range(loops+1):
                # Alternating distances on a six-case Latin square.
                for pos,j in enumerate(range(6) if not rep else [0,1,5,2,4,3]):
                    trial = MODES[(j+max(0,rep-1)) % len(MODES)]
                    job = original if trial == "job" else predicted
                    overlay = modules if trial not in ("job", "predict") else None
                    policy = trial if trial in ("trace", "skip", "half") else None
                    dest = root/name/(trial+"-"+str(rep))
                    baseline = root/name/(("job" if trial == "job" else "predict")+"-0")/"cache/pyrrha"/job.name
                    r = one(build,job,dest,modules=overlay,policy=policy,baseline=baseline)
                    print(name, rep, trial, r["code"], r.get("newton"), r.get("workerS"), flush=True)
                    if r["code"]:
                        raise RuntimeError("Worker failed. Inspect "+str(dest))
                    require(r["velocityPrediction"] == (trial != "job"), "Unexpected effective mode")
                    require((dest/"trials.csv").exists() == (trial == "trace"), "Wrong recorder")
                    if writer is None:
                        writer = csv.DictWriter(f,["case","round","position","trial"]+list(r))
                        writer.writeheader()
                    writer.writerow(dict(r,case=name,round=rep,position=pos,trial=trial))
                    f.flush()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("build","modules","shots","output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--loops",type=int,default=6)
    opts = cli.parse_args()
    times(opts.build.resolve(), opts.modules.resolve(), read_json(opts.shots),
          opts.output.resolve(), opts.loops)
