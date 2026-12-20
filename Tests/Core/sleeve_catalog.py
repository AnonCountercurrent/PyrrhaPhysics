"""Assemble an auditable high-resolution sleeve set from independent published takes."""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from sleeve_drape import import_bytes, load, steps, distances
from sleeve_angles import SAMPLES, HOLDOUT, POSES, keys


def digest(value):
    return hashlib.sha256(value).hexdigest()


def require(value,reason):
    if not value:
        raise ValueError(reason)


def measure_motion(array,substeps,start,arrival,fps):
    high,low = start*substeps,arrival*substeps
    require(all(np.array_equal(x,array[0]) for x in array[:high+1]),"Moving pre-roll input")
    require(all(np.array_equal(x,array[-1]) for x in array[low:]),"Moving final input")
    peak = 0.
    frame = high
    index = 0
    for k in range(high+1,low+1):
        step = distances(array[k-1],array[k])
        vertex = int(step.argmax())
        if step[vertex]>peak:
            frame,index,peak = k,vertex,float(step[vertex])
    return dict(frame=frame/substeps,index=index,peakStepMm=peak,peakMmSec=peak*fps*substeps,
                first=digest(array[0]),last=digest(array[-1]))


def describe(path):
    history = load(path)
    metrics = load(path.parents[1]/"measure.json")
    name = history["pose"]
    take = path.parents[3]
    project = take.parents[1]
    meta = load(take/"solve.json")
    options = meta["settings"]
    version = meta["versions"][name]
    require(version["verified"] and version["phase"]=="complete" and version["allPoints"],
            "Unverified take "+name)
    job = project/"cache"/"pyrrha"/version["job"]
    raw = (job/"result.json").read_bytes()
    result = json.loads(raw)
    spec = load(job/"job.json")
    for field in ("inputHash","clothId","topologyHash","jobId","physics","startFrame","endFrame",
                  "vertexCount","fps","backend"):
        require(result[field]==spec[field],"Mismatched job and output "+field)
    for expected,values in [
            (job.name,[spec["jobId"],metrics["job"],history["job"]]),
            (spec["inputHash"],[version["reopenedHash"]]),
            (result["outputHash"],[version["outputHash"]]),
            (name,[metrics["pose"],path.parents[2].name]),
            (take.name,[metrics["id"],meta["id"]]),
            (spec["clothId"],[meta["clothId"]]),
            (spec["topologyHash"],[meta["topologyHash"]]),
            (30,[spec["fps"],history["fps"]]),
            (80806,[spec["vertexCount"],metrics["vertices"]])]:
        require(all(i==expected for i in values),"Take identity mismatch "+name)
    end = result["endFrame"]
    require(result["startFrame"]==0 and end==meta["end"] and history["arrival"]==72,
            "Unexpected timeline")
    require(version["checkedFrames"]==list(range(end,-1,-1)) and
            metrics["frames"]==list(range(end+1)),"Missing playback or geometry frame")
    require(version["playbackComponentMm"]<.001 and history["window"]==metrics["width"]==12,
            "Playback precision or observation width")
    require(version["curve"]==json.loads(json.dumps(keys(name,24,72,end))),"Unexpected driving path")
    require(options["segments"]==7 and options["minimum_mm"]==0 and options["travel_mm"]==30
            and not options["free_wrists"],"Different physical pattern")
    out = import_bytes(job,result["positions"])
    cloth = import_bytes(job,spec["samples"])
    body = import_bytes(job,spec["motion"])
    streams = {k:import_bytes(job,v) for k,v in spec["driveStreams"].items()}
    require(digest(out)==result["outputHash"] and digest(out[0])==version["restHash"]
            and np.array_equal(out[0],cloth[0]),"Output or initial state changed")
    require(all(digest(row)==expected for row,expected in zip(out,result["frameHashes"]))
            and len(out)==len(result["frameHashes"])==end+1,"Missing frame or changed checksum")
    model = dict(spec["physics"])
    count = model["substeps"]
    require(len(model["colliders"])==1 and model["selfContact"] and count==options["substeps"],
            "Inconsistent simulation")
    model["colliders"] = [{k:v for k,v in model["colliders"][0].items() if k!="id"}]
    require(len(body)==len(streams["targets"])==len(streams["strengths"])==end*count+1,
            "Incorrect sample count")
    require(np.all(streams["strengths"]==streams["strengths"][0]),"Animated strength")
    movements = {k:measure_motion(x,n,24,72,30) for k,x,n in
                 [("cloth",cloth,1),("body",body,count),("goals",streams["targets"],count)]}
    common = dict(topology=spec["topologyHash"],faces=digest(import_bytes(job,spec["triangles"])),
                  bodyFaces=digest(import_bytes(job,spec["colliderTriangles"])),physical=model,
                  indices=digest(streams["indices"]),weights=digest(streams["weights"]),
                  strengths=streams["strengths"][0].tolist(),
                  rest={k:v["first"] for k,v in movements.items()})
    require(steps(job,end,count)==metrics["substeps"],"Substep report changed")
    require(history["windows"][-1]["end"]==end and metrics["motionOK"]==history["summary"]["finalPass"],
            "Tail report mismatch")
    tail = history["windows"][-1]["regions"]
    for area,entry in metrics["regions"].items():
        require(entry["motionOK"]==tail[area]["motionOK"],"Inconsistent region "+area)
    quality = history["summary"]
    good = (metrics["noCrossing"] and all(r["zero"]==0 and r["mm"]>0 for r in metrics["geometry"].values())
            and quality["consecutiveWindows"] and quality["finalPass"] and quality["allZonesAtEnd"])
    details = dict(name=name,role="sample" if name in SAMPLES else "holdout",angles=POSES[name],
                   approved=bool(good),take=take.name,job=job.name,frame=end,scene=version["scene"],
                   windows=path.relative_to(project).as_posix(),curve=version["curve"],
                   manifestSha256=digest(raw),outputHash=result["outputHash"],inputHash=spec["inputHash"],
                   velocities=movements,metrics=metrics["substeps"],geometry=metrics["geometry"],
                   regions=tail,summary=quality,lastOver1Mm=(history["events"] or [None])[-1],
                   cost={k:version[k] for k in ("capture_seconds","capture_and_solve_seconds",
                        "shared_device_mib","worker_peak_mib","maya_peak_mib","bytes")})
    return common,details

