"""Measure isolated projection phases on a pinned synthetic sweep."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter
from uuid import uuid4

import numpy as np


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(source,stamp,probe,mode,repeat):
    assert digest(source)==stamp
    doc = json.loads(source.read_bytes())
    assert doc["mode"]=="project" and 1<=repeat<=6
    items = [(key,n) for key,n in (("knots",1),("elbow",25),("shoulder",8),("together",15),
                                    ("together",24),("opposed",20),("sparse",6))]
    root = source.parents[1]/("sleeve-timing-"+uuid4().hex[:8])
    root.mkdir()
    runs = {}
    for group,k in items:
        name = "%s-regional-%03d"%(group,k)
        record, = [x for x in doc["records"] if x["folder"]==name]
        path = source.parent/name/"input.bin"
        assert digest(path)==record["inputSha256"]
        runs[name]=[]
        for attempt in range(repeat):
            target = root/(name+"-%d.bin"%attempt)
            begin = perf_counter()
            call = subprocess.run([probe,path,target,mode],capture_output=True,timeout=120)
            elapsed = perf_counter()-begin
            assert call.returncode==0,call.stderr
            result = json.loads(call.stdout)
            result["elapsed"]=elapsed
            assert result["status"]==record["status"] and target.exists()==bool(result["final"])
            if target.exists():
                before = path.with_name("points.bin")
                assert digest(before)==record["pointSha256"]
                result["sha256"]=digest(target)
                result["maxDriftMm"]=float(np.linalg.norm(
                    np.fromfile(before,"<f4").astype(float).reshape(-1,3)-
                    np.fromfile(target,"<f4").astype(float).reshape(-1,3),axis=1).max()*1.e3)
                if mode in ("project","profile","ordered") or record["status"]=="unchanged":
                    assert result["sha256"]==record["pointSha256"] and result["final"]["ok"]
                if attempt:
                    assert result["sha256"]==runs[name][0]["sha256"]
            runs[name].append(result)
        print(name,round(elapsed,3),*[round(result.get("timing",{}).get(s,0),4)
              for s in ("near","project","accept","calls","maxPlanes")],
              round(result.get("maxDriftMm",0),6),flush=True)
    raw = json.dumps(dict(version=1,source=stamp,mode=mode,runs=runs,probe=digest(probe)),
                     indent=2,allow_nan=False).encode()
    path = root/"timing.json"
    path.write_bytes(raw)
    print(root.name,digest(path))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("stamp")
    p.add_argument("probe",type=Path)
    p.add_argument("--mode",default="profile")
    p.add_argument("--repeat",type=int,default=2)
    run(**vars(p.parse_args()))
