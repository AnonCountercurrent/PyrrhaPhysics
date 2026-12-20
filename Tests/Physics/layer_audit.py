"""Cross-check a layer_run archive at every stored time, independently of solver contacts."""
import argparse
from pathlib import Path
from uuid import uuid4

import numpy as np

from layer_run import CASES, check
from pressure_study import import_bytes, load, save, stamp
from pressure_geometry import pair


def split(job,doc,regions):
    x = np.fromfile(job/"output"/"positions.bin","<f4").reshape(-1,doc["vertexCount"],3)
    assert len(x)==doc["endFrame"]+1 and np.isfinite(x).all()
    tri = import_bytes(job,doc["triangles"])
    result = {}
    for key,m in regions.items():
        a = m["first"]
        b = a+m["count"]
        faces = tri[(a<=tri[:,0])&(tri[:,0]<b)]-np.uint32(a)
        assert len(faces)==m["faces"] and faces.max()<m["count"]
        result[key] = x[:,a:b],faces
    return result


def cross(a,b):
    return a[...,0]*b[...,1]-a[...,1]*b[...,0]


def heights(mesh, grid):
    # Count vertical ray hits by projecting each full triangle onto XZ.
    # The fixture must remain a single-valued graph on every test ray.
    positions,faces = mesh
    tri = positions.astype(float)[:,faces]*1000
    start = tri[:,:,0:1,:]
    ab = tri[:,:,1:2,:]-start
    ac = tri[:,:,2:3,:]-start
    u,v = ab[...,[0,2]], ac[...,[0,2]]
    area = cross(u,v)
    assert np.all(area<-.0001)
    out = []
    for j in range(0,len(grid),16):
        delta = grid[None,None,j:j+16,:]-start[...,[0,2]]
        b = cross(delta,v)/area
        c = cross(u,delta)/area
        keep = np.minimum(np.minimum(b,c),1-b-c)>=-1e-9
        assert keep.any(axis=1).all()
        y = start[...,1]+b*ab[...,1]+c*ac[...,1]
        maximum = np.where(keep,y,-np.inf).max(axis=1)
        minimum = np.where(keep,y,np.inf).min(axis=1)
        assert np.max(maximum-minimum)<1.e-6
        out.append((minimum+maximum)*.5)
    return np.concatenate(out,axis=1)


def peak_step(steps):
    return np.linalg.norm(steps,axis=2).max(axis=1)


def span_bound(first,second,gaps):
    # Under linear interpolation each triangle moves no faster than its
    # fastest vertex. Subtract the same translation on both sides.
    a,b = (np.diff(p.astype(float),axis=0)*1000 for p in (first,second))
    average = (a.mean(axis=1,keepdims=True)+b.mean(axis=1,keepdims=True))*.5
    rate = np.minimum(peak_step(a)+peak_step(b),peak_step(a-average)+peak_step(b-average))
    assert np.all(np.abs(np.diff(gaps))<=rate+1.e-7)
    return (gaps[:-1]+gaps[1:]-rate)*.5


def refine(folder,name,probe,outer,inner,n):
    # Check a specific piecewise-linear playback, without inventing solver states.
    errors = []
    def divide(mesh):
        p,triangles = mesh
        start = p[:-1].astype(float)
        dx = p[1:].astype(float)-start
        ratios = np.arange(n)/n
        expanded = (start[:,None]+ratios[None,:,None,None]*dx[:,None]).reshape(-1,p.shape[1],3)
        exact = np.concatenate((expanded,p[-1:]))
        rounded = exact.astype("<f4")
        errors.append(float(np.max(np.linalg.norm(exact-rounded,axis=2)))*1000.)
        return rounded,triangles
    x,y = divide(outer),divide(inner)
    stats,sha = pair(folder,name+"-linear-"+str(n),probe,x,y)
    gaps = stats["gap_mm"]
    # Any exact intermediate triangle is at most its largest vertex
    # rounding error from the corresponding triangle of the rounded stream.
    lower = span_bound(x[0],y[0],gaps)
    i = int(lower.argmin())
    return dict(parts=n,sha256=sha,roundingMm=sum(errors),minSampleMm=float(gaps.min()),
                lowerMm=float(lower[i])-sum(errors)-1.e-7,range=[i/n,(i+1)/n])


