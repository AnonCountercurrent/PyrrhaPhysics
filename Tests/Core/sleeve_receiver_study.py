"""Compare an incremental Maya capture, a timeline visit and the reloaded scene."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from time import perf_counter
from uuid import uuid4

import numpy as np

from pose_decode import unit
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_motion_field import TIMES, difference, read_pair
from sleeve_selection import write


def unpack(raw):
    require(len(raw)==395088,"Unexpected preview size")
    points = np.frombuffer(raw,"<f8",1702*3).reshape(-1,3)
    n,t,b = np.frombuffer(raw,"<f4",offset=1702*24).reshape(3,-1,3,3).astype(float)
    return points,np.stack([unit(a) for a in (t,b,n)],axis=2)


def run(probe,path,digest,axes,axes_digest):
    project = path.resolve().parents[2]
    doc = json.loads(checked(path,digest))
    ref = json.loads(checked(axes,axes_digest))
    info = doc["receiver"]
    key = info["id"]
    folder = project/"data"/"pyrrha"/"clipReceivers"/key
    header = json.loads(checked(folder/"receiver.json",info["sha256"]))
    task = json.loads(checked(project/doc["task"],doc["taskSha256"]))
    require(doc["version"]==1 and ref["sourceSha256"]==doc["taskSha256"]
            and task["proof"]["accepted"] and task["proof"]["verified"]
            and task["proof"]["manifestSha256"]==header["clipSha256"]
            and task["proof"]["snapshotSha256"]==header["snapshotSha256"]
            and task["summary"]["receiver"]==header["template"]
            and header["previewId"]==info["previewId"] and header["readerId"]==info["readerId"]
            and header["first"]==24 and header["last"]==143
            and [r["frame"] for r in header["samples"]]==TIMES
            and [r["frame"] for r in ref["records"]]==TIMES, "Mismatched capture evidence")
    checked(project/doc["scene"],doc["sceneSha256"])
    begin = perf_counter()
    p = subprocess.run([str(probe.resolve()),"validate",str(project),key,info["sha256"]],
                       capture_output=True,timeout=120)
    native = perf_counter()-begin
    require(p.returncode==0 and p.stdout.decode().split()==[header["clipId"],"24","143","1702"],
            "Native sample check failed: "+repr(p.stderr))
    reloaded = {r["frame"]:r for r in doc["reopened"]}
    require(len(reloaded)==11, "Incomplete reopen")
    rows = []
    with (folder/"receiver.bin").open("rb") as stream:
        for k,r in enumerate(header["samples"]):
            raw = stream.read(header["bytesPerFrame"])
            t = r["frame"]
            require(sha256(raw).hexdigest()==r["sha256"] and struct.unpack_from("<i",raw)[0]==t,
                    "Changed frame record")
            actual = unpack(raw[4:])
            pair = read_pair(axes.parent,ref["records"][k])
            row = dict(frame=t,timeline=difference(actual,pair[0]),skin=difference(actual,pair[1]))
            if t in reloaded:
                record=reloaded[t]
                other=checked(path.parent/record["file"],record["sha256"])
                row.update(reopened=difference(actual,unpack(other)))
            rows.append(row)
        require(not stream.read(1),"Unexpected trailing data")
    peaks={}
    for name in ("timeline","reopened","skin"):
        peaks[name] = {key:max((r[name][key],r["frame"]) for r in rows if name in r)
                       for key in rows[0]["timeline"]}
    print(peaks,native,flush=True)
    require(all(x[0]<.001 for name in ("timeline","reopened") for x in peaks[name].values())
            and peaks["skin"]["maxMm"][0]>10.,"Compared against the wrong receiver")
    result=dict(version=1,captureSha256=digest,axesSha256=axes_digest,receiver=info,
                nativeSeconds=native,peaks=peaks,frames=rows)
    out=project/"data"/("sleeve-receiver-check-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name,write(out/"check.json",result))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("probe",type=Path)
    p.add_argument("path",type=Path)
    p.add_argument("digest")
    p.add_argument("axes",type=Path)
    p.add_argument("axes_digest")
    run(**vars(p.parse_args()))
