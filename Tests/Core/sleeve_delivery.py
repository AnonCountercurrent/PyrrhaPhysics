"""Independently round-trip an approved selection through a self-contained atlas."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
from time import perf_counter
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_training import asset
from sleeve_selection import call,write


def run(exe,path,digest,archive,expected):
    start=perf_counter()
    evidence=json.loads(checked(path,digest))
    trial=json.loads(checked(archive,expected))
    project=path.resolve().parents[2]
    choice=asset(project,evidence["selection"])
    checked(choice,evidence["stamp"])
    report=evidence["report"]
    require(trial["bankSha256"]==evidence["bankSha256"] and
            trial["complete"]==evidence["complete"] and
            trial["sha256"]==report["archiveSha256"],"Wrong reference atlas")
    folder=choice.parent/"atlas"
    result,steps=call([str(exe),"publish-atlas","--input",str(choice),"--expect",evidence["stamp"],
                       "--review",evidence["review"],"--request",uuid4().hex])
    issued=perf_counter()-start
    require(result["report"]==evidence["report"] and result["reviewSha256"]==evidence["review"] and
            steps[-1]["phase"]=="publishingAtlas","Unexpected published metadata")
    atlas=result["atlasSha256"]
    data=checked(folder/"layers.bin",trial["sha256"])
    require(checked(archive.parent/"layers.bin",trial["sha256"])==data,"Cross-check differs")
    output=project/"data"/("sleeve-delivery-"+uuid4().hex[:8])
    dest=shutil.copytree(folder,output/"standalone")
    raw=checked(dest/"atlas.json",atlas)
    require(str(project).encode() not in raw and project.as_posix().encode() not in raw,
            "Embedded path in atlas")
    begin=perf_counter()
    again,_=call([str(exe),"verify-atlas","--input",str(dest/"atlas.json"),"--expect",atlas])
    require(again==result,"Delivered archive changed")
    info=dict(version=1,complete=evidence["complete"],selectionSha256=digest,bankSha256=evidence["bankSha256"],
              catalog=folder.relative_to(project).as_posix(),atlasSha256=atlas,review=result["reviewSha256"],
              report=report,elapsedPublish=issued,elapsedVerify=perf_counter()-begin,
              standaloneBytes=sum(p.stat().st_size for p in dest.iterdir()),progress=steps)
    stamp=write(output/"delivery.json",info)
    print(atlas,info["standaloneBytes"],round(issued,3),round(info["elapsedVerify"],3))
    print(output.name,stamp)


if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("exe",type=Path)
    args.add_argument("path",type=Path)
    args.add_argument("digest")
    args.add_argument("archive",type=Path)
    args.add_argument("expected")
    run(**vars(args.parse_args()))
