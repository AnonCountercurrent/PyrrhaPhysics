"""Compare restricted fits on the same material probes, including infeasible raw goals."""
from argparse import ArgumentParser
from hashlib import sha256
import csv
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from scipy.spatial import cKDTree

from sleeve_bank import masks, errors
from sleeve_fit import observations, normals, data
from sleeve_normals import Snapshot, load
from sleeve_drape import distances
from sleeve_verify import distance, self_distance
from sleeve_catalog import require, SAMPLES
from wrap_display import pair_distances


def proximity(first,second,faces=None,radius=.00105):
    # Enumerate every triangle pair within radius, using centre bounds only
    # for pruning. The final check includes VF, EE and edge-face crossings.
    def bounds(tri):
        center = tri.mean(axis=1)
        return center,np.linalg.norm(tri-center[:,None,:],axis=-1).max(axis=1)
    a,ra = bounds(first)
    b,rb = bounds(second)
    pairs = cKDTree(a).sparse_distance_matrix(cKDTree(b),ra.max()+rb.max()+radius,
                                              output_type="coo_matrix")
    i,j = pairs.row,pairs.col
    valid = (pairs.data<=ra[i]+rb[j]+radius)
    if faces is not None:
        valid &= i<j
    i,j = i[valid],j[valid]
    if faces is not None:
        disjoint = (faces[i,:,None]!=faces[j,None,:]).all(axis=(1,2))
        i,j = i[disjoint],j[disjoint]
    al,ah = first[i].min(axis=1),first[i].max(axis=1)
    bl,bh = second[j].min(axis=1),second[j].max(axis=1)
    delta = np.maximum(0,np.maximum(al-bh,bl-ah))
    keep = np.linalg.norm(delta,axis=1)<=radius
    i,j = i[keep],j[keep]
    mm = pair_distances(first,second,i,j)*1000
    near = mm<=radius*1000
    return dict(hits=int((mm<1.e-6).sum()),short=int((mm<1.).sum()),near=int(near.sum()),
                pairs=[[int(x),int(y)] for x,y in zip(i[near],j[near])])


class Trial:
    def __init__(self,path):
        name = load(path)["pose"]
        require(name in SAMPLES,"Never compare with a holdout here")
        pattern,mesh,_,_,body,bf,_,_ = data(path.parents[1],name)
        self.pose = name
        self.source = Snapshot(path,pattern)
        self.frame, = self.source.meta["frames"]
        self.body = body[bf].astype(float)
        x,_,low,*_ = self.source.at(self.frame)
        self.skin = low.astype("<f4").astype(float)
        self.high = x.astype("<f4").astype(float)
        self.rest = self.source.low.astype(float)
        self.faces = self.source.lf
        self.obs,self.weights,_ = observations(pattern,mesh,self.source.high.astype(float))
        self.groups = masks(pattern,mesh,self.source,self.obs)
        faces = self.faces
        self.edges = np.unique(np.sort(np.stack([faces.ravel(),np.roll(faces,1,axis=1).ravel()],axis=1),
                                       axis=1),axis=0)
        self.n = normals(self.skin,faces)
        self.n0 = normals(self.rest,faces)
        self.threshold = np.maximum(.20,np.minimum(.90,.21*np.linalg.norm(self.n0,axis=1)
                                                /np.linalg.norm(self.n,axis=1)))
        orig = self.length(self.skin)
        ref = self.length(self.rest)
        self.minimum = np.maximum(.45*np.minimum(orig,ref),.995*np.minimum(.40*ref,orig))
        self.maximum = np.maximum(1.2*ref,1.01*orig)

    def length(self,x):
        a,b = self.edges.T
        return np.linalg.norm(x[a]-x[b],axis=1)

    def examine(self,x,selected):
        faces = self.faces
        tri = x[faces]
        body = proximity(tri,self.body)
        cloth = proximity(tri,tri,faces)
        def active(pairs,both):
            indices = np.asarray(pairs.pop("pairs"),dtype=int).reshape(-1,2)
            ids = indices.ravel() if both else indices[:,0]
            return int(np.isin(faces[ids],selected).any(axis=1).sum())
        adj_body,adj_self = active(body,False),active(cloth,True)
        n = normals(x,faces)
        projected = np.sum(self.n*n,axis=1)/np.sum(self.n*self.n,axis=1)
        gap = projected-self.threshold
        lengths = self.length(x)
        edge = np.minimum(lengths-self.minimum,self.maximum-lengths)
        adjacent = np.isin(faces,selected).any(axis=1)
        nearby = np.isin(self.edges,selected).any(axis=1)
        err = distances(self.obs@x,self.high)
        movement = distances(self.skin,x)
        return dict(regions={k:errors(err,ids) for k,ids in self.groups.items()},
                    rmsMm=float(np.sqrt(np.average(err*err,weights=self.weights))),
                    movementMm=float(movement.max()),atBudget=int((movement>=119.88).sum()),
                    belowArea=int((gap<0).sum()),nearArea=int((gap<=.015).sum()),
                    reversal=int((projected<=0).sum()),minProjected=float(projected.min()),
                    minBindArea=float((np.linalg.norm(n,axis=1)/np.linalg.norm(self.n0,axis=1)).min()),
                    wrongEdges=int((edge<0).sum()),nearEdges=int((edge<=.00002).sum()),
                    adjBodyPairs=adj_body,adjSelfFaces=adj_self,adjMinAreaRoom=float(gap[adjacent].min()),
                    adjMinEdgeRoomMm=float(edge[nearby].min()*1000),body=body,cloth=cloth,
                    bodyMm=distance(tri,self.body)[0]*1000,selfMm=self_distance(x,faces)[0]*1000)


