"""Compare the complete cut-aware package to the original on its real capture."""
import argparse
import json
import re
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from sleeve_catalog import require
from sleeve_collar_check import Comparison
from sleeve_kinematics import checked
from sleeve_map_delivery import read
from sleeve_map_reopen import source
from sleeve_motion_field import Shot, TIMES
from sleeve_seam_study import delivered
from sleeve_selection import write


def run(reference, refsha, original, prior, receipt, stamp):
    start = perf_counter()
    shot = Shot(reference,refsha)
    result = json.loads(checked(original,prior))["result"]
    current = json.loads(checked(receipt,stamp))
    # Image comparison does not depend on completing solver replay. Use the
    # separate final verification, not this receipt, for material installation.
    require(current["phase"]=="complete" and current["verified"] is False and
            re.fullmatch("[a-f0-9]{32}",current["id"]) and current["id"]!=result["id"] and current["batchSha256"]!=result["batchSha256"],
            "Expected a new output")
    old = source(shot.project,result)
    folder = shot.base.parent/"pyrrha"/"clipMaps"/current["id"]
    meta = json.loads(checked(folder/"motion.json",current["batchSha256"]))
    review = meta["review"]
    require(meta["id"]==current["id"] and meta["reviewSha256"]==current["reviewSha256"]
            and review==current["report"] and review["snapshotSha256"]==shot.info["snapshotSha256"]
            and review["clipId"]==shot.info["clip"] and review["seamPadding"]==
            dict(algorithm="cutLinear",version=1,pixels=10048) and
            {k:v for k,v in review.items() if k not in ("seamPadding","samplesSha256")}==
            {k:v for k,v in result["report"].items() if k!="samplesSha256"} and
            [f["frame"] for f in meta["frames"]]==TIMES, "Motion settings changed")
    check = Comparison(shot)
    old_bytes, new_bytes = 0,0
    for i,row in enumerate(meta["frames"]):
        old_row = old[1][i]
        require({k:v for k,v in row.items() if k!="normal"}==
                {k:v for k,v in old_row.items() if k!="normal"}, "Changed motion channel or statistics")
        for field in ("risk","deviation"):
            require(np.array_equal(read(folder,row,field),read(old[0],old_row,field)), "Changed "+field)
        t = row["frame"]
        _,hn,preview,_,_ = shot.samples_at(t)
        baseline,axes = delivered(old,t,preview)
        image = read(folder,row,"normal")
        check.add(t,baseline,image,hn,axes)
        old_bytes += old_row["normal"]["bytes"]
        new_bytes += row["normal"]["bytes"]
        if t%10==5:
            print(t, check.frames[-1]["changed"], check.frames[-1]["maxDegrees"], flush=True)
    stats = check.finish()
    target = shot.base.parent/("sleeve-delivered-"+uuid4().hex[:8])
    target.mkdir()
    stats.update(version=1, reference=refsha, baseline=prior, receipt=stamp, id=current["id"],
                 before=result["batchSha256"], after=current["batchSha256"], seconds=perf_counter()-start,
                 oldBytes=old_bytes,newBytes=new_bytes)
    print(target.name,write(target/"comparison.json",stats))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for a,b in (("reference","refsha"),("original","prior"),("receipt","stamp")):
        p.add_argument(a,type=Path)
        p.add_argument(b)
    run(**vars(p.parse_args()))
