"""Decode native float texels with Maya's independent corner arrays and material grid."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from bake_audit import read,Sequence
from raster_study import TEXEL

BAKE = np.dtype([("value","<f4",(3,)), ("mm","<f4"), ("flags","<u4")])


def unit(v):
    norm = np.linalg.norm(v,axis=-1,keepdims=True)
    assert (norm>1e-14).all()
    return v/norm


def angle(a,b):
    # atan2 of cross and dot is stable at both 0 and 180 degrees.
    return np.degrees(np.arctan2(np.linalg.norm(np.cross(a,b),axis=1),np.einsum("ij,ij->i",a,b)))


def stats(values):
    values = np.asarray(values)
    assert np.isfinite(values).all()
    return dict(zip(("median","p95","p99","max"),np.percentile(values,[50,95,99,100]).tolist()))


def quantize(d,bits):
    maximum=(1<<bits)-1
    value=np.clip((d+1)*0.5,0,1)
    return np.floor(value*maximum+.5)*(2/maximum)-1


def reconstruct(d):
    out=d.copy()
    out[:,2]=np.sqrt(np.maximum(0,1-(out[:,:2]**2).sum(axis=1)))
    return out


class Material:
    def __init__(self,project,audit,raster,size):
        data = project/"data"
        self.audit = data/audit
        self.info = json.loads((self.audit/"reference.json").read_bytes())
        root = data/"pyrrha"/"sequences"
        high,low=[Sequence(root/self.info[k]) for k in ("high","low")]
        assert high.info["source"]==low.info["source"]
        self.hf,self.lf=[np.asarray(seq.mesh.corners).reshape(-1,3) for seq in (high,low)]
        uv = np.asarray(low.mesh.uv).reshape(-1,2).astype(float)
        self.uv=uv[np.asarray(low.mesh.uv_ids).reshape(-1,3)]
        with np.load(self.audit/"transfer.npz") as table:
            self.parent=table["parent"]
            self.bary=table["bary"]/int(table["segments"])
        self.size=size
        self.pixels=np.memmap(data/raster/("uniform-{}.bin".format(size)),TEXEL,"r",shape=(size,size))
        self.valid=self.pixels["face"]!=0xffffffff
        self.high_uv=np.matmul(self.bary,self.uv[self.parent])
        space = np.moveaxis(self.high_uv[:,1:]-self.high_uv[:,:1],1,2)
        self.uv_inverse = np.linalg.inv(space)

    def blocks(self,rows=64):
        for start in range(0,self.size,rows):
            y,x=np.nonzero(self.valid[start:start+rows])
            if not len(y):
                continue
            y+=start
            hi=self.pixels["face"][y,x]
            # Reconstruct from exact texel centers in the independently
            # recovered triangle. Do not reuse the native float weights.
            uv=np.stack([x+.5,self.size-y-.5],axis=1)/self.size
            offset=uv-self.high_uv[hi,0]
            q=np.einsum("nij,nj->ni",self.uv_inverse[hi],offset)
            a=np.concatenate((1-q.sum(axis=1,keepdims=True),q),axis=1)
            assert a.min()>-1.e-9 and a.max()<1+1.e-9
            b=np.einsum("ni,nij->nj",a,self.bary[hi])
            yield y,x,hi,self.parent[hi],a,b


class Pose:
    def __init__(self,m,t,key):
        def values(owner,field):
            return read(m.audit,t,owner,field,m.info)
        self.hp=values("high","pointsCm")[m.hf]
        self.lp=values(key,"pointsCm")[m.lf]
        self.hn=unit(values("high","normals")).reshape(-1,3,3)
        self.basis=np.stack([unit(values(key,field)) for field in ("tangent","across","normals")],
                            axis=1).reshape(-1,3,3,3)

    def at(self,hi,lo,a,b):
        origin=np.einsum("ni,nij->nj",a,self.hp[hi])
        target=np.einsum("ni,nij->nj",b,self.lp[lo])
        world=unit(np.einsum("ni,nij->nj",a,self.hn[hi]))
        basis=np.einsum("ni,nijk->njk",b,self.basis[lo])
        return world,basis,np.linalg.norm(origin-target,axis=1)*1000


def recover(direction,basis):
    return unit(np.einsum("ni,nij->nj",direction,basis))


def verify(m,folder,row):
    t,key=int(row["frame"]),row["receiver"]
    path=folder/("{}-{}.bin".format(t,key))
    raw=np.memmap(path,BAKE,"r",shape=m.valid.shape)
    flags=raw["flags"]
    assert path.stat().st_size==raw.nbytes
    assert np.array_equal(m.valid,(flags&1)!=0)
    assert not flags[~m.valid].any()
    for bit,label in enumerate(("pixels","back","far","opposed","leftHanded")):
        assert np.count_nonzero(flags&(1<<bit))==int(row[label])
    result={"frame":t,"target":key,"sha256":sha256(path.read_bytes()).hexdigest()}
    pose=Pose(m,t,key)
    samples={}
    def add(label,values):
        samples.setdefault(label,[]).append(values)
    for y,x,hi,lo,a,b in m.blocks():
        world,basis,mm=pose.at(hi,lo,a,b)
        tex=raw[y,x]
        d=tex["value"].astype(float)
        assert np.abs(np.linalg.norm(d,axis=1)-1).max()<7e-8
        add("errorMm",abs(mm-tex["mm"]))
        add("distanceMm",mm)
        add("before",angle(world,unit(basis[:,2])))
        inverse=unit(np.linalg.solve(basis.transpose(0,2,1),world[:,:,None])[:,:,0])
        for mask,criterion in [(2,-inverse[:,2]),(4,mm-5),
                              (8,-np.einsum("ni,ni->n",world,basis[:,2])),
                              (16,-np.linalg.det(basis))]:
            expected=criterion>=0 if mask in (2,8) else criterion>0
            wrong=((tex["flags"]&mask)!=0)!=expected
            if wrong.any():
                assert abs(criterion[wrong]).max()<1e-5,(mask,criterion[wrong])
            result["boundary"+str(mask)]=result.get("boundary"+str(mask),0)+int(wrong.sum())
        for mode,value in (("float",d),("rgb8",quantize(d,8)),("rgb16",quantize(d,16)),
                           ("xyOnly",reconstruct(d)),("xy8",reconstruct(quantize(d,8)))):
            add(mode,angle(world,recover(value,basis)))
    for label,blocks in samples.items():
        result[label]=stats(np.concatenate(blocks))
    assert result["float"]["max"]<0.001 and result["errorMm"]["max"]<0.001,result
    print(t,key,"float {:.7f} mmErr {:.7f} 8-bit {:.3f} 16-bit {:.5f} xy {:.2f}".format(
        *[result[k]["max"] for k in ("float","errorMm","rgb8","rgb16","xyOnly")]),flush=True)
    return result


def run(args):
    data=args.project/"data"
    folder=data/args.baked
    path=data/("PoseDecode_"+uuid4().hex[:12])
    path.mkdir()
    print(path,flush=True)
    m=Material(args.project,args.audit,args.raster,args.size)
    with (folder/"stats.csv").open(newline="") as f:
        rows=list(csv.DictReader(f))
    report=dict(audit=args.audit,raster=args.raster,baked=args.baked,size=args.size,results=[])
    for row in rows:
        if args.frames and int(row["frame"]) not in args.frames:
            continue
        result=verify(m,folder,row)
        (path/("{}-{}.json".format(result["frame"],result["target"]))).write_text(
            json.dumps(result,indent=2),encoding="utf8")
        report["results"].append(result)
    assert report["results"]
    (path/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("audit")
    parser.add_argument("raster")
    parser.add_argument("baked")
    parser.add_argument("size",type=int)
    parser.add_argument("--frames",type=int,nargs="+")
    run(parser.parse_args())
