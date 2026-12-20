"""Compare fixed-topology pose fitting against a direct material-anchor wrap.

All linear algebra is in metres. Candidates are discrete, never a guarantee for
the motion between them. The Maya receiver is not modified by this program.
"""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import subprocess
from uuid import uuid4

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

from sleeve_drape import load, import_bytes, Pattern, ELBOW, distances
from pose_decode import stats, angle


def data(base,name):
    meta = load(base/"solve.json")
    item = meta["versions"][name]
    job = base.parents[1]/"cache"/"pyrrha"/item["job"]
    spec = load(job/"job.json")
    result = load(job/"result.json")
    assert item["verified"] and item["outputHash"]==result["outputHash"]
    assert item["reopenedHash"]==result["inputHash"]==spec["inputHash"]
    assert meta["settings"]["segments"]==7 and not meta["settings"]["minimum_mm"]
    out = import_bytes(job,result["positions"])
    high = out[meta["end"]]
    assert sha256(high).hexdigest()==result["frameHashes"][-1]
    body = import_bytes(job,spec["motion"])[-1]
    body_faces = import_bytes(job,spec["colliderTriangles"])
    pattern = Pattern(True)
    mesh = pattern.refine(7)[0]
    high_faces = import_bytes(job,spec["triangles"])
    assert np.array_equal(mesh.faces,high_faces)
    return pattern,mesh,high.astype(float),out[0].astype(float),body,body_faces,meta,item


def normals(x,faces):
    p = x[faces]
    return np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])


def observations(pattern,mesh,rest):
    # A single sample per corner integrated using lumped bind area weights.
    ids = np.repeat(np.arange(len(mesh.parents)),[len(i) for i in mesh.parents])
    cols,w = np.asarray([pair for row in mesh.parents for pair in row]).T
    transfer = sparse.csr_matrix((w.astype(float)/mesh.segments,(ids,cols)))
    n = len(pattern.points)
    assert np.max(np.abs(transfer@rest[:n]-rest))<5.e-7
    faces = np.array(mesh.faces)
    area = np.linalg.norm(normals(rest,faces),axis=1)
    masses = np.bincount(faces.ravel(),weights=np.repeat(area/3,3))
    assert (masses>0).all()
    # Normalize so one unit of regularization is comparable across densities.
    weights = masses*n/masses.sum()
    edges = np.array(pattern.faces)
    i,j = edges.ravel(),np.roll(edges,-1,axis=1).ravel()
    links = sparse.csr_matrix((np.ones(len(i)),(i,j)),shape=(n,n))
    links = links.maximum(links.T)
    degree = np.asarray(links.sum(axis=1)).ravel()
    lap = sparse.eye(n)-sparse.diags(1/degree)@links
    return transfer,weights,lap


def candidates(high,skin,obs):
    transfer,weights,lap = obs
    result = dict(skin=skin,anchor=high[:len(skin)])
    wt = transfer.T@sparse.diags(weights)
    system = wt@transfer
    rhs = wt@(high-transfer@skin)
    for strength in [0,.01,.03,.1,.3,1.,3.,10.,30.,100.]:
        key = "fit{:g}".format(strength)
        result[key] = skin+spsolve((system+strength*(lap.T@lap)).tocsc(),rhs)
    return result


def probe(folder,program,positions,faces,body,body_faces,gap=1.,budget=6.):
    source = folder/"trials.bin"
    out = folder/"corrected.bin"
    with source.open("xb") as f:
        f.write(struct.pack("<ddII",gap*.001,budget*.001,len(body),len(body_faces)))
        np.asarray(body,"<f4").tofile(f)
        np.asarray(body_faces,"<u4").tofile(f)
        f.write(struct.pack("<III",len(next(iter(positions.values()))),len(faces),len(positions)))
        np.asarray(faces,"<u4").tofile(f)
        for x in positions.values():
            np.asarray(x,"<f4").tofile(f)
    p = subprocess.run([str(program),str(source),str(out)],timeout=120,capture_output=True)
    assert p.returncode==0,p.stderr
    rows = list(csv.DictReader(io.StringIO(p.stdout.decode("ascii"))))
    assert len(positions)==len(rows)
    result = {}
    with out.open("rb") as f:
        for (key,x),row in zip(positions.items(),rows):
            candidate = None
            if row["body"] is not None:
                candidate = np.fromfile(f,"<f4",x.size).reshape(x.shape).astype(float)
                assert float(row["body"])>=gap and float(row["delta"])<=budget
            result[key] = (candidate,{k:float(v) for k,v in row.items() if v is not None})
        assert not f.read(1)
    return result