def run(path,dirs):
    trial = Trial(path)
    records = []
    def read(folder):
        raw = (folder/"samples.bin").read_bytes()
        pair = np.frombuffer(raw,dtype="<f4").reshape(2,-1,3)
        return pair.astype(float)
    raw,base = read(dirs[0])
    diff = distances(trial.obs@base,trial.high)
    worst = diff.argmax()
    selected = trial.obs[worst].indices.tolist()
    cases = [("skin",trial.skin),("linear",raw)]
    for folder in dirs:
        goal,x = read(folder)
        require(np.array_equal(goal,raw),"Different unconstrained goal")
        cases.append((folder.name,x))
    for index,(name,x) in enumerate(cases):
        item = trial.examine(x,selected)
        item.update(name=name,sha256=sha256(x.astype("<f4")).hexdigest(),
                    toTargetMm=distances(x[selected],raw[selected]).tolist())
        if index>=2:
            folder = dirs[index-2]
            with (folder/"stats.csv").open(encoding="utf-8-sig",newline="") as stream:
                row, = csv.DictReader(stream)
            values = {k:float(v) for k,v in row.items()}
            item["native"] = values
            require(abs(values["self"]*1000-item["selfMm"])<1.e-6 and
                    abs(values["body"]*1000-item["bodyMm"])<1.e-6 and
                    abs(values["rms"]*1000-item["rmsMm"])<1.e-6,"Independent measurement mismatch")
            require(not item["wrongEdges"] and not item["belowArea"] and
                    not item["body"]["short"] and not item["cloth"]["short"]
                    and item["movementMm"]<=120,"Infeasible trial")
        records.append(item)
        print(trial.pose,name,"body/self/area/edge violations",item["body"]["short"],item["cloth"]["short"],
              item["belowArea"],item["wrongEdges"],"RMS",round(item["rmsMm"],4),
              "P95 whole/shoulder/elbow",*[round(item["regions"][k]["p95"],4)
                  for k in ("whole","shoulder","elbow")],"max",round(item["regions"]["whole"]["max"],4),
              "near limiting pairs & area",item["adjBodyPairs"],item["adjSelfFaces"],
              round(item["adjMinAreaRoom"],4),"edge",round(item["adjMinEdgeRoomMm"],4),flush=True)
    output = path.with_name("guard-"+uuid4().hex[:8]+".json")
    with output.open("x",encoding="utf-8") as f:
        json.dump(dict(sample=path.name,snapshot=trial.source.folder.name,frame=trial.frame,
                       baselineWorst=int(worst),anchors=selected,cases=records),f,indent=2,allow_nan=False)
    print(output.name)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("path",type=Path)
    parser.add_argument("dirs",type=Path,nargs="+")
    run(**vars(parser.parse_args()))
