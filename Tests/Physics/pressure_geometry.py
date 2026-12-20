"""Re-measure pressure clips with complete triangle queries and normal-line witnesses."""
from hashlib import sha256
import struct
import subprocess

import numpy as np

from sleeve_drape import read_rows


def pair(folder, name, probe, first, second, threads=4):
    """Write a fresh stream in the exercise probe's original little-endian format."""
    stream = folder/(name+".bin")
    table = folder/(name+".csv")
    cloud = folder/(name+".f32")
    count = len(first[0])
    assert len(second[0])==count
    with stream.open("xb") as raw:
        raw.write(struct.pack("<II",1,count))
        for xyz,faces in (first,second):
            assert xyz.ndim==3 and xyz.shape[2]==faces.shape[1]==3 and faces.ndim==2
            assert xyz.dtype==np.dtype("<f4") and faces.dtype==np.dtype("<u4")
            assert np.isfinite(xyz).all() and faces.max()<xyz.shape[1]
            raw.write(struct.pack("<II",xyz.shape[1],len(faces)))
            faces.tofile(raw)
        for a,b in zip(first[0],second[0]):
            a.tofile(raw)
            b.tofile(raw)
    subprocess.run([str(probe),str(stream),str(table),str(cloud),str(threads)],check=True)
    rows = read_rows(table)
    assert [int(r["sample"]) for r in rows]==list(range(count))
    fields = {}
    for key in ("gap_mm","garment_mm","body_mm"):
        values = np.array([float(r[key]) for r in rows])
        assert np.isfinite(values).all() and min(values)>=0
        fields[key] = values
    assert cloud.stat().st_size==4*count*first[0].shape[1]
    return fields,sha256(table.read_bytes()).hexdigest()


def actual(path, colliders, target, substeps, count):
    n = sum(c["vertexCount"] for c in colliders)
    offset = 8+12*sum(c["faceCount"] for c in colliders)
    data = np.memmap(path,"<f4","r",offset=offset,shape=(count,n*2,3))
    out = {}
    start = 0
    for c in colliders:
        stop = start+c["vertexCount"]
        assert np.array_equal(data[:,2*start:start+stop],target[c["id"]][::substeps][:count])
        out[c["id"]] = data[:,start+stop:2*stop]
        start = stop
    return out


def cast(vertices, faces, origin, axis, x=0.):
    """Intersect a line through the arm with all triangles, preserving front/back signs."""
    s = np.array([0.,axis[2],-axis[1]])
    local = (vertices.astype(np.float64)*1000-origin) @ np.array([[1.,0.,0.],s,axis]).T
    local[:,0] -= x
    tri = local[faces]
    a,b,c = (tri[:,i] for i in range(3))
    def cross(p,q):
        return p[:,0]*q[:,1]-p[:,1]*q[:,0]
    det = cross(b-a,c-a)
    idx = np.flatnonzero(np.abs(det)>1.e-12)
    weights = np.stack([cross(b,c),cross(c,a),cross(a,b)],axis=1)[idx]/det[idx,None]
    hits = np.flatnonzero(weights.min(axis=1)>=-1.e-9)
    depth = (weights[hits]*tri[idx[hits],:,2]).sum(axis=1)
    results = []
    for d,i in sorted(zip(depth,idx[hits])):
        # Adjacent triangles often report the same edge crossing.
        if results and abs(results[-1]["mm"]-d)<1.e-6 and results[-1]["sign"]==np.sign(det[i]):
            continue
        results.append(dict(face=int(i),mm=float(d),sign=int(np.sign(det[i]))))
    return results


def scan(meta, body, arm, cloth, observed, goal, rays=None):
    origin = np.asarray(meta["originCm"])*10.
    axis = np.asarray(meta["axis"])
    assert abs(np.linalg.norm(axis)-1.)<1.e-12 and axis[0]==0.
    if rays is None:
        rays = (0.,-5.,5.,-10.,10.,-20.,20.,-40.,40.,-60.,60.)
    frames = []
    for frame,xyz in enumerate(cloth[0]):
        tests = []
        for x in rays:
            rear = cast(body[0][frame],body[1],origin,axis,x)
            front = cast(arm[0][frame],arm[1],origin,axis,x)
            assert len(rear)==len(front)==2 and rear[-1]["sign"]==1 and front[0]["sign"]==-1
            lower,upper = rear[-1]["mm"],front[0]["mm"]
            hits = cast(xyz,cloth[1],origin,axis,x)
            inside = [p for p in hits if lower<=p["mm"]<=upper]
            tests.append(dict(xMm=x,lowerMm=lower,upperMm=upper,spanMm=upper-lower,
                              cloth=hits,count=len(inside),normalSigns=[p["sign"] for p in inside],
                              bodyMm=min((p["mm"]-lower for p in inside),default=None),
                              forearmMm=min((upper-p["mm"] for p in inside),default=None)))
        center = tests[0]
        assert abs(center["spanMm"]-goal[frame])<.001
        hit = cast(observed[frame],arm[1],origin,axis)
        assert len(hit)>0
        frames.append(dict(frame=frame,rays=tests,armProxyMm=hit[0]["mm"]))
    return frames
