"""Recompute static clearance, indexing and shape criteria without the C++ probe."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from sleeve_sweep import model_from, binary, surface, curves, cases
from sleeve_kinematics import checked, distances
from sleeve_catalog import require
from sleeve_training import asset
from sleeve_verify import distance, self_distance, normals


def verify(x, v, skin, body, rig):
    faces = rig.low.faces
    a,b = distance(x[faces],body[rig.body.faces])[0]*1000.,self_distance(x,faces)[0]*1000.
    p,q,r = (normals(y,faces) for y in (x,skin,rig.low.bind.astype("<f4").astype(float)))
    proj = np.sum(p*q,axis=1)/np.sum(q*q,axis=1)
    threshold = np.maximum(.20,np.minimum(.9,.21*np.linalg.norm(r,axis=1)/np.linalg.norm(q,axis=1)))
    edges = np.unique(np.sort(np.column_stack([faces.ravel(),np.roll(faces,-1,axis=1).ravel()]),axis=1),axis=0)
    def length(y):
        return np.linalg.norm(y[edges[:,0]]-y[edges[:,1]],axis=1)
    start = length(skin)
    rest = length(rig.low.bind.astype("<f4").astype(float))
    actual = length(x)
    lower = np.maximum(.45*np.minimum(start,rest),.995*np.minimum(.4*rest,start))
    upper = np.maximum(1.2*rest,1.01*start)
    bad_edges = int(((actual<lower)|(actual>upper)).sum())
    bad_areas = int((proj<threshold).sum())
    peak = float(distances(x,skin).max())
    diff = max(abs(a-v["body"]["mm"]),abs(b-v["self"]["mm"]),abs(peak-v["movementMm"]))
    rel = max(abs(proj.min()-v["area"]), abs((actual/rest).min()-v["minEdge"]),
              abs((actual/rest).max()-v["maxEdge"]))
    require(diff<1.e-5 and rel<1.e-8 and bad_areas==v["badAreas"] and bad_edges==v["badEdges"] and
            int((proj<=0).sum())==v["reversed"],"Independent measurement mismatch")
    ok = min(a,b)>=1. and peak<=120. and not bad_areas and not bad_edges
    require(ok==v["ok"],"Independent acceptance mismatch")
    return dict(errorMm=float(diff),ratioError=float(rel),bodyMm=a,selfMm=b,ok=bool(ok))


def run(path, stamp, threads=3):
    path = path.resolve()
    doc = json.loads(checked(path,stamp))
    project = path.parents[2]
    _,bank,model = model_from(asset(project,doc["study"]),doc["studySha256"],
                              not doc["complete"],doc.get("geometry","linear"))
    expected = list(cases(curves(bank.names),doc.get("regionalOnly",False)))
    require(doc["mode"] in ("project","ordered","api") and len(expected)==len(doc["records"]) and 1<=threads<=8,
            "Expected the complete static sweep")
    def audit(pair):
        (group,label,k,pose),rec = pair
        name = "%s-%s-%03d"%(group,label,k)
        require(name==rec["folder"] and (group,label,k)==(rec["group"],rec["method"],rec["index"])
                and np.array_equal(pose,rec["angles"]),"Unexpected case")
        goal,skin,body,mask = model.at(pose,label=="regional")
        rig = model.rig
        folder = path.parent/name
        raw = checked(folder/"input.bin",rec["inputSha256"])
        require(raw==surface(skin,rig.low.faces)+surface(body,rig.body.faces)+binary(rig.low.bind)+binary(goal)
                and rec["inRange"]==(not mask.outside),"Changed sweep input")
        skin,goal,body = [x.astype("<f4").astype(float) for x in (skin,goal,body)]
        def measure(x, key):
            return verify(x,rec[key],skin,body,rig)
        values = dict(skin=measure(skin,"skin"),goal=measure(goal,"goal"))
        points = folder/"points.bin"
        if rec["final"]:
            final = np.frombuffer(checked(points,rec["pointSha256"]),"<f4").reshape(skin.shape).astype(float)
            if rec["status"]=="unchanged":
                require(np.array_equal(goal,final) and rec["goal"]==rec["final"],"Changed accepted pose")
                values["final"] = values["goal"]
            else:
                values["final"] = measure(final,"final")
            require(values["skin"]["ok"] and values["final"]["ok"],"Invalid published shape")
        else:
            require(not points.exists() and rec["status"] in ("invalid-start","failed"),"Unreported outcome")
        return name,values
    start = perf_counter()
    with ThreadPoolExecutor(threads) as pool:
        rows = dict(pool.map(audit,zip(expected,doc["records"])))
    tested = [v for record in rows.values() for v in record.values()]
    issued = [record["final"] for record in rows.values() if "final" in record]
    summary = dict(checked=len(rows),published=len(issued),bodyMm=min(v["bodyMm"] for v in issued),
                   selfMm=min(v["selfMm"] for v in issued),maxDistanceErrorMm=max(v["errorMm"] for v in tested),
                   maxRatioError=max(v["ratioError"] for v in tested),elapsed=perf_counter()-start)
    raw = json.dumps(dict(source=stamp,summary=summary,records=rows),allow_nan=False,indent=2).encode()
    out = path.parent/("verified-"+uuid4().hex[:8]+".json")
    with out.open("xb") as f:
        f.write(raw)
    print(summary)
    print(out.name,sha256(raw).hexdigest())


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("stamp")
    p.add_argument("--threads",type=int,default=3)
    run(**vars(p.parse_args()))
