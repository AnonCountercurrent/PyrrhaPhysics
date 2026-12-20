"""Read pinned training measurements without touching holdout geometry."""
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np

from sleeve_catalog import require
from sleeve_kinematics import SAMPLES, checked, distances, transform
from sleeve_normals import Snapshot
from sleeve_drape import load, import_bytes


def asset(project, rel):
    file = (project/rel).resolve()
    require(not Path(rel).is_absolute() and file.is_relative_to(project/"data") and file.is_file(),
            "Missing project data or path outside project")
    return file


def names(doc, partial):
    poses = set(doc["poses"])
    require(doc["version"]==1 and poses<=set(SAMPLES) and
            (poses==set(SAMPLES) or (partial and poses==set(SAMPLES)-{"Flex90"}))
            and doc["complete"]==(poses==set(SAMPLES)),"Only approved training names are allowed")
    return tuple(k for k in SAMPLES if k in poses)


def compatible(entry, name, catalog):
    ref = catalog["poses"][name]
    require(entry["pose"]==ref["name"]==name and entry["angles"]==ref["angles"]==list(SAMPLES[name])
            and ref["approved"] and ref["role"]=="sample" and ref["summary"]["consecutiveWindows"]
            and ref["summary"]["finalPass"] and all(ref[k]==entry[k] for k in
            ("job","frame","inputHash","outputHash")),"Unapproved training data")
    for key in ("job","originalSnapshot","snapshot","id"):
        require(re.fullmatch("[0-9a-f]{32}",entry[key]),"Malformed identifiers")
    require(entry["source"].split("/")[:3]==["data",ref["take"],name] and
            entry["mounted"].split("/")[2]==name,"Unexpected training source")


def snapshot(project, entry, common, key, rig):
    p = asset(project,entry[key])
    require(p.parent.name==entry["pose"] and p.parents[2]==project/"data","Unexpected snapshot path")
    info = json.loads(checked(p,entry[key+"Hash"]))
    token = entry["originalSnapshot" if key=="source" else "snapshot"]
    require(info["pose"]==entry["pose"] and info["snapshot"]==token and
            info["cache"]==entry["job"] and info["frames"]==[entry["frame"]],"Different input take")
    s = Snapshot(p,rig.low.pattern)
    meta = s.meta
    low,high = meta["receiver"],meta["source"]
    require(meta["units"]=="m" and meta["space"]=="world" and meta["byteOrder"]=="little"
            and meta["frames"]==[entry["frame"]] and meta["id"]==token and s.n==7 and
            meta["layoutSha256"]==common["layout"] and low["topologyHash"]==common["receiverTopology"]
            and low["kind"]=="mesh" and low["uvSet"]==common["uv"] and
            low["shapeId"]==entry["receiver"] and high["shapeId"]==entry["clothShape"] and
            high["jobId"]==entry["job"] and high["inputHash"]==entry["inputHash"] and
            high["outputHash"]==entry["outputHash"] and high["topologyHash"]==common["sourceTopology"]
            and meta["fps"]==common["fps"] and meta["texture"]==common["texture"],
            "Incompatible input sampling")
    require(np.array_equal(s.lf,rig.low.faces) and distances(s.low,rig.low.bind).max()<.001,
            "Different mesh rest shape")
    return s


class Training:
    def __init__(self, path, digest, rig, partial=False):
        path = path.resolve()
        self.project = project = path.parents[2]
        require(path.parents[1].name=="data" and path.name=="bank.json","Expected a pose bank")
        bank = json.loads(checked(path,digest))
        self.names = names(bank,partial)
        self.complete = bank["complete"]
        self.common = common = bank["common"]
        self.entries = bank["poses"]
        self.rig = rig
        self.key = digest
        self.file = path.relative_to(project).as_posix()
        catalog = json.loads(checked(asset(project,bank["catalog"]),bank["catalogSha256"]))
        require(common["method"]["algorithm"]=="material-projection-2" and
                common["criterion"]==dict(schemaVersion=2,refinement="bind-area",clearanceMm=1,
                                          budgetMm=120,maximumP95Mm=5,locked=[]),
                "Only the agreed precision pass is supported")
        for name in self.names:
            compatible(self.entries[name],name,catalog)
        self.local,self.captured,self.proof = {},{},{}
        for name in self.names:
            self._include(name)

    def _include(self,name):
        entry = self.entries[name]
        project,rig = self.project,self.rig
        raw = snapshot(project,entry,self.common,"source",rig)
        ready = snapshot(project,entry,self.common,"mounted",rig)
        frame = entry["frame"]
        x,_,base,*_ = raw.at(frame)
        y,_,low,*_ = ready.at(frame)
        require(np.array_equal(x,y),"Changed physical surface")
        folder = project/"data"/"pyrrha"/"fits"/entry["id"]
        fit = json.loads(checked(folder/"fit.json",entry["receipt"]))
        require(fit["id"]==entry["id"] and fit["request"]==dict(self.common["criterion"],frame=frame)
                and fit["method"]==self.common["method"] and fit["snapshotId"]==raw.meta["id"]
                and fit["source"]==raw.meta["source"] and fit["receiver"]==raw.meta["receiver"] and
                fit["arrays"]["fittedSha256"]==entry["points"] and fit["accepted"] and
                fit["arrays"]["originalSha256"]==sha256(base.astype("<f4")).hexdigest(),
                "Incompatible fit package")
        points = np.frombuffer(checked(folder/"points.bin",entry["points"]),"<f4").reshape(base.shape)
        job = project/"cache"/"pyrrha"/entry["job"]
        spec = load(job/"job.json")
        body = import_bytes(job,spec["motion"])[-1]
        target, = fit["targets"]
        require(np.array_equal(import_bytes(job,spec["colliderTriangles"]),rig.body.faces) and
                target["topologyHash"]==self.common["bodyTopology"] and
                target["targetSha256"]==entry["bodyHash"]==sha256(body).hexdigest() and
                spec["inputHash"]==entry["inputHash"],"Different target sample")
        skin,r,collider = rig.at(SAMPLES[name])
        diff = dict(skinMm=float(distances(skin,base).max()),bodyMm=float(distances(collider,body).max()),
                    savedMm=float(distances(low,points).max()))
        require(max(diff.values())<.001,"Maya shape or target drift")
        # Remove only the skinned residual in the original material order.
        self.local[name] = transform(r.swapaxes(1,2),low-base)
        self.captured[name] = low.copy()
        self.proof[name] = diff
