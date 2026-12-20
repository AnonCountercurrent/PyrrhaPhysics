"""Independent double-precision triangle distances on a Maya capture.

Run offline with NumPy and SciPy. No plug-in, geometry library or C++ calls.
The report's measured distances do not participate in candidate selection.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


def dot(a,b):
    return np.einsum("...k,...k->...",a,b)


def pairs(first,second):
    # The nearest pair of vertices gives an upper bound on surface distance.
    bound = cKDTree(first.reshape(-1,3)).query(second.reshape(-1,3))[0].min()+1e-12
    al,ah = first.min(axis=1), first.max(axis=1)
    bl,bh = second.min(axis=1),second.max(axis=1)
    include = np.ones((len(first),len(second)),dtype=bool)
    for k in (1,0,2):
        include &= al[:,k,None] <= bh[None,:,k]+bound
        include &= bl[None,:,k] <= ah[:,k,None]+bound
    i,j = np.where(include)
    delta = np.maximum(0,np.maximum(al[i]-bh[j],bl[j]-ah[i]))
    good = dot(delta,delta) <= bound*bound
    assert good.any()
    return i[good],j[good]


def point_face(first,second):
    # Project onto the supporting plane and solve two barycentric
    # coefficients using the Gram matrix. Also test all edge-plane hits.
    a,b,c = second.transpose(1,0,2)
    u,v = b-a,c-a
    n = np.cross(u,v)
    nn = dot(n,n)
    uu,uv,vv = dot(u,u),dot(u,v),dot(v,v)
    det = uu*vv-uv*uv
    assert np.all(det>0) and np.all(nn>0)
    def inside(w):
        wu,wv = dot(w,u),dot(w,v)
        s,t = wu*vv-wv*uv, wv*uu-wu*uv
        return (s>=0)&(t>=0)&(s+t<=det)
    d = np.full(len(a),np.inf)
    for i in range(3):
        p = first[:,i]-a
        q = first[:,(i+1)%3]-a
        h,k = dot(n,p),dot(n,q)
        d = np.minimum(d,np.where(inside(p),h*h/nn,np.inf))
        t = np.divide(h,h-k,out=np.zeros_like(h),where=h!=k)
        hit = (h!=k)&(t>=0)&(t<=1)&inside(p+t[:,None]*(q-p))
        d[hit] = 0
        for x,y in [(a,b),(b,c),(c,a)]:
            w = first[:,i]-x
            edge = y-x
            relative = np.clip(dot(w,edge)/dot(edge,edge),0,1)
            error = w-relative[:,None]*edge
            d = np.minimum(d,dot(error,error))
    return d


def distance(first,second):
    return nearest_pair(first,second,*pairs(first,second))


def pair_distances(first,second,ia,ib):
    a,b = first[ia],second[ib]
    d = np.minimum(point_face(a,b),point_face(b,a))
    for i in range(3):
        p = a[:,i]
        u = a[:,(i+1)%3]-p
        for j in range(3):
            q = b[:,j]
            v = b[:,(j+1)%3]-q
            uu,vv,uv = dot(u,u),dot(v,v),dot(u,v)
            uq,vq = dot(u,q-p),dot(v,q-p)
            det = uu*vv-uv*uv
            s = np.divide(vv*uq-uv*vq,det,out=np.zeros_like(det),where=det>0)
            t = np.divide(uv*uq-uu*vq,det,out=np.zeros_like(det),where=det>0)
            interior = (s>0)&(s<1)&(t>0)&(t<1)
            delta = p-q+s[:,None]*u-t[:,None]*v
            d = np.minimum(d,np.where(interior,dot(delta,delta),np.inf))
    return np.sqrt(d)


def nearest_pair(first,second,ia,ib):
    d = pair_distances(first,second,ia,ib)
    best = d.argmin()
    return float(d[best]),int(ia[best]),int(ib[best])

def verify(root):
    doc = json.loads((root/"contact.json").read_bytes())
    meshes = doc["meshes"]
    shapes = [meshes[0]]+meshes
    order = doc["order"]
    n = [s["vertices"] for s in shapes]
    faces = [np.asarray(s["indices"]).reshape(-1,3) for s in shapes]
    frames = np.fromfile(root/"actual.bin","<f8").reshape(len(order),sum(n),3)
    assert np.all(np.isfinite(frames))
    worst = shift = 0
    rows = {}
    for t,frame in zip(order,frames):
        record = doc["reports"][str(t)]["checked"]
        points = np.split(frame,np.cumsum(n)[:-1])
        triangles = [p[f] for p,f in zip(points,faces)]
        maximum = float(np.linalg.norm(points[0]-points[1],axis=1).max()*1000)
        shift = max(shift,maximum)
        assert maximum<=doc["limit_mm"]
        row = dict(max_mm=maximum,before=[],display=[])
        for j,obstacle in enumerate(triangles[2:]):
            for k,key in enumerate(("before","display")):
                actual,a,b = distance(triangles[k],obstacle)
                mm = actual*1000
                measured = record["bodies"][j][key]
                worst = max(worst,abs(mm-measured["mm"]))
                assert measured["lowerMm"]<=mm+1e-8,(t,key,j,mm,measured)
                if key=="display":
                    assert measured["lowerMm"]>=1.0,(t,j,measured)
                row[key].append(dict(mm=mm,triangle=a,obstacleFace=b))
        rows[t] = row
    crossed = sum(any(x["mm"]<1e-8 for x in r["before"]) for r in rows.values())
    minimum = min((x["mm"],t,j) for t,r in rows.items() for j,x in enumerate(r["display"]))
    print(len(rows),"frames; original crossings",crossed,"minimum display gap mm",minimum)
    print("Largest displacement mm",shift,"largest report error mm",worst)
    with (root/"independent.json").open("x",encoding="utf-8") as out:
        json.dump(dict(source=doc["id"],crossed=crossed,minimum=minimum,
                       largest_mm=shift,error_mm=worst,frames=rows),out,indent=2)
    assert minimum[0]>=1.0 and worst<0.001 and crossed>0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    verify(parser.parse_args().directory)
