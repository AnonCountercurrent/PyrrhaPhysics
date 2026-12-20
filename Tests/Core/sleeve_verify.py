"""Recheck a discrete pose with independent double precision pair distances."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4
import numpy as np
from scipy.spatial import cKDTree

from sleeve_fit import inputs,normals,metrics
from sleeve_normals import Pattern,Snapshot,load
from wrap_display import distance,nearest_pair


def self_distance(xyz,faces):
    t = xyz[faces]
    centers = t.mean(axis=1)
    sizes = np.linalg.norm(t-centers[:,None,:],axis=2).max(axis=1)
    # For each trial bound every pair that could beat it has centre spacing
    # <= r1+r2+bound. Verify independent of the candidate's reported margin.
    index = cKDTree(centers)
    limit = .0015
    while limit<1.:
        pairs = index.query_pairs(2*sizes.max()+limit,output_type="ndarray")
        i,j = pairs.T
        keep = np.linalg.norm(centers[i]-centers[j],axis=1)<=sizes[i]+sizes[j]+limit
        i,j = i[keep],j[keep]
        distinct = (faces[i,:,None]!=faces[j,None,:]).all(axis=(1,2))
        i,j = i[distinct],j[distinct]
        if len(i):
            best = nearest_pair(t,t,i,j)
            if best[0]<=limit:
                return best
        limit*=2
    raise ValueError("No disjoint triangles within the test search radius")


def shape_stats(points,reference,faces):
    n = normals(points,faces)
    a = normals(reference,faces)
    scale = np.linalg.norm(n,axis=1)/np.linalg.norm(a,axis=1)
    projected = np.sum(n*a,axis=1)/np.sum(a*a,axis=1)
    def edges(t):
        return np.linalg.norm(t-np.roll(t,-1,axis=1),axis=2)
    ratios = edges(points[faces])/edges(reference[faces])
    return dict(edge=np.percentile(ratios,[0,1,5,50,95,99,100]).tolist(),
                area=np.percentile(scale,[0,1,5,50,95,99,100]).tolist(),
                projectedMin=float(projected.min()),opposite=int((projected<=0).sum()))


def inspect(case,label,output=None):
    report = load(case/"metrics.json")
    record = report["cases"][label]
    path = case.parent/report["sample"]
    assert load(path)==report["source"]
    args,body,bf = inputs(path)
    low = Snapshot(path,Pattern(True)).low.astype(float)
    raw = (case/(label+".f32")).read_bytes()
    assert sha256(raw).hexdigest()==record["digest"]
    fitted = np.frombuffer(raw,"<f4").reshape(-1,3).astype(float)
    assert fitted.shape==args["skin"].shape
    x = fitted
    if output:
        post = Snapshot(output,Pattern(True))
        t, = post.meta["frames"]
        assert post.meta["source"]["jobId"]==report["source"]["cache"]
        assert np.array_equal(post.low,low)
        _,_,x,_,_,_ = post.at(t)
        assert np.max(np.linalg.norm(x-fitted,axis=1))<.000001
    faces = args["faces"]
    clothing = x[faces]
    mannequin = body[bf].astype(float)
    body_test = distance(clothing,mannequin)
    self_test = self_distance(x,faces)
    def measurement(key,pair):
        mm = 1000*pair[0]
        assert mm>=1. and abs(mm-record["contact"][key]) < (.002 if output else 1.e-6)
        return dict(mm=mm,first=int(pair[1]),second=int(pair[2]))
    values = metrics(x,**args)
    skin = shape_stats(x,args["skin"],faces)
    rest = shape_stats(x,low,faces)
    assert skin["projectedMin"]>=.19 and skin["opposite"]==0
    info = dict(source=report["source"],points=record["digest"],label=label,
                snapshot=load(output)["snapshot"] if output else None,
                contact=measurement("body",body_test),self=measurement("self",self_test),
                skin=skin,bind=rest,metrics=values)
    file = case/("check-"+uuid4().hex[:8]+".json")
    with file.open("x",encoding="utf-8") as f:
        json.dump(info,f,allow_nan=False,indent=2)
    print(case.name,label,file.name,"distance mm",round(info["contact"]["mm"],6),
          round(info["self"]["mm"],6),"bind ratios",np.round(rest["edge"],3),
          "skin area",round(skin["projectedMin"],3),"minimum sine",round(values["minSine"],3))
    return file


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("label")
    p.add_argument("--output",type=Path)
    inspect(**vars(p.parse_args()))
