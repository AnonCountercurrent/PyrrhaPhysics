"""Independent surface sampling of real PNGs, including UV seams and a filter footprint."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from scipy.ndimage import distance_transform_edt
from pose_decode import angle,recover,stats,Material,Pose
from pose_files import read_pose


def check_padding(plain,padded,valid,radius):
    distance=distance_transform_edt(~valid)
    added=(distance>0)&(distance<=radius)
    assert np.array_equal(plain[~added],padded[~added])
    yy,xx=np.nonzero(added)
    # Enumerate donor offsets in global row-major order, grouped by the
    # independently computed exact squared distance.
    squared=np.rint(distance[added]**2).astype(int)
    for key in np.unique(squared):
        test=squared==key
        y,x=yy[test],xx[test]
        for dy in range(-radius,radius+1):
            for dx in range(-radius,radius+1):
                if dy*dy+dx*dx!=key:
                    continue
                iy,ix=y+dy,x+dx
                inside=(iy>=0)&(ix>=0)&(iy<len(valid))&(ix<valid.shape[1])
                good=inside.copy()
                good[inside]=valid[iy[inside],ix[inside]]
                assert np.array_equal(plain[iy[good],ix[good]],padded[y[good],x[good]])
                y,x=y[~good],x[~good]
        assert len(y)==0
    return len(yy)


def boundary(m):
    edges={}
    for f,ids in enumerate(m.hf):
        for k in range(3):
            a,b=k,(k+1)%3
            if ids[a]>ids[b]:
                a,b=b,a
            edges.setdefault((ids[a],ids[b]),[]).append((f,a,b))
    outer=[]
    seam=[]
    for group in edges.values():
        if len(group)==1:
            outer.extend(group)
        else:
            assert len(group)==2
            (i,a,b),(j,c,d)=group
            if np.abs(m.high_uv[i,[a,b]]-m.high_uv[j,[c,d]]).max()>1e-9:
                seam.extend(group)
    assert len(outer)==480 and len(seam)==184
    return outer,seam


def edge_samples(edges,n=16):
    f,a,b=np.array(edges).T
    weights=np.zeros((len(edges),n,3))
    rows=np.arange(len(f))
    t=(np.arange(n)+.5)/n
    weights[rows,:,a]=1-t
    weights[rows,:,b]=t
    return np.repeat(f,n),weights.reshape(-1,3)


def surface_samples(mesh):
    # A center and the six permutations of an asymmetric interior location.
    from itertools import permutations
    w=np.array([[1/3]*3]+list(permutations([.08,.29,.63])))
    return np.repeat(np.arange(len(mesh.hf)),len(w)),np.tile(w,(len(mesh.hf),1))


def bilinear(image,uv):
    size=len(image)
    location=(uv*np.array([1,-1])+np.array([0,1]))*size-.5
    start=np.floor(location).astype(int)
    alpha=location-start
    result=np.zeros((len(uv),3))
    for i in range(2):
        for j in range(2):
            x,y=(start+[i,j]).clip(0,size-1).T
            factor=(alpha[:,0] if i else 1-alpha[:,0])*(alpha[:,1] if j else 1-alpha[:,1])
            result+=image[y,x]*factor[:,None]
    return result


class Samples:
    def __init__(self,m,pose,hi,a):
        self.high=hi
        self.low=lo=m.parent[hi]
        b=np.einsum("ni,nij->nj",a,m.bary[hi])
        self.uv=np.einsum("ni,nij->nj",b,m.uv[lo])
        self.world,self.basis,_=pose.at(hi,lo,a,b)

    def compare(self,image,seam=False):
        local=bilinear(image,self.uv)
        n=np.linalg.norm(local,axis=1)
        restored=recover(local,self.basis)
        delta=angle(restored,self.world)
        i=delta.argmax()
        report=stats(delta)
        report.update(count=len(delta),above5=int((delta>5).sum()),above15=int((delta>15).sum()),
                      minMagnitude=float(n.min()),worst=dict(high=int(self.high[i]),low=int(self.low[i]),
                                                             uv=self.uv[i].tolist()))
        if seam:
            def variation(v):
                pair=v.reshape(-1,2,16,3)
                return stats(angle(pair[:,0].reshape(-1,3),pair[:,1].reshape(-1,3)))
            report["differenceAcrossSeam"]=variation(restored)
            report["referenceAcrossSeam"]=variation(self.world)
        return report


def run(args):
    data=args.project/"data"
    package=data/args.maps
    folder=data/("Filter_"+uuid4().hex[:12])
    folder.mkdir()
    print(folder,flush=True)
    m=Material(args.project,args.audit,args.raster,1024)
    pose=Pose(m,args.frame,args.target)
    outer,seam=boundary(m)
    groups=dict(boundary=Samples(m,pose,*edge_samples(outer)),seam=Samples(m,pose,*edge_samples(seam)),
                inside=Samples(m,pose,*surface_samples(m)))
    results=[]
    for size in args.sizes:
        source=None
        for gap in (0,args.padding):
            directory=package/("{}-{}-{}".format(args.target,size,gap))
            meta,raw=read_pose(directory)
            assert meta["frame"]==args.frame and meta["normal"]["bitsPerChannel"]==16
            assert meta["normal"]["channels"]==["tangent","bitangent","normal"]
            codes=np.frombuffer(raw["normal"],"<u2").reshape(size,size,3)
            risk=np.frombuffer(raw["risk"],"u1").reshape(size,size,3)
            valid=risk[:,:,0]!=0
            if not gap:
                source=codes.copy()
                controls=[meta[k]["sha256"] for k in ("risk","deviation")]
                assert (codes[~valid]==[32768,32768,65535]).all()
            else:
                assert [meta[k]["sha256"] for k in ("risk","deviation")]==controls
                added=check_padding(source,codes,valid,gap)
                assert added==meta["stats"]["padded"] and meta["stats"]["paddingRadius"]==gap
            image=codes.astype(float)*(2/65535)-1
            for level in range(4):
                row=dict(size=size,padding=gap,level=level,filteredSize=len(image))
                for k,g in groups.items():
                    row[k]=g.compare(image,k=="seam")
                results.append(row)
                print(size,gap,level,*["{:.3f}".format(row[k]["p95"]) for k in groups],flush=True)
                if level<3:
                    image=image.reshape(len(image)//2,2,len(image)//2,2,3).mean(axis=(1,3))
    (folder/"report.json").write_text(json.dumps(dict(maps=args.maps,audit=args.audit,frame=args.frame,
                                                   target=args.target,results=results),indent=2),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("audit")
    parser.add_argument("raster")
    parser.add_argument("maps")
    parser.add_argument("--frame",type=int,default=60)
    parser.add_argument("--target",default="low")
    parser.add_argument("--sizes",type=int,nargs="+",default=[512,1024,2048])
    parser.add_argument("--padding",type=int,default=8)
    run(parser.parse_args())
