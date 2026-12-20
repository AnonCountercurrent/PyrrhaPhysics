"""Audit verified failures of single pressure, paired lift and rapid pressure trials."""
import argparse
from hashlib import sha256
import itertools
import json
from pathlib import Path
import re
import struct
import subprocess
from uuid import uuid4

import numpy as np

from gap_bounds import verify
from pressure_study import import_bytes, load, save, stamp


def records(studies):
    jobs = {}
    root = None
    for filename,checksum in studies:
        path = Path(filename).resolve()
        if root is None:
            root = path.parents[1]
            assert root.name=="data" and (root.parent/"workspace.mel").is_file()
        assert path.parents[1]==root and stamp(path)==checksum
        data = load(path)
        if path.name=="evidence.json":
            pairs = [(r["job"],r["record"]) for m in data["cases"] for r in m["rows"] if "record" in r]
        elif path.name=="cases.json":
            pairs = [(r["job"],r["first"]["digest"]) for b in data["columns"] for r in b["rows"] if "first" in r]
        elif path.name=="speed.json":
            pairs = [(r["job"],r["first"]["digest"]) for r in data["cases"].values() if "first" in r]
        else:
            raise ValueError(path.name)
        for job,digest in pairs:
            assert re.fullmatch("[a-f0-9]{32}",job)
            assert jobs.setdefault(job,digest)==digest
    return root,jobs


def load_scene(job,sha):
    binary = job/"contact-failure.bin"
    data = binary.read_bytes()
    assert sha256(data[:-64]).hexdigest()==data[-64:].decode()==sha
    magic,step,n = struct.unpack_from("<8sII",data)
    assert magic==b"PYRFAIL1"
    report = json.loads(data[16:16+n])
    assert report["step"]==step and report["jobId"]==job.name
    doc = load(job/"job.json")
    assert report["inputHash"]==doc["inputHash"]
    points = np.frombuffer(data[16+n:-64],"<f4").reshape(-1,3)
    cloth = (points[:doc["vertexCount"]].astype(float)*1000,import_bytes(job,doc["triangles"]))
    faces = import_bytes(job,doc["colliderTriangles"])
    animation = import_bytes(job,doc["motion"])[step]
    bodies = {}
    start = len(cloth[0])
    vertex = face = 0
    for body in report["colliders"]:
        n,m = body["vertices"],body["triangles"]
        topo = faces[face:face+m]
        assert np.array_equal(points[start:start+n],animation[vertex:vertex+n])
        bodies[body["id"]] = {side:(points[start+i*n:start+(i+1)*n].astype(float)*1000,topo)
                              for i,side in enumerate(("target","proxy"))}
        start += 2*n
        vertex += n
        face += m
    assert start==len(points) and vertex==len(animation) and face==len(faces)
    return report,cloth,bodies,doc["physics"]["selfContact"]


def inspect(job,review,sha):
    assert not (job/"result.json").exists()
    report,cloth,bodies,self_contact = load_scene(job,sha)
    def call(a,b):
        query = dict(schemaVersion=1,jobId=job.name,inputHash=report["inputHash"],recordSha256=sha,
                     colliderId=a["id"],otherColliderId=b["id"])
        p = subprocess.run([str(review),"contact-gap","--input",str(job/"job.json")],
                           capture_output=True,input=json.dumps(query).encode(),timeout=60)
        assert p.returncode==0,p.stdout[-500:]
        events = [json.loads(line) for line in p.stdout.splitlines()]
        assert [e["phase"] for e in events]==["verifying","measuring","complete"]
        item = events[-1]
        assert item["failure"]==report and item["recordSha256"]==sha and item["gap"]["options"]==query
        assert item["gap"]["selfContact"] is self_contact
        return item["gap"]

    rows = []
    for a,b in itertools.combinations(report["colliders"],2):
        pair = call(a,b)
        reverse = call(b,a)
        assert pair==call(a,b)
        limits = (a["requiredMm"],b["requiredMm"],report["thicknessMm"],report["toleranceMm"])
        checks = {}
        for side in ("target","proxy"):
            x,y = pair[side],reverse[side]
            assert x["firstM"]==y["secondM"] and x["secondM"]==y["firstM"]
            assert x["state"]==y["state"] and x["requiredMm"]==y["requiredMm"]
            assert x["firstFace"]==y["secondFace"] and x["secondFace"]==y["firstFace"]
            assert len(x["hits"])==len(y["hits"])
            for u,v in zip(x["hits"],reversed(y["hits"])):
                assert u["face"]==v["face"] and u["sign"]==-v["sign"]
                assert abs(u["distanceMm"]+v["distanceMm"]-x["spanMm"])<1.e-6
            checks[side] = verify(x,cloth,bodies[a["id"]][side],bodies[b["id"]][side],limits,self_contact)
        rows.append(dict(pair=pair,checks=checks))
    assert not (job/"result.json").exists()
    return dict(report=report,rows=rows)


def run(review, studies):
    if not __debug__:
        raise RuntimeError("Assertions required")
    root,jobs = records(studies)
    assert review.name=="PyrrhaReviewWorker.exe"
    folder = root/("gap-proof-"+uuid4().hex[:8])
    folder.mkdir()
    index = dict(version=1,review=stamp(review),studies=[s[1] for s in studies],cases=[])
    print(folder.name,flush=True)
    for job,sha in jobs.items():
        result = inspect(root.parent/"cache"/"pyrrha"/job,review,sha)
        digest = save(folder/(job+".json"),result)
        cases = [r["checks"] for r in result["rows"]]
        print(job,len(cases),[r["target"]["slackMm"] for r in cases],flush=True)
        index["cases"].append(dict(job=job,record=sha,digest=digest,checks=cases))
    assert stamp(review)==index["review"]
    print(folder.name,save(folder/"checks.json",index),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("review",type=Path)
    parser.add_argument("--study",dest="studies",nargs=2,action="append",required=True)
    run(**vars(parser.parse_args()))