def create(paths,partial=False):
    first = paths[0].resolve().parents[5]
    common = None
    takes = {}
    for path in paths:
        path = path.resolve()
        require(path.parents[5]==first and path.name=="windows.json","Expected one project")
        model,details = describe(path)
        if common is None:
            common = model
        require(model==common,"Different rest state or physical settings")
        name = details["name"]
        require(name not in takes,"Duplicate pose "+name)
        takes[name] = details
        print(name,details["take"],details["frame"],"ready",details["approved"],
              "body peak mm/s",round(details["velocities"]["body"]["peakMmSec"],3),flush=True)
    if "Flex90" in takes and "Return90" in takes:
        for target in ["cloth","body","goals"]:
            require(takes["Flex90"]["velocities"][target]["last"]==
                    takes["Return90"]["velocities"][target]["last"],"Mismatched 90-degree endpoint")
    require(partial or set(takes)==set(POSES),"Missing samples or holdouts")
    catalog = dict(version=1,samples=list(SAMPLES),holdouts=list(HOLDOUT),common=common,poses=takes,
                   ready=(set(takes)==set(POSES) and all(t["approved"] for t in takes.values())))
    folder = first/"data"/("sleeve-library-"+uuid4().hex[:8])
    folder.mkdir()
    with (folder/"catalog.json").open("x",encoding="utf-8") as f:
        json.dump(catalog,f,indent=2,allow_nan=False)
    print(folder.name,catalog["ready"])
    return folder


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("paths",nargs="+",type=Path)
    p.add_argument("--partial",action="store_true")
    create(**vars(p.parse_args()))
