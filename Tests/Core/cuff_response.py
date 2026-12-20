"""Measure permitted cuff slide separately from the remaining soft-goal error."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from sleeve_response import Take, summary
from sleeve_drape import load, distances, import_bytes, steps


def evidence(a,b,pose):
    options = b.meta["settings"]
    settings = {k:v for k,v in options.items() if k!="travel_mm"}
    assert settings == {k:v for k,v in a.meta["settings"].items() if k!="travel_mm"}
    assert a.meta["versions"][pose]["curve"] == b.meta["versions"][pose]["curve"]
    assert a.meta["versions"][pose]["restHash"] == b.meta["versions"][pose]["restHash"]
    assert np.array_equal(a.faces,b.faces)
    assert a.meta["topologyHash"] == b.meta["topologyHash"]
    assert np.array_equal(a.driver[0],b.driver[0])
    files = {}
    for name in ("motion","colliderTriangles","driveVertices","driveWeights","triangles","strengths"):
        def file(take):
            return sha256((take.job/"input"/(name+".bin")).read_bytes()).hexdigest()
        files[name] = file(a)
        assert files[name] == file(b),name
    specs = [load(t.job/"job.json") for t in (a,b)]
    assert specs[0]["physics"]["material"] == specs[1]["physics"]["material"]
    assert specs[0]["physics"]["solver"] == specs[1]["physics"]["solver"]
    da,db = (s["driveStreams"] for s in specs)
    ids = import_bytes(a.job,da["indices"])
    sa = import_bytes(a.job,da["targets"])
    sb = import_bytes(b.job,db["targets"])
    assert sa.shape==sb.shape
    # Identify left cuff goal samples from material vertices, never by current distance.
    p = a.pattern
    m = p.refine(options["segments"],options["minimum_mm"])[0]
    anchors = set(p.rings[1][-1])
    selected = np.array([any(v in anchors for v,w in m.parents[i]) for i in ids])
    assert selected.any() and not selected.all()
    assert np.array_equal(sa[:,~selected],sb[:,~selected])
    assert np.array_equal(sa[0],sb[0])
    start,arrival = (options[k]*options["substeps"] for k in ("start","arrival"))
    assert np.array_equal(sa[:start+1],sb[:start+1])
    t = np.clip((np.arange(len(sa))-start)/(arrival-start),0,1)
    requested = t*t*(3-2*t)*options["travel_mm"]
    error = float(abs(distances(sa[:,selected],sb[:,selected])-requested[:,None]).max())
    assert error < .001,error
    return dict(unchanged=files,changedGoals=int(selected.sum()),unchangedGoals=int((~selected).sum()),
                maximumSlideErrorMm=error)

def temporal_step(a, b):
    """Match the joint motion and soft-body energy scale at common times."""
    opt = [take.meta["settings"] for take in (a,b)]
    for k in ("segments","travel_mm","follow","start","arrival","end","arm_span","cloth_span","method"):
        assert opt[0][k] == opt[1][k],k
    count = [t["substeps"] for t in opt]
    assert count[0] != count[1]
    scales = [v["body_strength"]*v["substeps"]**2 for v in opt]
    assert abs(scales[0]-scales[1])<1e-7*scales[0]
    assert np.array_equal(a.bind,b.bind) and np.array_equal(a.faces,b.faces)
    assert np.array_equal(a.driver,b.driver)
    spec = [load(take.job/"job.json") for take in (a,b)]
    common = int(np.gcd(*count))
    result = dict(commonPerFrame=common,scale=scales[0])
    for field in ("motion","targets"):
        arrays = []
        for s,t,num in zip(spec,(a,b),count):
            key = s[field] if field=="motion" else s["driveStreams"][field]
            arrays.append(import_bytes(t.job,key)[::num//common])
        error = float(distances(*arrays).max())
        assert error<.001
        result[field+"ErrorMm"] = error
    return result


def report(take,baseline):
    a,b = take,baseline
    p = a.pattern
    cfg = a.meta["settings"]
    step_data = steps(a.job,cfg["end"],cfg["substeps"])
    x = a.positions[-1].astype(float)
    data = a.analyze(cfg["end"])
    old = {k:summary(distances(x[idx],b.driver[-1,idx])) for k,idx in a.zones.items()}
    n = cfg["segments"]
    parent = np.asarray(p.faces)
    zone = set(a.zones["elbow"].tolist())
    around = np.repeat(np.array([any(i in zone for i in face) for face in parent]),n*n)
    assert len(around) == len(a.faces) and not cfg["minimum_mm"]
    tri = a.faces[around]
    def length_area(v):
        e = v[tri]-np.roll(v[tri],1,axis=1)
        return np.linalg.norm(e,axis=-1),np.linalg.norm(np.cross(e[:,0],e[:,1]),axis=1)
    first,ref = length_area(a.bind)
    end,area = length_area(x)
    length = end/first
    ratio = area/ref
    return dict(steps=step_data,position=data,originalDistanceMm=old,
                elbowEdgeRatio=summary(length),elbowAreaRatio=summary(ratio),
                elbowMinEdge=float(length.min()),elbowMinArea=float(ratio.min()),
                elbowAreaP05=float(np.percentile(ratio,5)))


def compare(base,others,pose,original=None):
    reference = Take(base,pose)
    raw = Take(original,pose) if original else reference
    assert not raw.meta["settings"].get("travel_mm",0)
    if original:
        evidence(raw,reference,pose)
    result = {}
    for path in [base]+others:
        t = Take(path,pose)
        info = report(t,raw)
        info["original"] = raw.source
        result[path.name] = info
        if t.meta["settings"]["substeps"] != reference.meta["settings"]["substeps"]:
            info["comparison"] = temporal_step(reference,t)
            print("Temporal sampling",info["comparison"])
        elif path != base:
            info["evidence"] = evidence(reference,t,pose)
            print(info["evidence"]["changedGoals"],"goals, maximum slide error",
                  info["evidence"]["maximumSlideErrorMm"],"mm")
        info["travelMm"] = t.meta["settings"].get("travel_mm",0.)
        vals = [info["position"]["goalDistanceMm"]["cuff"]["p95"],info["originalDistanceMm"]["cuff"]["p95"],
                info["elbowEdgeRatio"]["p95"],info["elbowEdgeRatio"]["max"],info["elbowMinArea"],
                info["elbowAreaP05"],info["steps"]["peakIterations"],info["steps"]["target"]["mm"]]
        print(path.name,info["travelMm"],*(round(v,5) for v in vals))
    stem = others[-1]/pose/("goals-"+uuid4().hex[:8]+".json")
    with stem.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print(stem)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base",type=Path)
    p.add_argument("others",type=Path,nargs="+")
    p.add_argument("--pose",default="Flex120")
    p.add_argument("--original",type=Path)
    compare(**vars(p.parse_args()))
