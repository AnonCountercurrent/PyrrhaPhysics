"""Exact, discrete clothing distances to the displayed geometry in Maya snapshots."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile

SURFACES = (
    "UpperBody", "L_Forearm", "R_Forearm", "Neck", "BeltProxy", "TailoredBand",
    "Calfskin", "PleatedTrousers", "Buckle", "Topstitch", "Welt", "Keeper", "ClaspReturn",
    "TongueHoles", "SlantedPockets", "WristBeads", "WristChain", "Signet",
    *("Loop%02d"%i for i in range(7)))


def animated(source,data):
    for sample in data["frames"]:
        frame = sample["frame"]
        folder = source/str(frame)
        if hashlib.sha256((folder/"Jersey.xyz").read_bytes()).hexdigest()!=sample["positionsHash"]:
            raise ValueError("Snapshot changed at frame "+str(frame))
        yield frame,folder/"Jersey",folder


def static(source,data,job,names,parent):
    """Use only for a stationary shot. Cross-check all supplied pose samples."""
    doc = json.loads((job/"result.json").read_bytes())
    first = source/"0"
    expected = doc["frameHashes"]
    if doc["startFrame"]!=0 or len(expected)!=doc["endFrame"]+1 or not expected:
        raise ValueError("Expected zero-based job")
    if hashlib.sha256((first/"Jersey.xyz").read_bytes()).hexdigest()!=expected[0]:
        raise ValueError("Job and Maya snapshot start at different poses")
    t = (job/"input/triangles.bin").read_bytes()
    if (first/"Jersey.tri").read_bytes()!=t:
        raise ValueError("Job and Maya snapshot have different topology")
    if len(data["frames"])<2:
        raise ValueError("Supply at least two snapshots of the static surfaces")
    for name in names:
        ref = (first/(name+".xyz")).read_bytes()
        for sample in data["frames"]:
            if (source/str(sample["frame"])/(name+".xyz")).read_bytes()!=ref:
                raise ValueError("Moving surface in a static comparison: "+name)
    with tempfile.TemporaryDirectory(dir=parent) as temporary:
        root = Path(temporary)
        (root/"Jersey.tri").write_bytes(t)
        with (job/"output/positions.bin").open("rb") as positions:
            for frame,digest in enumerate(expected):
                xyz = positions.read(doc["vertexCount"]*12)
                if hashlib.sha256(xyz).hexdigest()!=digest:
                    raise ValueError("Corrupt job positions at frame "+str(frame))
                (root/"Jersey.xyz").write_bytes(xyz)
                yield frame,root/"Jersey",first
            if positions.read(1):
                raise ValueError("Extra position data")


def check(tool,source,target,names,job=None):
    data = json.loads((source/"frames.json").read_bytes())
    absent = set(names).difference(data["parts"])
    if absent:
        raise ValueError("Missing surfaces: "+", ".join(sorted(absent)))
    minima = {}
    with target.open("x",encoding="utf-8",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame","surface","distance_mm","jersey_face","surface_face"])
        snapshots = static(source,data,job,names,target.parent) if job else animated(source,data)
        for frame,garment,folder in snapshots:
            result = subprocess.run([str(tool),"--pair",str(garment),
                                     *(str(folder/s) for s in names)],capture_output=True,text=True)
            if result.returncode not in (0,2):
                raise RuntimeError(result.stderr)
            rows = list(csv.DictReader(io.StringIO(result.stdout)))
            if [row["surface"] for row in rows]!=list(names):
                raise RuntimeError("Incomplete surface report")
            for row in rows:
                name = row["surface"]
                gap = 1000*float(row["distance_m"])
                if not 0<=gap<1.e5:
                    raise ValueError("Unexpected snapshot distance")
                writer.writerow([frame,name,gap,row["source_face"],row["other_face"]])
                minima[name] = min(minima.get(name,(float("inf"),0)),(gap,frame))
            if frame%25==0:
                stream.flush()
                print(frame,min(minima.values()),flush=True)
    print(json.dumps(minima,indent=2))
    if not minima or min(minima.values())[0]<=1e-6:
        raise ValueError("Touching or intersecting surfaces")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tool",type=Path)
    parser.add_argument("source",type=Path)
    parser.add_argument("target",type=Path)
    parser.add_argument("--still-job",type=Path,help="Use every cached frame on a motionless character")
    parser.add_argument("--surfaces",nargs="+",default=SURFACES)
    options = parser.parse_args()
    check(options.tool.resolve(),options.source,options.target,options.surfaces,options.still_job)
