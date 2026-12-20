"""Resolution response at identical material locations using Maya face-corner normals."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from sleeve_drape import Pattern, ELBOW, load
from refine import Refinement
from pose_decode import angle, stats, unit


def stencil(n):
    ref = Refinement(3, [(0,1,2)],n)
    return np.array(ref.vectors(np.eye(3)))[ref.faces]


def projection(n, probes):
    # Rows of the matrix are child corners in original material coordinates.
    tri = stencil(n)
    weights = np.einsum("ij,kjl->ikl",probes,np.linalg.inv(tri))
    hits = (weights.min(axis=2)>1e-10)
    assert (hits.sum(axis=1)==1).all(), "Use interior samples, including on the second mesh"
    idx = hits.argmax(axis=1)
    sample = weights[np.arange(len(probes)),idx]
    assert np.max(np.abs(np.einsum("ij,ijk->ik",sample,tri[idx])-probes))<1e-12
    return idx,sample


def sample(data,tri,weights):
    return np.einsum("ij,ijk->ik",weights,data[tri].astype(float))


class Snapshot:
    def __init__(self,path,pattern):
        take = load(path)
        base = path.parents[1]
        assert base.name==take["take"] and path.parent.name==take["pose"]
        self.folder = folder = base.parent/"pyrrha"/"bakes"/take["snapshot"]
        assert sha256((folder/"snapshot.json").read_bytes()).hexdigest()==take["sha256"]
        self.meta = doc = load(folder/"snapshot.json")
        version = load(base/"solve.json")["versions"][take["pose"]]
        src,rec = doc["source"],doc["receiver"]
        assert version["verified"] and src["jobId"]==take["cache"]==version["job"]
        assert src["inputHash"]==version["reopenedHash"] and src["outputHash"]==version["outputHash"]
        self.n = n = doc["denominator"]
        layout = (folder/"layout.bin").read_bytes()
        assert sha256(layout).hexdigest()==doc["layoutSha256"]
        offset = 0
        def read(count,dtype,cols=3):
            nonlocal offset
            array = np.frombuffer(layout,dtype,count*cols,offset=offset).reshape(count,cols)
            offset += array.nbytes
            return array
        self.high = read(src["vertices"],"<f4")
        self.hf = read(src["triangles"],"<u4")
        self.low = read(rec["vertices"],"<f4")
        self.lf = read(rec["triangles"],"<u4")
        self.uv_ids = read(rec["triangles"],"<u4")
        self.uv = read(rec["uvCount"],"<f4",2)
        assert len(layout)==offset
        assert np.array_equal(pattern.faces,self.lf)
        mesh = pattern.refine(n)[0]
        assert np.array_equal(mesh.faces,self.hf)
        assert np.max(np.abs(np.asarray(mesh.vectors(self.low.astype(float)))-self.high))<5e-7
        pose_file = folder/"poses.bin"
        assert pose_file.stat().st_size==doc["sampleBytes"]*len(doc["frames"])
        self.raw = np.memmap(pose_file,"u1",mode="r")

    def at(self,frame):
        k = self.meta["frames"].index(frame)
        size = self.meta["sampleBytes"]
        buf = self.raw[size*k:size*(k+1)]
        assert sha256(buf).hexdigest()==self.meta["samples"][k]["sha256"]
        assert np.frombuffer(buf,"<i4",1)[0]==frame
        offset = 4
        def read(count,dtype):
            nonlocal offset
            values = np.frombuffer(buf,dtype,count*3,offset=offset).reshape(-1,3)
            offset+=values.nbytes
            return values
        x = read(len(self.high),"<f8")
        hn = read(3*len(self.hf),"<f4").reshape(-1,3,3)
        y = read(len(self.low),"<f8")
        ln,t,b = [read(3*len(self.lf),"<f4").reshape(-1,3,3) for _ in range(3)]
        assert offset==size
        return x,hn,y,ln,t,b


class Surface:
    def __init__(self,snapshot,probes):
        self.snapshot = snapshot
        n = snapshot.n
        idx,weights = projection(n,probes)
        self.face = (np.arange(len(snapshot.lf))[:,None]*n*n+idx).ravel()
        self.weights = np.tile(weights,(len(snapshot.lf),1))
        self.receiver = np.repeat(np.arange(len(snapshot.lf)),len(probes))
        self.bary = np.tile(probes,(len(snapshot.lf),1))

    def at(self,t):
        x,hn,y,ln,_,_ = self.snapshot.at(t)
        tri = x[self.snapshot.hf]
        world = sample(tri,self.face,self.weights)
        normals = unit(sample(unit(hn.astype(float)),self.face,self.weights))
        face = unit(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]))[self.face]
        skin = sample(y[self.snapshot.lf],self.receiver,self.bary)
        smooth = unit(sample(unit(ln.astype(float)),self.receiver,self.bary))
        return dict(x=world,n=normals,f=face,low=skin,normal=smooth)


def measure(a,b,areas):
    values = dict(positionMm=np.linalg.norm(a["x"]-b["x"],axis=1)*1000,
                  normalDeg=angle(a["n"],b["n"]),triangleDeg=angle(a["f"],b["f"]))
    return {k:{name:stats(v[mask]) for name,v in values.items()} for k,mask in areas.items()}

def compare(a,b):
    pattern = Pattern(True)
    first,second = [Snapshot(path,pattern) for path in (a,b)]
    for field in ("lf","low","uv_ids","uv"):
        assert np.array_equal(getattr(first,field),getattr(second,field)),field
    probes = stencil(9).mean(axis=1)
    one,two = [Surface(item,probes) for item in (first,second)]
    def region(test):
        return sample(np.array([float(test(s,v)) for s,v,i in pattern.tags])[first.lf,None],
                      one.receiver,one.bary).ravel()>=.5
    areas = dict(globalCloth=np.ones(len(one.face),bool),
                 elbow=region(lambda s,v:s==1 and abs(v-ELBOW)<=9),
                 cuff=region(lambda s,v:s==1 and v>=55),
                 left=region(lambda s,v:s==1),hem=region(lambda s,v:s==0 and v<=2))
    pairs = []
    for t in first.meta["frames"]:
        if t in second.meta["frames"]:
            pairs.append((t,t))
    final = first.meta["frames"][-1],second.meta["frames"][-1]
    if final not in pairs:
        pairs.append(final)
    reports = []
    for t,u in pairs:
        x,y = one.at(t),two.at(u)
        assert np.max(np.abs(x["low"]-y["low"]))<1e-7
        assert angle(x["normal"],y["normal"]).max()<.01
        values = measure(x,y,areas)
        if t==u==0:
            assert values["globalCloth"]["positionMm"]["max"]<.001
        reports.append(dict(frameA=t,frameB=u,between=values,secondVsSkin={
            k:dict(positionMm=stats(np.linalg.norm(y["x"][idx]-y["low"][idx],axis=1)*1000),
                   normalDeg=stats(angle(y["n"][idx],y["normal"][idx]))) for k,idx in areas.items()}))
        print(t,u,"P95 mm, smooth and face degrees",*[k+str([round(v["p95"],3) for v in values[k].values()])
                                                        for k in ("globalCloth","elbow","hem")],flush=True)
    output = dict(samples={k:int(v.sum()) for k,v in areas.items()},a=first.folder.name,b=second.folder.name,
                  reports=reports)
    target = b.with_name("normals-"+uuid4().hex[:8]+".json")
    with target.open("x",encoding="utf-8") as file:
        json.dump(output,file,indent=2,allow_nan=False)
    print(target)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("a",type=Path)
    p.add_argument("b",type=Path)
    compare(**vars(p.parse_args()))
