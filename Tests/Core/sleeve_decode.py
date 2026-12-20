"""Cross-check signed world normals against Maya with an independent receiver UV grid."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time
from uuid import uuid4

import numpy as np

from sleeve_normals import Pattern, ELBOW, Snapshot, load
from pose_rgb import rgb
from pose_decode import angle, stats, quantize, reconstruct, recover, unit


def grid(snap):
    # Rasterize only the 3,280 low triangles. Derive the child cell analytically
    # at each sample. Never read the worker triangle lookup or barycentrics.
    w,h = [snap.meta["texture"][k] for k in ("width","height")]
    uv = snap.uv[snap.uv_ids].astype(float)
    axes = uv[:,1:]-uv[:,:1]
    inv = np.linalg.inv(axes)
    signed = np.linalg.det(axes)
    assert (np.abs(signed)>0).all()
    face = np.full((h,w),-1,dtype=np.int32)
    for k,tri in enumerate(uv):
        (left,bottom),(right,top) = [np.floor(func(tri,axis=0)*[w,h]).astype(int)
                                     for func in (np.min,np.max)]
        y,x = np.mgrid[bottom:min(top+1,h),left:min(w,right+1)]
        u,v = (x+.5)/w,(y+.5)/h
        valid = np.ones_like(x,bool)
        loop = tri if signed[k]>0 else tri[::-1]
        for a,b in zip(loop,np.roll(loop,-1,axis=0)):
            du,dv = b-a
            edge = du*(v-a[1])-dv*(u-a[0])
            inclusive = dv<0 or (dv==0 and du<0)
            valid &= edge>=0 if inclusive else edge>0
        assert (face[h-1-y[valid],x[valid]]==-1).all()
        face[h-1-y[valid],x[valid]]=k
    assert len(np.unique(face[face>=0]))==len(snap.lf)
    return face,uv,inv


def zones(snap,pattern):
    by_edge = {}
    for i,(face,uv) in enumerate(zip(snap.lf,snap.uv_ids)):
        for opp in range(3):
            ids = [(opp+1)%3,(opp+2)%3]
            key = tuple(sorted(face[ids]))
            by_edge.setdefault(key,[]).append((i,opp,tuple(sorted(uv[ids]))))
    seam = np.zeros_like(snap.lf,dtype=bool)
    for shared in by_edge.values():
        assert 1<=len(shared)<=2
        if len(shared)==2 and shared[0][2]!=shared[1][2]:
            for i,j,_ in shared:
                seam[i,j] = True
    assert seam.sum()==212
    side,t,_ = np.array(pattern.tags).T
    groups = dict(elbow=(side==1)&(abs(t-ELBOW)<=9),cuff=(side==1)&(t>=55),
                  left=(side==1),hem=(side==0)&(t<=2))
    return {name:mask[snap.lf] for name,mask in groups.items()},seam


def child(lo,bary,n):
    uv = np.clip(bary[:,1:],0,1)*n
    # Deterministic inward tie break on an edge. Normals on shared edges are
    # checked against the decoded map below.
    i,j = np.floor(uv*(1.-1e-12)+1e-13).astype(int).T
    a,b = uv.T-[i,j]
    top = a+b>1.+1e-10
    assert (i+j<n).all()
    faces = np.asarray(lo,dtype=np.int64)*n*n + i*(2*n-i)+2*j+top
    weights = np.stack([1.-a-b,a,b],axis=1)
    weights[top] = np.stack([1.-b[top],a[top]+b[top]-1.,1.-a[top]],axis=1)
    assert weights.min()>-2.e-10 and weights.max()<1.+2.e-10
    return faces,weights


def blocks(snap,lookup,rows=48):
    face,uv,inv = lookup
    h,w = face.shape
    for start in range(0,h,rows):
        y,x = np.nonzero(face[start:start+rows]>=0)
        if not len(x):
            continue
        y += start
        lo = face[y,x]
        delta = np.stack([(x+.5)/w,(h-y-.5)/h],axis=1)-uv[lo,0]
        q = np.einsum("ni,nij->nj",delta,inv[lo])
        b = np.column_stack([1.-q.sum(axis=1),q])
        assert b.min()>-1.e-10 and b.max()<1.+1.e-10
        hi,a = child(lo,b,snap.n)
        yield y,x,lo,b,hi,a


def axes(snap,t):
    x,hn,y,ln,tangent,across = snap.at(t)
    basis = np.stack([unit(v.astype(float)) for v in (tangent,across,ln)],axis=2)
    return x[snap.hf],unit(hn.astype(float)),y[snap.lf],basis


def interpolate(data,lo,b,hi,a):
    high,hn,low,frame = data
    n = unit(np.einsum("ij,ijk->ik",a,hn[hi]))
    basis = np.einsum("ij,ijkl->ikl",b,frame[lo])
    p = np.einsum("ij,ijk->ik",a,high[hi])
    q = np.einsum("ij,ijk->ik",b,low[lo])
    return n,basis,np.linalg.norm(p-q,axis=1)*1000


def summarize(values):
    return dict(**stats(values),over10=int((values>10).sum()),
                over10Pct=float((values>10).mean()*100))

def analyze(path):
    begin = time.perf_counter()
    pattern = Pattern(True)
    s = Snapshot(path,pattern)
    t, = s.meta["frames"]
    delivery = s.folder/"textures"/("frame-"+str(t))
    doc = load(delivery/"pose.json")
    assert doc["frame"]==t and doc["normal"]["bitsPerChannel"]==16 and not s.meta["texture"]["invertGreen"]
    lookup = grid(s)
    face,uv,_ = lookup
    size = np.array(face.shape[::-1])
    image = rgb(delivery).astype(float)*(2./65535.)-1.
    risk = rgb(delivery,"risk")
    assert np.array_equal(risk[:,:,0]!=0,face>=0)
    assert np.all(risk[face<0]==0)
    raw = (delivery/"deviation.f32").read_bytes()
    assert sha256(raw).hexdigest()==doc["deviation"]["sha256"]
    diff = np.frombuffer(raw,"<f4").reshape(face.shape)
    groups,seam = zones(s,pattern)
    v = uv*size
    opp = np.linalg.norm(np.roll(v,1,axis=1)-np.roll(v,-1,axis=1),axis=2)
    altitude = np.abs(np.linalg.det(v[:,1:]-v[:,:1]))[:,None]/opp
    data = axes(s,t)
    arrays = {}
    seen = np.zeros(len(s.hf),bool)
    def collect(k,values):
        arrays.setdefault(k,[]).append(values)
    for y,x,lo,b,hi,a in blocks(s,lookup):
        seen[hi] = True
        n,basis,mm = interpolate(data,lo,b,hi,a)
        measured = image[y,x]
        direction = unit(np.einsum("ni,nij->nj",n,np.linalg.inv(basis)))
        back = direction[:,2]<=0
        far = mm>doc["thresholdMm"]
        assert np.max(np.abs(mm-diff[y,x]))<.0001
        assert np.array_equal(back,risk[y,x,1]>0)
        assert np.array_equal(far,risk[y,x,2]>0)
        assert np.max(np.abs(measured-direction))<1./65535+1.e-6
        collect("opposed",np.einsum("ij,ij->i",n,basis[:,2])<=0)
        collect("back",back)
        collect("far",far)
        collect("mm",mm)
        collect("seam",np.any((b*altitude[lo]<=1.5)&seam[lo],axis=1))
        for key,ids in groups.items():
            collect(key,np.einsum("ij,ij->i",b,ids[lo])>=.5)
        collect("skin",angle(n,basis[:,2]))
        for label,decoded in (("rgb16",measured),("rgb8",quantize(direction,8)),
                              ("xy16",reconstruct(measured)),("xy8",reconstruct(quantize(direction,8)))):
            collect(label,angle(n,recover(decoded,basis)))
    assert seen.all()
    by_pixel = {k:np.concatenate(parts) for k,parts in arrays.items()}
    assert np.max(by_pixel["rgb16"])<.01
    assert np.count_nonzero(by_pixel["opposed"])==doc["stats"]["opposedNormals"]
    assert np.count_nonzero(by_pixel["back"])==doc["stats"]["nonPositiveZ"]
    assert np.count_nonzero(by_pixel["far"])==doc["stats"]["beyondThreshold"]
    areas = {name:by_pixel[name] for name in groups}
    areas.update(whole=np.ones(len(by_pixel["mm"]),bool),seam=by_pixel["seam"],
                 reversed=by_pixel["back"],forward=~by_pixel["back"])
    report = {}
    for name,mask in areas.items():
        if not mask.any():
            continue
        report[name] = dict(count=int(mask.sum()),nonPositivePct=float(by_pixel["back"][mask].mean()*100),
            over5mmPct=float(by_pixel["far"][mask].mean()*100),distanceMm=stats(by_pixel["mm"][mask]),
            **{k:summarize(by_pixel[k][mask]) for k in ("skin","rgb16","rgb8","xy16","xy8")})
    info = dict(snapshot=s.folder.name,sample=path.name,frame=t,size=size.tolist(),regions=report,
                sourceFaces=int(seen.sum()),covered=int((face>=0).sum()),uvCoverage=float((face>=0).mean()),
                inspection=doc["stats"],elapsed=time.perf_counter()-begin,
                bytes=sum(p.stat().st_size for p in (s.folder/"textures").rglob("*") if p.is_file()))
    target = path.with_name("decoded-"+uuid4().hex[:8]+".json")
    with target.open("x",encoding="utf-8") as f:
        json.dump(info,f,indent=2,allow_nan=False)
    print(target,round(info["elapsed"],2),info["bytes"],flush=True)
    for name in ("whole","elbow","seam"):
        values = report[name]
        print(name,values["count"],"back %",round(values["nonPositivePct"],3),
              "p95 deg",*[round(values[k]["p95"],5) for k in ("skin","rgb16","rgb8","xy16","xy8")],
              "max",round(values["rgb16"]["max"],6),flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("samples",type=Path,nargs="+")
    for path in p.parse_args().samples:
        analyze(path)