def metrics(x,skin,high,faces,high_faces,obs,elbow):
    transfer,weights,_ = obs
    err = distances(transfer@x,high)
    orig = normals(skin,faces)
    norm = normals(x,faces)
    a = np.linalg.norm(norm,axis=1)/np.linalg.norm(orig,axis=1)
    flip = np.einsum("ij,ij->i",orig,norm)<=0
    tri = x[faces]
    before = skin[faces]
    edge = np.linalg.norm(tri-np.roll(tri,1,axis=1),axis=2)
    ratio = edge/np.linalg.norm(before-np.roll(before,1,axis=1),axis=2)
    deviation = angle(np.repeat(norm,len(high_faces)//len(faces),axis=0),normals(high,high_faces))
    return dict(mm=stats(err),rmsMm=float(np.sqrt(np.average(err**2,weights=weights))),
                elbowMm=stats(err[elbow]),normalDeg=stats(deviation),relativeMm=stats(distances(x,skin)),
                opposite=int(flip.sum()),areaMin=float(a.min()),areaMax=float(a.max()),
                ratioMin=float(ratio.min()),ratioMax=float(ratio.max()),
                minSine=float((np.linalg.norm(norm,axis=1)[:,None]/(edge*np.roll(edge,-1,axis=1))).min()))

def inputs(path):
    from sleeve_normals import Snapshot
    take = load(path)
    base = path.parents[1]
    name = take["pose"]
    pattern,mesh,high,rest,body,bf,meta,item = data(base,name)
    snap = Snapshot(path,pattern)
    assert snap.meta["receiver"]["kind"]=="mesh"
    x,_,skin,_,_,_ = snap.at(meta["end"])
    assert distances(high,x).max()<.001 and np.array_equal(snap.lf,pattern.faces)
    obs = observations(pattern,mesh,rest)
    elbow = obs[0]@np.array([float(s==1 and abs(t-ELBOW)<=9) for s,t,_ in pattern.tags])>=.5
    return dict(skin=skin,high=high,faces=snap.lf,high_faces=snap.hf,obs=obs,elbow=elbow),body,bf


def compare(path,program):
    info = load(path)
    args,body,bf = inputs(path)
    cases = candidates(args["high"],args["skin"],args["obs"])
    folder = path.parent/("fit-"+uuid4().hex[:8])
    folder.mkdir()
    results = probe(folder,program,cases,args["faces"],body,bf)
    report = dict(source=info,sample=path.name,settings=dict(gapMm=1.,limitMm=6.),cases={})
    for label,(candidate,row) in results.items():
        before = metrics(cases[label].astype("<f4").astype(float),**args)
        trial = dict(contact=row,before=before)
        report["cases"][label] = trial
        line = [label,round(row["bodyBefore"],3),int(row["cutsBefore"]),
                round(row["delta"],3),int(row["state"])]
        if candidate is not None:
            after = metrics(candidate,**args)
            trial["after"] = after
            line.extend([int(row["cuts"]),round(row["self"],3),after["opposite"]])
            line.extend(round(v,3) for v in (after["areaMin"],after["minSine"],after["mm"]["p95"],
                         after["elbowMm"]["p95"],after["rmsMm"],after["normalDeg"]["p95"]))
            file = folder/(label+".f32")
            with file.open("xb") as f:
                candidate.astype("<f4").tofile(f)
            trial["digest"] = sha256(file.read_bytes()).hexdigest()
        print(*line)
    with (folder/"metrics.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(info["pose"],folder.name)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("program",type=Path)
    parser.add_argument("samples",type=Path,nargs="+")
    cfg = parser.parse_args()
    for p in cfg.samples:
        compare(p,cfg.program)
