"""Compare resolved detail at identical material samples on graded or uniform garments."""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Maya"))
from hem_resolution import fields,Take,stats,angles,normals,norms


def quadrature(n):
    sample = []
    for u in range(n):
        for v in range(n-u):
            for s in (1,2) if u+v+1<n else (1,):
                x,y = 3*u+s,3*v+s
                sample.append([3*n-x-y,x,y])
    return np.asarray(sample)/(3*n)


def cells(face_ids,n):
    # Recover the parent and ordered corner barycentrics from the uniform
    # generator independently of the original per-vertex support records.
    grid = []
    for u in range(n):
        for v in range(n-u):
            b,c = (u+1,v),(u,v+1)
            grid.append([(u,v),b,c])
            if u+v+1<n:
                grid.append([b,(u+1,v+1),c])
    groups = face_ids.reshape(-1,n*n,3)
    original = groups[:,[0,-1,2*n-2],[0,1,2]]
    local = np.tile(np.asarray(grid)[None],(len(groups),1,1,1)).reshape(-1,3,2)
    return original,np.repeat(np.arange(len(groups)),n*n),local


def unit(n):
    mag = norms(n)
    assert mag.min()>1e-12
    return n/mag[:,None]


def smooth(points,faces):
    a,b,c = points[faces].transpose(1,0,2)
    n = np.cross(b-a,c-a)
    weights = np.repeat(n,3,axis=0)
    return unit(np.stack([np.bincount(faces.ravel(),weights[:,j],minlength=len(points))
                           for j in range(3)],axis=1))


class Surface:
    def __init__(self,project,demo,samples):
        root = project/"data"/demo
        self.meta = fields(root/"demo.json")
        assert self.meta["verified"] and self.meta["id"]==demo
        self.take = take = Take(project,self.meta,"lift")
        self.free = Take(project,self.meta,"rest")
        assert np.array_equal(self.free.faces,take.faces)
        mapping = fields(root/"mapping.json")
        n = self.meta["segments"]
        assert n==mapping["segments"]
        faces = self.faces = take.faces
        if "cells" in mapping:
            base = np.array(mapping["base"])
            table = np.array(mapping["cells"])
            parent,uv = table[:,0],table[:,1:].reshape(-1,3,2)
        else:
            base,parent,uv = cells(faces,n)
        self.base = base
        self.count = self.meta["base_vertices"]
        assert base.max()+1==self.count and base.min()==0
        integer = np.concatenate((n-uv.sum(2,keepdims=True),uv),axis=2)
        assert integer.min()>=0 and integer.shape==(len(faces),3,3)
        assert set(parent)==set(range(len(base))) and (np.diff(parent)>=0).all()
        det = np.linalg.det(integer)/n
        assert det.min()>0 and np.allclose(np.bincount(parent,det),n*n,rtol=0,atol=1e-7)
        rest = take.samples[0].astype(float)
        expected = np.einsum("nki,nij->nkj",integer/n,rest[base[parent]])
        assert norms((expected-rest[faces]).reshape(-1,3)).max()<=5e-7
        support = np.asarray(mapping["parent"])
        expected = np.einsum("nk,nkj->nj",support[:,1:]/n,rest[base[support[:,0]]])
        assert norms(expected-rest).max()<=5e-7
        self.parent = np.repeat(np.arange(len(base)),len(samples))
        weights = []
        indices = []
        recipes = {}
        start = 0
        for count in np.bincount(parent):
            patch = integer[start:start+count]
            key = patch.tobytes()
            if key not in recipes:
                local = np.einsum("ij,kjl->ikl",samples,np.linalg.inv(patch/n))
                mins = local.min(2)
                where = mins.argmax(1)
                best = mins[np.arange(len(samples)),where]
                assert np.min(best)>-1e-8 and np.max(np.sum(mins>1e-8,axis=1))<=1
                recipes[key] = where,local[np.arange(len(samples)),where]
            idx,w = recipes[key]
            indices.append(start+idx)
            weights.append(w)
            start += count
        self.tri = np.concatenate(indices)
        self.vertices = faces[self.tri]
        self.w = np.concatenate(weights)
        self.samples = samples
        self.origin = self.at_vertices(rest)
        assert norms(self.origin-self.at_base(rest)).max()<5e-7
        a,b,c = rest[base].transpose(1,0,2)
        self.area = np.repeat(norms(np.cross(b-a,c-a))/2/len(samples),len(samples))
        self.grip = self.channel(self.meta["grip"])
        self.follow = self.channel("follow")

    def channel(self,uid):
        root = self.take.root/"input"
        index = np.fromfile(root/"driveVertices.bin",dtype="<u4")
        weight = np.fromfile(root/"driveWeights.bin",dtype="<f4")
        start = 0
        for entry in self.take.spec["physics"]["drives"]:
            stop = start+entry["pointCount"]
            if entry["id"]==uid:
                values = np.zeros(self.meta["vertices"])
                values[index[start:stop]] = weight[start:stop]
                return np.einsum("ni,ni->n",self.w,values[self.vertices])
            start = stop
        raise ValueError("Missing drive")

    def at_vertices(self,values):
        return np.einsum("ni,nij->nj",self.w,values[self.vertices])

    def at_base(self,values):
        m = np.einsum("ij,kjl->kil",self.samples,values[self.base])
        return m.reshape(-1,3)

    def read(self,t,mode):
        source = self.take if mode=="lift" else self.free
        p = source.poses[t].astype(float)
        x = self.at_vertices(p)
        residual = x-self.at_base(p)
        n = normals(p,self.faces)[self.tri]
        normal = unit(self.at_vertices(smooth(p,self.faces)))
        detail = angles(n,normals(p,self.base)[self.parent])
        return x,residual,n,normal,detail,p[:self.count]


