"""Measure the actual fold count and available space in a two-garment pressure sweep."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from fold_study import indices, make_grid, sample
from gap_review import inspect
from lift_measures import failure
from lift_study import arrays, scheduled
from pressure_geometry import actual, pair
from pressure_study import expected, import_bytes, load, save, stamp
from tunic_audit import check_evidence, NAMES


def mapping(meta, group, doc, row):
    raw = load(group/"pair.json")
    assert raw["groupId"] == group.name == row["job"]
    assert [i["jobId"] for i in raw["members"]] == row.get("jobs",row.get("unpublished"))
    assert len(raw["members"]) == len(meta["members"]) == 2
    assert len({m["clothId"] for m in raw["members"]}) == 2
    manifest = group/"simulation"
    indices = import_bytes(manifest,doc["triangles"])
    points = import_bytes(manifest,doc["samples"])
    assert doc["topologyHash"] == sha256(len(points[0]).to_bytes(4,"little")+indices.tobytes()).hexdigest()
    assert doc["physics"]["selfContact"] and doc["physics"]["material"]["thickness"] == .001
    layout = []
    v = f = 0
    for m in sorted(raw["members"],key=lambda x:x["clothId"]):
        assert re.fullmatch("[a-f0-9]{32}",m["jobId"])
        directory = group.parent/m["jobId"]
        source = load(directory/"job.json")
        assert all(m[k]==source[k] for k in ("clothId","inputHash","jobId","topologyHash"))
        member, = (c for c in meta["members"] if c["clothId"]==m["clothId"])
        side = NAMES[meta["members"].index(member)]
        nv,nf = member["vertices"],member["triangles"]
        tri = import_bytes(directory,source["triangles"])
        assert len(tri)==nf and source["vertexCount"]==nv and source["topologyHash"]==member["topologyHash"]
        assert np.array_equal(tri+np.uint32(v),indices[f:f+nf])
        assert np.array_equal(import_bytes(directory,source["samples"]),points[:,v:v+nv])
        assert source["physics"]["colliders"]==doc["physics"]["colliders"]
        for k in ("motion","colliderTriangles"):
            assert stamp(directory/source[k]["path"])==stamp(manifest/doc[k]["path"])
        if row["phase"] == "failed":
            assert not (directory/"result.json").exists() and row["fallbackRestored"]
        layout.append(dict(name=side,clothId=m["clothId"],face=f,count=nf,base=v,vertices=nv))
        v += nv
        f += nf
    assert v==doc["vertexCount"] and f==len(indices)
    return layout


def address(blocks, face):
    part, = (b for b in blocks if b["face"]<=face<b["face"]+b["count"])
    return dict(side=part["name"], local=face-part["face"], globalFace=face)


def annotate(data, blocks):
    for mode in ("target","proxy"):
        result = data[mode]
        for line in [result["tightest"], *result["byLayers"].values(), *result["focus"].values()]:
            if line and line["state"] == "measured":
                for hit in line["cloth"]:
                    hit.update(address(blocks,hit["face"]))


def verify_failure(root, item, meta, blocks, doc, input_data, review, probe, folder):
    state = load(root/"status.json")
    assert state["phase"] == "failed" and item["message"].startswith(state["message"])
    problem = failure(meta,dict(item,message=state["message"]),root,doc,review)
    assert problem and problem["reason"] in ("clearance","tracking")
    report = inspect(root,review,problem["record"])
    measurements = problem["measurements"]
    reject = report["report"]
    step = problem["step"]
    assert measurements == reject["colliders"] and step == reject["step"]
    selected = measurements[reject["failedIndex"]]
    for key in ("target","proxy"):
        ref = address(blocks,selected[key]["clothFace"])
        block, = (b for b in blocks if b["name"]==ref["side"])
        assert "{} face {}".format(block["clothId"],ref["local"]) in item["message"]
        problem[key+"Address"] = ref
    nearest, = (a["pair"] for a in report["rows"]
                if {meta["colliders"][a["pair"]["options"][tag]] for tag in ("colliderId","otherColliderId")}
                == {"Body","Forearm"})
    for mode in ("target","proxy"):
        for hit in nearest[mode]["hits"]:
            hit.update(address(blocks,hit["face"]))
    problem["closest"] = nearest
    problem["reviewSha256"] = save(folder/"failure.json",report)
    raw = (root/"contact-failure.bin").read_bytes()
    size = int.from_bytes(raw[12:16],"little")
    xyz = np.frombuffer(raw[16+size:-64],"<f4").reshape(-1,3)
    n = doc["vertexCount"]
    geom = dict(cloth=xyz[:n])
    for c in measurements:
        count = c["vertices"]
        name = meta["colliders"][c["id"]]
        goal = xyz[n:n+count]
        assert np.array_equal(goal,input_data[name][0][step])
        geom[name] = (goal,xyz[n+count:n+2*count])
        n += 2*count
    assert n==len(xyz)
    faces = import_bytes(root,doc["triangles"])
    def surface(block):
        base = block["base"]
        tri = faces[block["face"]:block["face"]+block["count"]]-np.uint32(base)
        return geom["cloth"][None,base:base+block["vertices"]],tri
    fields, digest = pair(folder,"rejected",probe,*(surface(b) for b in blocks),threads=1)
    actual_gap = float(fields["gap_mm"][0])
    reported = re.search(r"Layer gap ([.0-9eE+-]+) mm",item["message"])
    assert reported and abs(actual_gap-float(reported.group(1)))<1.e-6
    problem["rejected"] = dict(gapMm=actual_gap, csv=digest,
                               selfMm={b["name"]:float(fields[key][0])
                                       for b,key in zip(blocks,("garment_mm","body_mm"))})
    return geom, problem


def accepted(group, meta, item, blocks, doc, target):
    sub = doc["physics"]["substeps"]
    ids = {n:k for k,n in meta["colliders"].items()}
    order = {g["clothId"]:k for k,g in enumerate(meta["members"])}
    streams = []
    observed = None
    for b in blocks:
        index = order[b["clothId"]]
        folder = group.parent/item["jobs"][index]
        check_evidence(folder,item["verification"][index]["evidence"])
        result = load(folder/"result.json")
        assert stamp(folder/result["positions"]["path"]) == result["outputHash"]
        streams.append(import_bytes(folder,result["positions"]))
        contacts = actual(folder/result["contactSurfaces"]["path"],doc["physics"]["colliders"],target,sub,121)
        if observed:
            for uid in ids.values():
                assert np.array_equal(contacts[uid],observed[uid])
        observed = contacts
    points = np.concatenate(streams,axis=1)
    def at(frame):
        values = {k:(target[i][frame*sub],observed[i][frame]) for k,i in ids.items()}
        values["cloth"] = points[frame]
        return values
    return at


def evaluate(shot, digest, probe, review, spacing):
    assert __debug__ and stamp(shot) == digest
    meta = load(shot)
    assert meta["complete"] and shot.parent.name==meta["id"]
    assert re.fullmatch("PressPair_[a-f0-9]{12}",meta["id"])
    base = shot.resolve().parents[1]
    root = base/("pressure-sections-"+uuid4().hex[:10])
    root.mkdir()
    report = dict(version=1, id=meta["id"], sha256=digest, settings=meta["settings"],
                  probe=stamp(probe), review=stamp(review), gridMm=spacing,
                  rows=[], controls={}, schedules={})
    takes = {"both":[False,True],"lift":[True],"free":[False]}[meta["settings"].get("takes","both")]
    scheduled_gaps = [g for g in meta["settings"]["gaps"] for _ in takes]
    variants = [r for r in meta["versions"] if r["name"] != "Drape"]
    assert scheduled_gaps == [r["gapMm"] for r in variants]
    assert [r["grab"] for r in variants] == takes*len(meta["settings"]["gaps"])
    sub = meta["settings"]["substeps"]
    for row in variants:
        group = base.parent/"cache"/"pyrrha"/row["job"]
        assert re.fullmatch("[0-9a-f]{32}", group.name)
        assert re.fullmatch("(Free|Lift)[0-9]{2}",row["name"])
        check_evidence(group,row["evidence"])
        merged = group/"simulation"
        check_evidence(merged,row["combined"])
        state = load(group/"status.json")
        assert state["phase"]==row["phase"] and (group/"complete.json").exists()==(row["phase"]=="complete")
        job = load(merged/"job.json")
        blocks = mapping(meta, group, job, row)
        folder = root/row["name"]
        folder.mkdir()
        # A pressure sweep must not change a binding, a collider shape,
        # the body deformation or the grasped points between versions.
        for file in (merged/"input").glob("*.bin"):
            tag = str(row["grab"]) if file.name=="strengths.bin" else (
                  str(row["gapMm"]) if file.name=="motion.bin" else "constant")
            hashed = stamp(file)
            assert report["controls"].setdefault(file.name+"/"+tag,hashed)==hashed
        timeline = expected(row,meta)
        groups, targets, error = arrays(meta,merged,job,timeline)
        gap = str(row["gapMm"])
        if gap not in report["schedules"]:
            print("Verify trajectory",gap,flush=True)
            metrics = scheduled(groups,sub,timeline,folder,probe,meta,False)
            report["schedules"][gap] = dict(folder=row["name"], pairs=metrics)
        for label in ("Body","Palm"):
            value = sha256(groups[label][0].tobytes()).hexdigest()
            assert report["controls"].setdefault(label,value)==value
        offset = {}
        for point in ("target","proxy"):
            offset[point] = ("firstM","secondM")
        focus = {"center":[0.,0.]}
        samples = {}
        result = dict(name=row["name"], job=row["job"], phase=row["phase"], grab=row["grab"],
                      gapMm=row["gapMm"], placementErrorMm=error, blocks=blocks, views={})
        if row["phase"] == "failed":
            assert row["message"] == state["message"]
            geom, problem = verify_failure(merged,row,meta,blocks,job,groups,review,probe,folder)
            result["failure"] = problem
            samples["failed"] = problem["step"], geom
            local,_ = indices(job,meta)
            for side,keys in offset.items():
                for key in keys:
                    focus[side+key] = local(problem["witnesses"][side][key])[:2]
        else:
            sample_at = accepted(group,meta,row,blocks,job,targets)
            for f in sorted({60,meta["settings"]["phases"][1],80}):
                samples["f"+str(f)] = f*sub, sample_at(f)
            result["closest"] = row["closest"]
        grid = make_grid(spacing,focus)
        report["rays"] = grid.count
        for label,(t,geom) in samples.items():
            views = sample(meta, job, geom, grid, focus, import_bytes(merged,job["triangles"]),
                           {k:v[1] for k,v in groups.items()},timeline[t],t)
            annotate(views,blocks)
            result["views"][label] = dict(step=t,frame=t/sub,gapMm=float(timeline[t]),**views)
        report["rows"].append(result)
        print(row["name"],row["phase"],flush=True)
    assert stamp(shot)==digest and stamp(probe)==report["probe"] and stamp(review)==report["review"]
    print(root.name,save(root/"sections.json",report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("shot",type=Path)
    parser.add_argument("digest")
    parser.add_argument("probe",type=Path)
    parser.add_argument("review",type=Path)
    parser.add_argument("--grid",type=float,choices=(1.,2.,4.),default=2.)
    opts = parser.parse_args()
    evaluate(opts.shot,opts.digest,opts.probe,opts.review,opts.grid)