def measure(folder,probe,name,surfaces,sub,grid):
    outer,inner = surfaces["outer"],surfaces["inner"]
    dist,sha = pair(folder,name,probe,outer,inner)
    y1,y2 = heights(outer,grid),heights(inner,grid)
    delta = y1-y2
    gaps = dist["gap_mm"]
    closest = int(gaps.argmin())
    # Point-to-triangle distances alone miss interior edge crossings.
    points = np.fromfile(folder/(name+".f32"),"<f4").reshape(len(gaps),-1).min(axis=1)*1000.
    assert (points>=gaps-1.e-5).all()
    assert (np.min(abs(delta),axis=1)>=gaps-1.e-5).all()
    bound = span_bound(outer[0],inner[0],gaps)
    contact = np.flatnonzero(gaps<1.5)
    touches = np.flatnonzero(gaps<1.e-8)
    reverse = np.flatnonzero(delta.min(axis=1)<0)
    at = lambda ids:int(ids[0])*sub if len(ids) else None
    record = dict(sha256=sha,step=closest*sub,minMm=float(gaps.min()),
            steps=len(gaps)-1,boundMm=float(bound.min()),boundStep=int(bound.argmin()+1)*sub,
            firstClose=at(contact),firstTouch=at(touches),firstReverse=at(reverse),touches=len(touches),
            signedMm=float(delta.min()),innerSelf=float(dist["body_mm"].min()),
            outerSelf=float(dist["garment_mm"].min()),minVertexMm=float(points.min()),
            holdCenterMm=[float(y1[120//sub,0]),float(y2[120//sub,0])],
            holdMinMm=float(gaps[120//sub]),holdSignedMm=float(delta[120//sub,0]))
    table = [dict(step=f*sub,outerMm=float(y1[f,0]),innerMm=float(y2[f,0]),signedMm=float(delta[f,0]),
                  minSignedMm=float(delta[f].min()),gapMm=float(gaps[f]),outerVertexMm=float(points[f]),
                  segmentLowerMm=float(bound[f-1]) if f else None) for f in range(len(gaps))]
    record["samplesSha256"] = save(folder/(name+".json"),table)
    if min(bound)<=1.0001 and not name.startswith("pass"):
        record["linear"] = refine(folder,name,probe,outer,inner,16 if sub>1 else 4)
    print(name,record,flush=True)
    return record


def run(file,sha,probe):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert file.name=="layers.json" and stamp(file)==sha
    root = file.resolve().parent
    doc = load(file)
    folder = root.parent/("layer-audit-"+uuid4().hex[:8])
    folder.mkdir()
    print(folder.name,flush=True)
    grid = [(0.,0.)]+[(x*4.,z*4.) for x in range(-5,6) for z in range(-5,6) if x or z]
    report = dict(source=root.name,sha256=sha,probe=stamp(probe),rays=grid,cases={},compare={})
    assert set(doc["cases"])==set(CASES)
    streams = {}
    for name,record in doc["cases"].items():
        job = root/"cache"/"pyrrha"/name
        for key in ("job.json","result.json","steps.csv","drives.csv"):
            assert stamp(job/key)==record["sha256"][key]
        spec = load(job/"job.json")
        assert check(job,spec)==record["blocks"]
        assert spec["inputHash"]==record["inputHash"]
        assert stamp(job/"output"/"positions.bin")==record["outputHash"]
        surfaces = split(job,spec,record["blocks"])
        streams[name] = surfaces
        if len(surfaces)>1:
            report["cases"][name] = measure(folder,probe,name,surfaces,spec["physics"]["substeps"],np.array(grid))
    for a,b in (("press","repeat"),("press","reverse"),("press","film"),("press","mas"),
                ("press","alone"),("press","quiet"),("press","pass"),("up","passUp"),("pass","alone")):
        for component in sorted(streams[a].keys() & streams[b].keys()):
            left,ta = streams[a][component]
            right,tb = streams[b][component]
            assert np.array_equal(ta,tb)
            mm = np.linalg.norm(left[::6 if b=="film" else 1].astype(float)-right,axis=-1)*1000
            assert mm[0].max()==0
            report["compare"][a+"/"+b+"/"+component] = dict(peakMm=float(mm.max()),
                    p95Mm=float(np.percentile(mm,95)),holdPeakMm=float(mm[20 if b=="film" else 120].max()))
    for name,r in report["cases"].items():
        assert min(r["innerSelf"],r["outerSelf"])>.999
        if name.startswith("pass"):
            assert r["firstTouch"] and r["firstReverse"] and r["signedMm"]<-8
        else:
            assert r["minMm"]>=.999 and r["signedMm"]>=.999 and not r["touches"]
            assert r.get("linear",{}).get("lowerMm",r["boundMm"])>1.e-6
    assert stamp(probe)==report["probe"] and stamp(file)==sha
    print(folder.name,save(folder/"audit.json",report))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("sha")
    parser.add_argument("probe",type=Path)
    run(**vars(parser.parse_args()))