def compare(a,b):
    assert np.array_equal(a.base,b.base)
    assert np.allclose(a.area,b.area,rtol=0,atol=1e-11)
    assert np.array_equal(a.take.samples[:,:a.count],b.take.samples[:,:b.count])
    for k in ("material","gravityY","selfContact","solver"):
        assert a.take.spec["physics"][k]==b.take.spec["physics"][k]
    aa,bb = a.meta,b.meta
    assert all(aa[k]==bb[k] for k in ("start","end","fps","hem","count","spacing_cm"))
    grip = np.maximum(a.grip,b.grip)>0
    result = dict(a=aa["id"],b=bb["id"],sampleCount=len(a.area),baseAreaCm2=float(a.area.sum()*10000),
                  weightIntegralCm2=[float(10000*np.dot(x.area,x.grip)) for x in (a,b)],
                  gripDifference=stats(abs(a.grip[grip]-b.grip[grip])),
                  gripAreaCm2=[float(10000*x.area[x.grip>0].sum()) for x in (a,b)],
                  followMax=float(abs(a.follow-b.follow).max()))
    assert result["followMax"]<1e-6
    for mode,frames in (("rest",[0,20,60,120]),("lift",[0,20,25,40,55,60,80,85,87,90,96,120])):
        rows = result[mode] = {}
        for t in frames:
            left = a.read(t,mode)
            right = b.read(t,mode)
            source = a.at_vertices(a.take.samples[t].astype(float))-b.at_vertices(b.take.samples[t].astype(float))
            diff = (left[0]-right[0])*1000
            flat = angles(left[2],right[2])
            smooth_change = angles(left[3],right[3])
            row = dict(inputMm=stats(norms(source)*1000),
                       anchorsMm=stats(norms(left[5]-right[5])*1000),
                       pointsMm=stats(norms(diff)),gripMm=stats(norms(diff[grip])),
                       flatDegrees=stats(flat),areaSmoothDegrees=stats(smooth_change),
                       insideBaseMm=[stats(norms(v[1])*1000) for v in (left,right)],
                       insideBaseDegrees=[stats(v[4]) for v in (left,right)],
                       detailDiffMm=stats(norms(left[1]-right[1])*1000),
                       above90=int((flat>90).sum()))
            if not t:
                assert row["pointsMm"]["maximum"]<0.001 and row["flatDegrees"]["maximum"]<0.05
            rows[t] = row
            print(mode,t,"P95  dist {:6.3f} mm  angle {:6.2f}  within (mm) {:6.3f} / {:6.3f}".format(
                row["pointsMm"]["p95"],row["flatDegrees"]["p95"],*[x["p95"] for x in row["insideBaseMm"]]))
    return result


def run(project,demos):
    samples = quadrature(12)
    assert len(samples)==144 and len(demos)>=2
    root = project/"data"/("Density_"+uuid4().hex[:12])
    root.mkdir()
    print(root,flush=True)
    previous = None
    for demo in demos:
        current = Surface(project,demo,samples)
        if previous:
            result = compare(previous,current)
            path = root/(result["a"]+"-"+result["b"]+".json")
            with path.open("x",encoding="utf-8") as stream:
                json.dump(result,stream,allow_nan=False,indent=2)
        previous = current


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",type=Path)
    parser.add_argument("demos",nargs="+")
    opts = parser.parse_args()
    run(opts.project.resolve(),opts.demos)
