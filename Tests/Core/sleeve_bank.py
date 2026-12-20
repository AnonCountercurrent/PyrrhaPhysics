"""Join six independently approved static sleeve poses. Never consume a holdout here."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from pose_decode import stats, angle
from sleeve_catalog import require, SAMPLES
from sleeve_decode import zones
from sleeve_drape import load, distances, Pattern, ELBOW
from sleeve_fit import observations, candidates, data
from sleeve_normals import Snapshot
from sleeve_verify import distance, self_distance, shape_stats


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def masks(pattern,mesh,snap,transfer):
    side,t,_ = np.array(pattern.tags).T
    # Shoulder includes upper arm and the adjacent armhole on the torso.
    base = np.array(pattern.points)
    shoulder = ((side==1)&(t<=13)) | ((side==0)&(t>=11)&(base[:,0]>=12.))
    low = dict(shoulder=shoulder,elbow=(side==1)&(abs(t-ELBOW)<=9),hem=(side==0)&(t<=2),
               cuff=(side==1)&(t>=55),torso=(side==0),right=side==-1)
    result = {k:(transfer@v.astype(float))>=.5 for k,v in low.items()}
    _,opp = zones(snap,pattern)
    seam = set()
    for f,c in zip(*np.where(opp)):
        edge = snap.lf[f,[(c+1)%3,(c+2)%3]]
        seam.add(tuple(sorted(edge.tolist())))
    boundary = {i for pair in seam for i in pair}
    result["seam"] = np.array([tuple(sorted(i for i,w in row)) in seam
                                or (len(row)==1 and row[0][0] in boundary) for row in mesh.parents])
    result["whole"] = np.ones(transfer.shape[0],dtype=bool)
    return result


def errors(mm,mask):
    ids = np.flatnonzero(mask)
    section = mm[ids]
    return dict(count=len(ids),worst=int(ids[section.argmax()]),over5=int((section>5).sum()),
                over10=int((section>10).sum()),**stats(section))


def texture(post,decoded):
    proof = load(decoded)
    frame, = post.meta["frames"]
    root = post.folder/"textures"
    batch = load(root/"batch.json")
    report = batch["report"]
    entry, = batch["poses"]
    folder = root/("frame-"+str(frame))
    pose = load(folder/"pose.json")
    require(entry["directory"]==folder.name and entry["frame"]==frame and
            entry["sha256"]==digest(folder/"pose.json"),"Texture entry mismatch")
    require(proof["frame"]==frame and proof["snapshot"]==post.folder.name and
            proof["inspection"]==pose["stats"]==report["samples"][0]["stats"] and
            report["snapshotSha256"]==digest(post.folder/"snapshot.json"),"Stale texture review")
    require(digest(root/"batch.json")== (root/"batch.sha256").read_text().strip()
            and digest(folder/"normal.png")==pose["normal"]["sha256"],"Changed texture")
    require(proof["sourceFaces"]==len(post.hf) and proof["covered"]==report["mapping"]["covered"]
            and proof["regions"]["whole"]["rgb16"]["p95"]<=10
            and all(not report["mapping"][k] for k in
                    ("missedSource","missedReceiver","missedIslands","contestedPadding")),
            "Incomplete texture")
    return dict(batch=digest(root/"batch.json"),normal=digest(folder/"normal.png"),
                decoded=digest(decoded),pixels=proof["covered"],uvCoverage=proof["uvCoverage"],
                rgb16=proof["regions"]["whole"]["rgb16"],elbow=proof["regions"]["elbow"],
                seam=proof["regions"]["seam"])


def refinement(doc,comparison):
    prev = comparison["report"]
    method = dict(doc["method"])
    extra = method.pop("refinement")
    require(method.pop("algorithm")=="material-projection-2" and extra["steps"]==40 and
            dict(method,algorithm="material-projection-1")==comparison["method"],"Different fit method")
    result = doc["report"]
    info = result["refinement"]
    require(comparison["accepted"] and info["baseline"]==prev["after"] and info["limits"]==prev["final"]
            and all(result[k]==prev[k] for k in ("before","unconstrained","initial"))
            and 0<=info["selectedStep"]<=info["attemptedSteps"]<=extra["steps"],
            "Different baseline or refinement steps")
    a,b = prev["after"],result["after"]
    require(b["p95Mm"]<=a["p95Mm"] and b["maximumMm"]<=a["maximumMm"] and
            doc["arrays"]["originalSha256"]==comparison["arrays"]["originalSha256"],
            "Refinement increased error or changed input")
    if info["selectedStep"]:
        require(info["decision"]=="refined" and b["rmsMm"]<a["rmsMm"],"No weighted improvement")
    else:
        require(info["decision"] in ("baseline-stationary","baseline-error") and a==b and
                result["final"]==prev["final"] and doc["arrays"]==comparison["arrays"],
                "Fallback changed geometry or limits")
    return {k:info[k] for k in ("selectedStep","attemptedSteps","decision","baseline")}


def corrected(project,path,decode,baseline,stamp,refined=False):
    report = load(decode)
    post_file = decode.parent/report["sample"]
    source = load(path)
    name = source["pose"]
    require(name in SAMPLES and name==load(post_file)["pose"],"Expected a training pose")
    take = post_file.parents[1]
    meta = load(take/"solve.json")
    fit = project/"data"/"pyrrha"/"fits"/meta["fitId"]
    doc = load(fit/"fit.json")
    old = fit.parent/baseline
    comparison = load(old/"fit.json")
    require(digest(fit/"fit.json")==meta["receipt"] and digest(old/"fit.json")==stamp,
            "Wrong receipt")
    require(doc["accepted"] and doc["snapshotId"]==source["snapshot"]
            and doc["snapshotSha256"]==source["sha256"] and meta["base"]==source["take"]
            and meta["staticOnly"],"Mismatched source")
    frame, = source["frames"]
    expected = dict(schemaVersion=1,clearanceMm=1,budgetMm=120,maximumP95Mm=5,locked=[],frame=frame)
    prior = dict(expected,budgetMm=120 if refined else 80)
    if refined:
        expected.update(schemaVersion=2,refinement="bind-area")
        info = refinement(doc,comparison)
    else:
        require(doc["method"]==comparison["method"],"Different method")
    require(doc["request"]==expected and comparison["request"]==prior,"Unexpected fit settings")
    for folder,token,receipt in ((old,baseline,stamp),(fit,meta["fitId"],meta["receipt"])):
        require(folder.name==token and (folder/"fit.sha256").read_bytes()==(receipt+"\n").encode(),
                "Inconsistent fit package identity")
    require(doc["id"]==meta["fitId"] and comparison["id"]==baseline,"Incorrect task IDs")
    require(all(doc[k]==comparison[k] for k in ("source","receiver","snapshotId","snapshotSha256",
                                               "targets","denominator","fps")),"Different comparison")
    targets, = doc["targets"]
    require(meta["versions"][name]["corrective"]==meta["installation"]["deformer"]
            and meta["reopened"]["id"]==doc["id"] and meta["reopened"]["frame"]==frame
            and meta["reopened"]["installed"],"Different installed target")
    if comparison["accepted"]:
        require((refined or doc["arrays"]==comparison["arrays"]) and
                digest(old/"points.bin")==comparison["arrays"]["fittedSha256"] and
                digest(old/"original.bin")==comparison["arrays"]["originalSha256"],
                "Unexpected movement change")
    else:
        require(comparison["arrays"] is None and not (old/"points.bin").exists()
                and name=="Turn","Unexpected baseline rejection")
    pattern,mesh,high,rest,body,body_faces,base_info,version = data(path.parents[1],name)
    before,after = Snapshot(path,pattern),Snapshot(post_file,pattern)
    require(before.meta["layoutSha256"]==after.meta["layoutSha256"] and
            before.meta["source"]==after.meta["source"]==doc["source"] and
            before.meta["receiver"]==after.meta["receiver"]==doc["receiver"] and
            frame==base_info["end"]==meta["end"],"Shape, topology or UV changed")
    require(sha256(body).hexdigest()==targets["targetSha256"],"Body target changed")
    x,n,skin,*_ = before.at(frame)
    y,m,installed,*_ = after.at(frame)
    # Maya's float face-corner normals can differ by a few ulps on reopen.
    # Demand identical world positions and bound both vector and angle deltas.
    drift = float(angle(n.reshape(-1,3).astype(float),m.reshape(-1,3).astype(float)).max())
    require(np.array_equal(x,y) and distances(x,high).max()<.001 and
            np.max(np.abs(n-m))<1.e-6 and drift<.00005,"High pose changed")
    require(digest(fit/"original.bin")==doc["arrays"]["originalSha256"]
            ==sha256(skin.astype("<f4")).hexdigest() and
            digest(fit/"points.bin")==doc["arrays"]["fittedSha256"],"Arrays changed")
    saved = np.fromfile(fit/"points.bin","<f4").reshape(-1,3)
    worst = float(distances(installed,saved).max())
    require(worst<.001,"Installed mesh does not match receipt")
    obs = observations(pattern,mesh,before.high.astype(float))
    transfer = obs[0]
    raw = candidates(x.astype("<f4").astype(float),skin.astype("<f4").astype(float),obs)["fit0.03"]
    values = dict(skin=distances(transfer@skin,x),linear=distances(transfer@raw,x),
                  final=distances(transfer@installed,x))
    areas = masks(pattern,mesh,before,transfer)
    residual = {area:{k:errors(err,ids) for k,err in values.items()} for area,ids in areas.items()}
    for label,key in [("skin","before"),("linear","unconstrained"),("final","after")]:
        error = residual["whole"][label]
        ref = doc["report"][key]
        require(abs(error["p95"]-ref["p95Mm"])<.01 and abs(error["max"]-ref["maximumMm"])<.001,
                "Material fit residual changed")
    point = residual["whole"]["final"]["worst"]
    anchors = [dict(index=int(i),tag=pattern.tags[i],weight=float(w)/mesh.segments,
                    movementMm=float(distances(installed[i],skin[i])),
                    linearToFinalMm=float(distances(installed[i],raw[i])))
               for i,w in mesh.parents[point]]
    faces = after.lf
    gap = distance(installed[faces],body[body_faces].astype(float))[0]*1000.
    self_gap = self_distance(installed,faces)[0]*1000.
    shape = shape_stats(installed,skin,faces)
    require(min(gap,self_gap)>=1. and abs(gap-doc["report"]["final"]["targets"][0]["mm"])<.001 and
            abs(self_gap-doc["report"]["final"]["self"]["mm"])<.001 and shape["projectedMin"]>=.199,
            "Reopened pose failed contact or orientation")
    bind = shape_stats(installed,before.low.astype(float),faces)
    maps = texture(after,decode)
    def relative(path):
        return path.relative_to(project).as_posix()
    details = dict(source=relative(path),sourceHash=digest(path),originalSnapshot=source["snapshot"],
                   mounted=relative(post_file),mountedHash=digest(post_file),snapshot=after.folder.name,
                   verifiedMap=relative(decode),maps=maps,
                   frame=frame,pose=name,angles=SAMPLES[name],job=version["job"],
                   outputHash=version["outputHash"],inputHash=version["reopenedHash"],
                   clothShape=doc["source"]["shapeId"],receiver=doc["receiver"]["shapeId"],
                   bodyHash=targets["targetSha256"],id=doc["id"],receipt=meta["receipt"],
                   points=doc["arrays"]["fittedSha256"],peakMm=doc["report"]["final"]["movementMm"],
                   atBudget=doc["report"]["final"]["atBudget"],reopenMm=worst,normalDriftDeg=drift,
                   previous=dict(accepted=comparison["accepted"],id=baseline,receipt=stamp,
                                 p95Mm=comparison["report"]["after"]["p95Mm"],
                                 atBudget=comparison["report"]["final"]["atBudget"]),
                   residual=residual,peakAnchors=anchors,bodyMm=float(gap),selfMm=float(self_gap),
                   shape=shape,bind=bind)
    if refined:
        details["refinement"] = info
    common = dict(method=doc["method"],layout=before.meta["layoutSha256"],
                  receiverTopology=doc["receiver"]["topologyHash"],sourceTopology=doc["source"]["topologyHash"],
                  bodyTopology=targets["topologyHash"],uv=doc["receiver"]["uvSet"],fps=doc["fps"],
                  texture=after.meta["texture"],criterion={k:v for k,v in expected.items() if k!="frame"})
    return details,common


def run(catalog,entries,partial=False,refined=False):
    catalog = catalog.resolve()
    project = catalog.parents[2]
    library = load(catalog)
    poses = {}
    common = None
    for original,decoded,baseline,stamp in entries:
        path = Path(original).resolve()
        decode = Path(decoded).resolve()
        require(path.parents[3]==decode.parents[3]==project,"Use a single project")
        name = load(path)["pose"]
        require(name in SAMPLES and name not in poses,"Unknown or duplicate training pose")
        entry = library["poses"][name]
        require(entry["approved"] and entry["role"]=="sample" and entry["angles"]==list(SAMPLES[name]),
                "Expected an approved sample")
        item,identity = corrected(project,path,decode,baseline,stamp,refined)
        require(all(entry[k]==item[k] for k in ("frame","job","inputHash","outputHash"))
                and entry["take"]==path.parents[1].name,"Unexpected simulation take")
        if common is None:
            common = identity
        require(identity==common,"Inconsistent garment rest layout, texture or fit criteria")
        poses[name] = item
        print(name,"P95 mm",*(round(item["residual"][area]["final"]["p95"],4) for area in
                              ("whole","shoulder","elbow","hem","seam")),"gap mm",
              round(item["bodyMm"],5),round(item["selfMm"],5),"RGB16",round(item["maps"]["rgb16"]["p95"],6),
              flush=True)
    complete = set(poses)==set(SAMPLES)
    require(complete or partial,"Missing training samples")
    report = dict(version=1,catalog=catalog.relative_to(project).as_posix(),
                  catalogSha256=digest(catalog),complete=complete,common=common,poses=poses)
    output = project/"data"/("sleeve-bank-"+uuid4().hex[:8])
    output.mkdir()
    with (output/"bank.json").open("x",encoding="utf-8") as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
    print(output.name,complete,digest(output/"bank.json"))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog",type=Path)
    parser.add_argument("--entry",dest="entries",nargs=4,action="append",required=True,
                        metavar=("ORIGINAL","DECODED","BASELINE","RECEIPT"))
    parser.add_argument("--partial",action="store_true")
    parser.add_argument("--refined",action="store_true",help="Compare against the original 120 mm fits")
    run(**vars(parser.parse_args()))
