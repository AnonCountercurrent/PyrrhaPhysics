"""Assemble a named, ordered selection from independently approved training maps."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_sweep import model_from


def write(file,data):
    raw = (json.dumps(data,indent=2,allow_nan=False,ensure_ascii=False)+"\n").encode("utf8")
    with file.open("xb") as stream:
        stream.write(raw)
    return sha256(raw).hexdigest()


def call(command,expected=0):
    proc = subprocess.run(command,capture_output=True,timeout=600)
    require(proc.returncode==expected,repr(proc.stderr))
    lines = [json.loads(x) for x in proc.stdout.splitlines()]
    require(lines[-1]["phase"]==("complete","failed","cancelled")[expected],"Wrong completion state")
    return lines[-1],lines[:-1]


def create(bank,model):
    key=uuid4().hex
    path=bank.project/"data"/"pyrrha"/"atlases"/key/"selection.json"
    path.parent.mkdir(parents=True)
    poses=[]
    for name in bank.names:
        entry=bank.entries[name]
        snap=entry["snapshot"]
        data=bank.project/"data"/"pyrrha"/"bakes"/snap
        batch=entry["maps"]["batch"]
        selected=json.loads(checked(data/"textures"/"batch.json",batch))
        poses.append(dict(name=name,snapshotId=snap,snapshotSha256=selected["report"]["snapshotSha256"],
                          batchSha256=batch,frame=entry["frame"]))
    require(poses[0]["name"]=="Neutral","Expected neutral first")
    doc = dict(format="pyrrha.normalSelection",version=1,id=key,neutral=poses[0],layers=poses[1:],
               allowDistinctNodes=True,regions=["Elbow","Shoulder","Trunk"],
               weights=model.regions.ravel().tolist())
    stamp=write(path,doc)
    with path.with_suffix(".sha256").open("xb") as stream:
        stream.write((stamp+"\n").encode("ascii"))
    return path,stamp


def run(exe,study,digest,archive,expected,partial=False):
    start=perf_counter()
    project,bank,model=model_from(study,digest,partial,geometry="torso")
    proof=json.loads(checked(archive,expected))
    require(proof["bankSha256"]==bank.key and proof["studySha256"]==digest and
            proof["complete"]==bank.complete,"Incorrect trial inputs")
    path,stamp=create(bank,model)
    print("Selected",path.parent.name,stamp,flush=True)
    args=[str(exe),"inspect-atlas","--input",str(path),"--expect",stamp]
    t=perf_counter()
    result,progress=call(args)
    elapsed=perf_counter()-t
    again,events=call(args)
    require(again==result and progress==events,"Different repeated report")
    report=result["report"]
    require(report["selectionSha256"]==stamp and report["archiveSha256"]==proof["sha256"] and
            report["archiveBytes"]==proof["bytes"] and report["planeBytes"]==proof["dense"] and
            report["covered"]==865616 and report["padded"]==62300 and report["distinctNodes"] and
            [p["name"] for p in report["poses"]]==list(bank.names),"Unexpected trial atlas")
    require(sorted(p.name for p in path.parent.iterdir())==["selection.json","selection.sha256"],
            "Inspection published output")
    folder=project/"data"/("sleeve-selection-"+uuid4().hex[:8])
    folder.mkdir()
    record=dict(version=1,complete=bank.complete,selection=path.relative_to(project).as_posix(),
                stamp=stamp,firstSeconds=elapsed,bankSha256=bank.key,studySha256=digest,
                worker=sha256(exe.read_bytes()).hexdigest(),report=report,review=result["reviewSha256"],
                progress=progress,seconds=perf_counter()-start)
    key=write(folder/"check.json",record)
    print(report["archiveSha256"],report["archiveBytes"],round(elapsed,3))
    print(folder.name,key,round(record["seconds"],3))


if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("exe",type=Path)
    args.add_argument("study",type=Path)
    args.add_argument("digest")
    args.add_argument("archive",type=Path)
    args.add_argument("expected")
    args.add_argument("--partial",action="store_true")
    run(**vars(args.parse_args()))
