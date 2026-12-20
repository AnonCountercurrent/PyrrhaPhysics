"""Compare two local residual predictions against discrete shape and contact tests."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import time
from uuid import uuid4

import numpy as np

from sleeve_blend import Corrector, MAX_ANGLES
from sleeve_arc import ArcCorrector
from sleeve_catalog import require
from sleeve_kinematics import SAMPLES, checked, distances, read
from sleeve_training import asset, Training


def model_from(path, digest, partial=False, geometry='linear'):
    study = json.loads(checked(path,digest))
    project = path.resolve().parents[2]
    rig = read(asset(project,study["rig"]),study["rigSha256"])
    bank = Training(asset(project,study["bank"]),study["bankSha256"],rig,partial)
    require(bank.complete==study["complete"] and list(bank.names)==study["controls"],"Inconsistent study")
    model = Corrector(bank) if geometry=="linear" else ArcCorrector(bank,geometry)
    return project,bank,model


def binary(a):
    return np.asarray(a,"<f4").tobytes()


def surface(x, faces):
    return struct.pack("<2I",len(x),len(faces))+binary(x)+faces.astype("<u4").tobytes()


def area_tag(rig,face):
    triangle = rig.low.faces[face]
    tags = [rig.low.pattern.tags[i] for i in triangle]
    side = sum(row[0] for row in tags)
    d = np.mean([row[1] for row in tags])
    if side<0:
        return "right"
    if side==0:
        return "hem" if d<3 else "trunk"
    if side<3 or d<16:
        return "shoulder"
    return "elbow" if d<=41 else "forearm"


def check_one(probe, directory, rig, skin, body, goal, mode):
    directory.mkdir()
    path,out = directory/"input.bin",directory/"points.bin"
    raw = (surface(skin,rig.low.faces)+surface(body,rig.body.faces)
           +binary(rig.low.bind)+binary(goal))
    path.write_bytes(raw)
    op = [str(probe),str(path),str(out),mode]
    result = subprocess.run(op,capture_output=True,timeout=120)
    require(result.returncode==0,"Native measurement failure "+str(directory)+" "+repr(result.stderr))
    doc = json.loads(result.stdout)
    require(path.read_bytes()==raw and out.exists()==bool(doc["final"]),"Input or output mismatch")
    doc.update(inputSha256=sha256(raw).hexdigest(),folder=directory.name,pointSha256=None)
    for key in ("skin","goal","final"):
        v = doc[key]
        if v:
            for k in ("self","body"):
                if v[k]:
                    v[k]["zone"] = area_tag(rig,v[k]["a"])
            v["areaZone"] = area_tag(rig,v["areaFace"])
    final = None
    if out.exists():
        buf = out.read_bytes()
        final = np.frombuffer(buf,"<f4").reshape(skin.shape)
        require(doc["skin"]["ok"] and doc["final"]["ok"] and np.isfinite(final).all(),
                "Invalid output classification")
        require((doc["status"]=="unchanged" and doc["goal"]["ok"] and binary(goal)==buf)
                or (doc["status"]=="adjusted" and not doc["goal"]["ok"] and mode in ("project","ordered","api")),
                "Incorrect projection classification")
        change = distances(final,goal)
        doc.update(pointSha256=sha256(buf).hexdigest(),
                   correction=dict(peakMm=float(change.max()),vertex=int(change.argmax()),
                                   rmsMm=float(np.sqrt((change**2).mean())),
                                   p95Mm=float(np.percentile(change,95))))
    else:
        require(doc["status"] in ("invalid-start","invalid-target","failed"),"Expected a failure reason")
    return doc,final


def curves(names):
    single = dict(elbow=[120,0,0],shoulder=[0,32,0],waist=[0,0,32])
    result = dict(knots=np.asarray([SAMPLES[n] for n in names],float))
    for name,value in single.items():
        result[name] = np.linspace(np.zeros(3),value,31 if name=="elbow" else 17)
    result["together"] = np.linspace(np.zeros(3),MAX_ANGLES,25)
    result["opposed"] = np.linspace([0.,32.,0.],[120.,0.,32.],25)
    result["sparse"] = np.array([[120.+t,32.,32.] for t in (0.,2.,5.,8.,11.,13.,15.,17.)])
    return result


def cases(positions,regional_only=False):
    for group,values in positions.items():
        for label in (["regional"] if regional_only or group in ("knots","elbow","shoulder","waist")
                      else ["regional","sum"]):
            for k,pose in enumerate(values):
                yield group,label,k,pose


def statistics(rows):
    def low(key):
        return min(d["goal"][key]["mm"] for d in rows)
    applied = [d for d in rows if d["status"]=="adjusted"]
    return dict(total=len(rows),raw=sum(d["goal"]["ok"] for d in rows),
                usable=sum(bool(d["final"]) for d in rows),
                invalidStarts=sum(d["status"]=="invalid-start" for d in rows),
                accepted=sum(d["inRange"] and bool(d["final"]) for d in rows),
                bodyIssues=sum(d["goal"]["body"]["mm"]<1. for d in rows),
                selfIssues=sum(d["goal"]["self"]["mm"]<1. for d in rows),
                shapeIssues=sum(bool(d["goal"]["badEdges"] or d["goal"]["badAreas"]) for d in rows),
                flipped=sum(d["goal"]["reversed"]>0 for d in rows),
                adjusted=len(applied),peakRepairMm=max([d["correction"]["peakMm"] for d in applied] or [0.]),
                peakStepMm=max([d["step"]["final"] for d in rows if d.get("step") and
                                 d["step"]["final"] is not None] or [0.]),
                largestChangeMm=max([d["step"]["change"] for d in rows if d.get("step") and
                                      d["step"]["change"] is not None] or [0.]),
                bodyMinMm=low("body"),selfMinMm=low("self"),
                searchSeconds=sum(d["projection"] for d in rows),
                checkSeconds=sum(d["inspection"]+d.get("recheck",0.) for d in rows))


def compare(x,y):
    return float(distances(x,y).max())


def run(study,digest,probe,threads=4,partial=False,mode="project",
        geometry="linear",regional_only=False):
    project,bank,model = model_from(study,digest,partial,geometry)
    require(1<=threads<=12 and probe.is_file(),"Invalid probe or thread count")
    folder = project/"data"/("sleeve-sweep-"+uuid4().hex[:8])
    folder.mkdir()
    start = time.perf_counter()
    tests = curves(bank.names)
    def solve(entry):
        group,label,k,pose = entry
        case = folder/("%s-%s-%03d"%(group,label,k))
        goal,skin,body,b = model.at(pose,label=="regional")
        info,final = check_one(probe,case,model.rig,skin,body,goal,mode)
        info.update(angles=pose.tolist(),group=group,method=label,index=k,inRange=not b.outside,
                    outside=list(b.outside),support=b.support,step=None)
        if group=="knots":
            info["knot"]=bank.names[k]
            require(info["status"]=="unchanged","Measured training knot changed "+info["knot"])
        return info,goal,final
    records = []
    previous = None
    with ThreadPoolExecutor(threads) as pool:
        for doc,goal,final in pool.map(solve,cases(tests,regional_only)):
            if doc["index"] and doc["group"]!="knots":
                a,b = previous
                valid = b is not None and final is not None
                doc["step"]=dict(raw=compare(goal,a),final=compare(final,b) if valid else None,
                         change=compare(final-goal,b-a) if valid else None)
            previous=goal,final
            records.append(doc)
    groups = {}
    for d in records:
        key = d["group"]+"-"+d["method"]
        groups.setdefault(key,[]).append(d)
    metrics = {k:statistics(v) for k,v in groups.items()}
    sumup = statistics(records)
    output = dict(version=1,geometry=geometry,regionalOnly=regional_only,
                  charts=[chart.info for chart in getattr(model,'charts',[])],study=study.resolve().relative_to(project).as_posix(),
                  studySha256=digest,probeSha256=sha256(probe.read_bytes()).hexdigest(),
                  elapsed=time.perf_counter()-start,mode=mode,threads=threads,complete=bank.complete,
                  records=records,metrics=metrics,summary=sumup)
    raw = json.dumps(output,indent=2,allow_nan=False).encode("utf8")
    with (folder/"sweep.json").open("xb") as f:
        f.write(raw)
    for k,v in metrics.items():
        print(k,*(round(v[t],3) for t in ("total","raw","usable","invalidStarts","bodyIssues",
                           "selfIssues","shapeIssues","peakRepairMm","peakStepMm","largestChangeMm")))
    print("seconds",round(output["elapsed"],3),"checks",round(sumup["checkSeconds"],3),
          "search",round(sumup["searchSeconds"],3))
    print(folder.name,sha256(raw).hexdigest(),bank.complete)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("study",type=Path)
    p.add_argument("digest")
    p.add_argument("probe",type=Path)
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--partial",action="store_true")
    p.add_argument("--mode",choices=("project","check","ordered","api"),default="project")
    p.add_argument("--geometry",choices=("linear","waist","torso","sleeve"),default="linear")
    p.add_argument("--regional-only",action="store_true")
    run(**vars(p.parse_args()))
