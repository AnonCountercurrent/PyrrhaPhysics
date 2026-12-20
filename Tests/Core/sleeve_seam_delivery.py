"""Generate and validate a new motion package against an existing verified fixture."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_selection import write


def run(worker, task, digest):
    base = task.resolve().parent.parent
    project = base.parent
    doc = json.loads(checked(task,digest))
    prior = doc["result"]
    r = prior["report"]
    require(base.name=="data" and prior["verified"] and r["count"]==120 and
            r["firstFrame"]==24 and r["lastFrame"]==143 and r["substeps"]==8 and
            "seamPadding" not in r and r["texture"]["width"]==1024, "Wrong original")
    checked(project/doc["input"],doc["sha256"])
    original = base/"pyrrha"/"clipMaps"/prior["id"]/"motion.json"
    checked(original,prior["batchSha256"])
    key = uuid4().hex
    folder = base/("sleeve-cut-"+key[:8])
    folder.mkdir()
    stamp = sha256(worker.read_bytes()).hexdigest()
    args = ["--project",str(project),"--receiver",r["receiverId"],"--expect",r["receiverSha256"]]
    timings = {}

    def invoke(mode, extra):
        require(sha256(worker.read_bytes()).hexdigest()==stamp, "Changed worker")
        start = perf_counter()
        print(mode, flush=True)
        with (folder/(mode+".jsonl")).open("xb") as log:
            cmd = [str(worker),mode]+args+extra+["--request",uuid4().hex]
            status = subprocess.run(cmd, stdout=log, stderr=subprocess.PIPE, timeout=1800)
        events = [json.loads(line) for line in (folder/(mode+".jsonl")).read_bytes().splitlines()]
        require(status.returncode==0 and events[-1]["phase"]=="complete", str(events[-1]))
        result = events[-1]
        timings[mode] = dict(seconds=perf_counter()-start, events=len(events))
        write(folder/(mode+".json"),result)
        print(mode, timings[mode], result.get("batchSha256"), flush=True)
        return result

    inspection = invoke("inspect-motion",["--seam-padding"])
    info = inspection["report"]
    require(info["seamPadding"]==dict(algorithm="cutLinear",version=1,pixels=10048)
            and inspection["reviewSha256"]!=prior["reviewSha256"] and
            info["samplesSha256"]!=r["samplesSha256"] and
            {k:v for k,v in info.items() if k not in ("samplesSha256","seamPadding")}==
            {k:v for k,v in r.items() if k!="samplesSha256"}, "Receiver, motion or risks changed")
    done = invoke("render-motion",["--id",key,"--review",inspection["reviewSha256"],"--seam-padding"])
    require(done["report"]==info and not done["verified"] and done["id"]==key, "Changed review")
    result = invoke("verify-motion",["--id",key,"--batch",done["batchSha256"]])
    require(result==dict(done,verified=True), "Verification mismatch")
    checked(original,prior["batchSha256"])
    checked(base/"pyrrha"/"clipMaps"/key/"motion.json",result["batchSha256"])
    out = dict(version=1, baseline=task.resolve().relative_to(project).as_posix(), baselineSha256=digest,
               input=doc["input"],sha256=doc["sha256"], workerSha256=stamp, timing=timings,
               inspection=inspection, result=result)
    print(folder.name,write(folder/"task.json",out))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("worker",type=Path)
    p.add_argument("task",type=Path)
    p.add_argument("digest")
    run(**vars(p.parse_args()))
