"""Independent topology, pose, compression and UV checks on the Maya sample buffers."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from uuid import uuid4
import sys

import numpy as np

from raster_study import reference, TEXEL
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Maya"))
from sleeve_pattern import Pattern


def measure(points, faces):
    x,y,z = points[faces].transpose(1,0,2)
    area2 = np.linalg.norm(np.cross(y-x,z-x),axis=1)
    sides = np.stack([np.linalg.norm(v,axis=1) for v in (y-x,z-y,x-z)])
    return area2,area2/sides.max(axis=0)


def corners(pattern):
    return (np.array(pattern.faces,"<u4"), np.array(pattern.uv_faces,"<u4"),np.array(pattern.uv,"<f4"))


def load_samples(path, modes, patterns):
    with path.open("rb") as f:
        version,count = struct.unpack("<II",f.read(8))
        assert version == 1 and count == len(modes["samples"])
        size = 0
        for name,pat in patterns.items():
            n,m = struct.unpack("<II",f.read(8))
            assert (n,m) == (len(pat.points),len(pat.faces))
            faces,ids,uv = corners(pat)
            assert f.read(12*m) == faces.tobytes()
            raw = faces.tobytes()+ids.tobytes()+uv.T.copy().tobytes()
            assert sha256(raw).hexdigest() == modes["hashes"][name]
            size += n
        data = np.fromfile(f,"<f4").reshape(count,size,3)
    result = {}
    start = 0
    for name,pat in patterns.items():
        stop = start+len(pat.points)
        result[name] = data[:,start:stop,:]
        expected = np.array(pat.points)*.01
        assert np.abs(expected-result[name][0]).max() < 5e-7
        start = stop
    return result


def evaluate(base,mode,options,patterns):
    with (base/(mode+".csv")).open(newline="") as f:
        rows = list(csv.DictReader(f))
    samples = options["samples"]
    points = load_samples(base/(mode+".bin"),options,patterns)
    assert len(rows) == len(samples)
    assert [int(row["sample"]) for row in rows] == list(range(len(rows)))
    assert options["reloadMaxM"] < 1e-6
    result = {}
    for field in ("body_mm","garment_mm","gap_mm"):
        v = np.array([float(row[field]) for row in rows])
        assert np.isfinite(v).all() and v.min() >= 0.
        i = int(v.argmin())
        stat = dict(minimum=float(v.min()),below1=int((v<1).sum()),intersections=int((v<1e-6).sum()),
                    worst=samples[i],faces=rows[i])
        if stat["intersections"]:
            stat["first"] = samples[int((v<1e-6).argmax())]
        result[field] = stat
        print(mode,field,round(stat["minimum"],5),"below 1",stat["below1"],"intersections",stat["intersections"])
    for name,pat in patterns.items():
        faces = np.array(pat.faces)
        pts = points[name].astype(float)
        # Ring through the elbow crease and cross-sectional shrinkage there.
        ring = pts[:,pat.rings[1][9]]
        center = ring.mean(axis=1,keepdims=True)
        radius = np.linalg.norm(ring-center,axis=-1).mean(axis=1)
        area,height = measure(pts[0],faces)
        ratio = []
        for p in pts:
            a,h = measure(p,faces)
            assert (h>0).all()
            ratio.append(a/area)
        ratio = np.asarray(ratio)
        for k in (90,120):
            i = next(i for i,s in enumerate(samples) if s["pose"]=="Flex"+str(k) and s["frame"]==72)
            indices = np.array([i in pat.rings[1][9] for i in range(len(pat.points))])
            elbow = ratio[i,indices[faces].any(axis=1)]
            stat = dict(radiusRatio=float(radius[i]/radius[0]),minAreaRatio=float(elbow.min()),
                        maxAreaRatio=float(elbow.max()))
            result[name+str(k)] = stat
            print(mode,name,k,*(round(x,4) for x in stat.values()))
        result[name+"AltitudeMm"] = 1000*float(height.min())
        result[name+"MinAreaRatio"] = float(ratio.min())
    return result

def layout(base,report,pattern,exe):
    n = max(map(int,report["rest"]))
    info = report["rest"][str(n)]
    job = base.parents[1]/"cache"/"pyrrha"/info["job"]
    spec = json.loads((job/"job.json").read_bytes())
    tri = np.fromfile(job/spec["triangles"]["path"],"<u4").reshape(-1,3)
    samples = np.memmap(job/spec["samples"]["path"],"<f4","r",shape=tuple(spec["samples"]["shape"]))
    xyz = samples[0]
    data = base/("receiver-"+uuid4().hex[:8])
    data.mkdir()
    faces,ids,uv = corners(pattern)
    low = np.array(pattern.points)*.01
    refined = pattern.refine(n)[0]
    assert np.array_equal(refined.faces,tri)
    delta = np.max(abs(xyz-np.array(refined.vectors(low))))
    assert delta < 5e-7
    _,alt = measure(xyz.astype(float),tri)
    assert alt.min()*1000 > info["thicknessMm"]
    with (data/"input.bin").open("xb") as f:
        f.write(struct.pack("<I",n))
        for p,t in ((xyz,tri),(low,faces)):
            f.write(struct.pack("<II",len(p),len(t)))
            p.astype("<f4").tofile(f)
            t.tofile(f)
    with (data/"uv.bin").open("xb") as f:
        f.write(struct.pack("<I",len(uv)))
        uv.tofile(f)
        ids.tofile(f)
    result = dict(folder=data.name,sourceVertices=len(xyz),sourceFaces=len(tri),minAltitudeMm=1000*float(alt.min()),
                  maxBindComponentMm=1000*float(delta))
    for size in (1024,2048):
        out = data/("grid-{}.bin".format(size))
        report = subprocess.check_output([str(exe),str(data/"input.bin"),str(data/"uv.bin"),
                                          str(size),str(out)],text=True).split()
        names = "islands seams boundary mirrored covered missedSource missedReceiver missedIslands".split()
        stats = dict(zip(names,map(int,report[2:])))
        assert stats["missedReceiver"] == stats["missedIslands"] == stats["mirrored"] == 0
        assert stats["islands"] == 3 and stats["boundary"] == 128
        owner = reference(uv[ids].astype(float),size)
        tex = np.memmap(out,TEXEL,"r",shape=owner.shape)
        mask = tex["face"] != 0xffffffff
        assert np.array_equal(mask,owner>=0)
        assert int(mask.sum()) == stats["covered"]
        assert np.array_equal(tex["face"][mask]//(n*n),owner[mask])
        assert stats["missedSource"] == len(tri)-len(np.unique(tex["face"][mask]))
        result[str(size)] = stats
    print("Material checks",result)
    return result


def study(base,exe):
    meta = json.loads((base/"rig.json").read_bytes())
    patterns = dict(Knit=Pattern(True),Body=Pattern(False))
    result = {name:evaluate(base,name,options,patterns) for name,options in meta["modes"].items()}
    assert result["Linear"]["garment_mm"]["intersections"] > 0
    assert all(result["Dual"][name]["minimum"]>1. for name in ("body_mm","garment_mm","gap_mm"))
    result["layout"] = layout(base,meta,patterns["Knit"],exe)
    with (base/"check.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base",type=Path)
    p.add_argument("exe",type=Path)
    study(**vars(p.parse_args()))
