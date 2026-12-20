"""Check every motion summary against the independent per-step study."""
import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from settling import ranges
from sleeve_drape import Pattern, load, masks


def compare(part, name, width, windows, rows, count):
    passing = [w["end"] for w in windows if w["regions"][name]["motionOK"]]
    spans = ranges(passing)
    again = next((w["end"] for w in windows if passing and w["end"]>passing[0]
                  and not w["regions"][name]["motionOK"]),None)
    assert part["vertices"]==count and len(windows)==part["windows"]
    assert len(passing)==part["passed"] and part["passingEnds"]==spans[-64:]
    assert part["runs"]==len(spans) and part["firstPass"]==(passing[0] if passing else None)
    assert part["firstReturn"]==again
    assert part["twoWindows"]==bool(spans and spans[-1][1]==windows[-1]["end"]
                                    and spans[-1][1]-spans[-1][0]>=width)
    test = part["tail"]
    ref = windows[-1]["regions"][name]
    assert test["passed"]==ref["motionOK"]
    def close(x,y):
        assert math.isclose(x,y,abs_tol=1e-10,rel_tol=1e-12),(x,y)
    close(test["driftP95Mm"],ref["drift"])
    close(test["stepP95Mm"],ref["p95"])
    data = [r for r in rows if r["region"]==name]
    def peak(row):
        return float(row["peak_mm"])
    last = next((r for r in data[::-1] if peak(r)>1.),None)
    for field,row in [(part["lastOverPeak"],last),(part["worst"],max(data,key=peak)),
                      (test["peak"],max(data[-width:],key=peak))]:
        if row is None:
            assert field is None
        else:
            close(field["mm"],peak(row))
            assert field["frame"]==int(row["frame"]) and field["vertex"]==int(row["vertex"])


def check(worker, path):
    base = path.parents[3]
    study = load(path)
    info = load(base/"solve.json")
    take = info["versions"][study["pose"]]
    manifest = base.parents[1]/"cache"/"pyrrha"/study["job"]/"result.json"
    doc = load(manifest)
    assert doc["jobId"]==take["job"]==study["job"] and take["verified"]
    assert doc["outputHash"]==take["outputHash"] and doc["inputHash"]==take["reopenedHash"]
    settings = info["settings"]
    pattern = Pattern(True)
    mesh = pattern.refine(settings["segments"],settings["minimum_mm"])[0]
    ids = masks(pattern,mesh)["elbow"].tolist()
    assert doc["vertexCount"]==len(mesh.parents)
    req = dict(schemaVersion=1, manifestSha256=sha256(manifest.read_bytes()).hexdigest(),
               clothId=doc["clothId"], outputHash=doc["outputHash"], startFrame=study["arrival"],
               endFrame=doc["endFrame"], intervals=study["window"], vertices=ids)
    begin = time.perf_counter()
    p = subprocess.run([worker,"motion","--input",str(manifest)],input=json.dumps(req).encode(),
                       capture_output=True,timeout=90)
    seconds = time.perf_counter()-begin
    assert p.returncode==0,(p.returncode,p.stdout[-500:])
    result = json.loads(p.stdout.splitlines()[-1])
    assert result["phase"]=="complete" and result["fps"]==study["fps"]
    assert result["jobId"]==doc["jobId"] and result["topologyHash"]==doc["topologyHash"]
    assert all(result[k]==v for k,v in req.items() if k!="vertices")
    with path.with_name("frames.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    compare(result["whole"],"global",req["intervals"],study["windows"],rows,len(mesh.parents))
    compare(result["selection"],"elbow",req["intervals"],study["windows"],rows,len(ids))
    target = path.with_name("review-"+uuid4().hex[:8]+".json")
    with target.open("x",encoding="utf-8") as f:
        json.dump(dict(seconds=seconds, report=result),f,allow_nan=False,indent=2)
    print(base.name,study["pose"],target.name,round(seconds,3),"s",
          *(result[k]["passingEnds"] for k in ["whole","selection"]))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("worker")
    parser.add_argument("paths",nargs="+",type=Path)
    cfg = parser.parse_args()
    for file in cfg.paths:
        check(cfg.worker,file)
