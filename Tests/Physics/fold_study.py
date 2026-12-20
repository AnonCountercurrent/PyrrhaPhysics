"""Measure coverage-conditioned layer bounds at rejected substeps and published controls."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
from uuid import uuid4

import numpy as np

from fold_lines import DEPTH_EPS, EDGE_EPS, PARALLEL, Grid, describe, measure, raster
from fold_lines_test import verify
from lift_measures import failure
from lift_study import arrays
from pressure_study import diagnostic, expected, import_bytes, load, save, stamp


NAMES = ("Body","Forearm")
MODES = ("target","proxy")


def rejected(job, doc, meta, grouped, first):
    path = job/"contact-failure.bin"
    raw = path.read_bytes()
    magic,step,length = struct.unpack_from("<8sII",raw)
    assert magic==b"PYRFAIL1" and first["step"]==step and first["reason"] in ("clearance","tracking")
    assert sha256(raw[:-64]).hexdigest()==first["record"]==raw[-64:].decode()
    event = json.loads(raw[16:16+length])
    assert event["reason"]==first["reason"]
    assert event["colliders"]==first["measurements"] and event["inputHash"]==doc["inputHash"]
    assert event["thicknessMm"]==1. and event["toleranceMm"]==.001
    xyz = np.frombuffer(raw[16+length:-64],dtype="<f4").reshape(-1,3)
    assert np.isfinite(xyz).all()
    offset = doc["vertexCount"]
    geom = {"cloth":xyz[:offset]}
    for c in doc["physics"]["colliders"]:
        key = meta["colliders"][c["id"]]
        n = c["vertexCount"]
        target = xyz[offset:offset+n]
        assert np.array_equal(grouped[key][0][step],target)
        geom[key] = (target,xyz[offset+n:offset+2*n])
        offset += 2*n
    assert offset==len(xyz) and first["collider"]=="Forearm"
    return geom


def indices(doc, meta):
    uv = np.array(meta["axis"])
    origin = np.array(meta["originCm"])*10.
    mat = np.array([[1.,0.,0.],[0.,uv[2],-uv[1]],uv])
    assert np.allclose(mat@mat.T,np.eye(3),rtol=0.,atol=1.e-12)
    def local(x):
        return (np.asarray(x,dtype=float)*1000.-origin)@mat.T
    spec = doc["physics"]
    assert spec["selfContact"]
    bodies = {meta["colliders"][c["id"]]:c for c in spec["colliders"]}
    limits = (1000.*spec["material"]["thickness"],tuple(1000.*bodies[k]["radius"] for k in NAMES),.001)
    assert limits==(1.,(.5,.5),.001)
    return local,limits


def sample(meta, doc, geom, grid, labels, cloth_faces, surface_faces, center, seed):
    local,limits = indices(doc, meta)
    cloth = (local(geom["cloth"]),cloth_faces)
    cloth_hits = raster(grid,*cloth)
    faces = cloth_faces.tolist()
    data = {}
    refs = np.random.default_rng(seed).choice(grid.count,6,replace=False)
    for mode,category in enumerate(MODES):
        meshes = [(local(geom[k][mode]),surface_faces[k]) for k in NAMES]+[cloth]
        hits = [raster(grid,*mesh) for mesh in meshes[:2]]+[cloth_hits]
        counts = Counter()
        classes = Counter()
        worst = {}
        bad = 0
        minimum = None
        for i,(back,front,sheet) in enumerate(zip(*hits)):
            if i==grid.count:
                break
            line = measure(back,front,sheet,faces,*limits)
            if isinstance(line,str):
                counts[line]+=1
                continue
            counts["measured"]+=1
            number = len(line.selected)
            classes[str(len(line.inside))+"/"+str(number)]+=1
            if not number:
                continue
            if line.slack < -DEPTH_EPS:
                bad += 1
            if number not in worst or line.slack<worst[number][0]:
                worst[number] = (line.slack,i)
            if minimum is None or line.slack<minimum[0]:
                minimum = (line.slack,i)
        assert sum(counts.values())==grid.count
        audited = {}
        def result(i):
            if i not in audited:
                h = [part[i] for part in hits]
                verify(grid.xy[i],meshes,h)
                audited[i] = describe(measure(*h,faces,*limits),grid.xy[i],meshes)
            return audited[i]
        tests = {key:result(grid.count+i) for i,key in enumerate(labels)}
        if not mode:
            assert abs(tests["center"]["spanMm"]-center)<.001
        for r in refs:
            result(int(r))
        layers = {str(n):result(i) for n,(_,i) in worst.items()}
        data[category] = dict(states=dict(counts),hitsAndDisjoint=dict(classes),shortOfSpace=bad,
                              byLayers=layers,focus=tests,tightest=result(minimum[1]) if minimum else None,
                              independentlyChecked=len(audited))
    return data


def validated(project, meta, study, item, actual, row, review, step):
    job = project/"cache"/"pyrrha"/item["job"]
    assert re.fullmatch("[0-9a-f]{32}",job.name) and job.parent==project/"cache"/"pyrrha"
    assert all(row[k]==actual[k]==item[k] for k in ("job","phase","name","gapMm","grab"))
    assert stamp(job/"job.json")==item["captureSha256"]
    for key,h in item["evidence"].items():
        assert Path(key).name==key and stamp(job/key)==h
    doc = load(job/"job.json")
    assert doc["jobId"]==job.name and doc["clothId"]==meta["clothId"]
    for file in (job/"input").glob("*.bin"):
        group = str(item["grab"]) if file.name=="strengths.bin" else (
            str(item["gapMm"]) if file.name=="motion.bin" else "all")
        assert stamp(file)==study["inputs"][file.name+"/"+group]
    spec = doc["physics"]
    sub = spec["substeps"]
    assert sub==meta["settings"]["substeps"]
    goal = expected(item,meta)
    grouped,targets,_ = arrays(meta,job,doc,goal)
    surface_faces = {key:grouped[key][1] for key in NAMES}
    xyz,observed,evidence = diagnostic(job,item,doc,targets,row["frames"],sub)
    assert actual["evidence"]==evidence
    cloth_faces = import_bytes(job,doc["triangles"])
    assert sha256(struct.pack("<I",doc["vertexCount"])+cloth_faces.tobytes()).hexdigest()==doc["topologyHash"]
    bodies = {meta["colliders"][c["id"]]:c["id"] for c in spec["colliders"]}
    problem = failure(meta,item,job,doc,review)
    local,_ = indices(doc,meta)
    focus = {"center":[0.,0.]}
    shots = {}
    if problem:
        assert problem["record"]==row["first"]["digest"] and problem["step"]==row["steps"]+1
        assert not (job/"result.json").exists()
        for k,v in problem.items():
            assert actual["failure"][k]==v
        for mode in MODES:
            points = problem["witnesses"][mode]
            for part in ("firstM","secondM"):
                focus[mode+part] = local(points[part])[:2]
        shots["rejected"] = (problem["step"],rejected(job,doc,meta,grouped,problem))
        frames = {0,row["frames"]-1}
    else:
        assert "first" not in row and evidence["published"]
        frames = {0,60,66,80,round(row["contacts"]["Forearm"]["visible"]["step"]/sub)}
    for frame in sorted(frames):
        geom = {key:(targets[bodies[key]][frame*sub],observed[bodies[key]][frame]) for key in NAMES}
        geom["cloth"] = xyz[frame]
        shots["frame"+str(frame)] = (frame*sub,geom)
    grid = make_grid(step, focus)
    views = {}
    for name,(index,geom) in shots.items():
        data = sample(meta,doc,geom,grid,focus,cloth_faces,surface_faces,goal[index],index)
        views[name] = dict(step=index,frame=index/sub,scheduledMm=float(goal[index]),**data)
    return dict(strength=meta["settings"]["strength"],name=row["name"],job=row["job"],phase=row["phase"],
                gapMm=row["gapMm"],grab=row["grab"],record=problem,views=views)

def make_grid(step, focus):
    x = np.arange(-165.,42.,step)+.317*step
    y = np.arange(-32.,32.,step)+.613*step
    return Grid(x,y,list(focus.values()))


def run(file, digest, review, step):
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert stamp(file)==digest and file.name=="cases.json"
    assert review.name=="PyrrhaReviewWorker.exe"
    root = file.resolve().parents[1]
    assert root.name=="data" and (root.parent/"workspace.mel").is_file()
    index = load(file)
    folder = root/("fold-lines-"+uuid4().hex[:8])
    folder.mkdir()
    grid = make_grid(step,{})
    result = dict(version=1,source=file.parent.name,digest=digest,review=stamp(review),stepMm=step,
                  xMm=grid.x.tolist(),tangentMm=grid.y.tolist(),rays=grid.count,
                  epsMm=DEPTH_EPS,baryEps=EDGE_EPS,grazing=PARALLEL,rows=[])
    seen = set()
    for column in index["columns"]:
        assert re.fullmatch("PressureLift_[a-f0-9]{12}",column["source"])
        assert re.fullmatch("lift-study-[a-f0-9]{8}",column["study"])
        source = root/column["source"]/"lift.json"
        audit = root/column["study"]/"study.json"
        assert stamp(source)==column["sourceSha256"] and stamp(audit)==column["sha256"]
        meta,study = load(source),load(audit)
        assert meta["id"]==study["source"]==column["source"]
        assert meta["settings"]==study["settings"] and meta["settings"]["strength"]==column["strength"]
        assert len(column["rows"])==len(meta["versions"])==len(study["rows"])
        for item,actual,row in zip(meta["versions"],study["rows"],column["rows"]):
            assert item["job"] not in seen
            seen.add(item["job"])
            trace = validated(root.parent,meta,study,item,actual,row,review,step)
            name = item["job"]+".json"
            receipt = save(folder/name,trace)
            line = {k:v for k,v in trace.items() if k not in ("views","record")}
            line["sha256"] = receipt
            line["samples"] = {}
            for label,section in trace["views"].items():
                line["samples"][label] = dict(frame=section["frame"])
                for side in MODES:
                    record = section[side]
                    tight = record["tightest"]
                    line["samples"][label][side] = dict(minSlackMm=tight["slackMm"] if tight else None,
                        layers=len(tight["selected"]) if tight else 0,short=record["shortOfSpace"],
                        peak=max(map(int,record["byLayers"]),default=0))
            result["rows"].append(line)
            print(folder.name,line["strength"],line["name"], min(
                s["target"]["minSlackMm"] for s in line["samples"].values()
                if s["target"]["minSlackMm"] is not None),flush=True)
    assert stamp(review)==result["review"] and stamp(file)==digest
    print(folder.name,save(folder/"lines.json",result),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("digest")
    parser.add_argument("review",type=Path)
    parser.add_argument("--step",type=float,choices=(.5,1.,2.),default=1.)
    run(**vars(parser.parse_args()))
