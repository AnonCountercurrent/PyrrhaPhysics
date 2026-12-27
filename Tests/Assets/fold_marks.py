"""Material sections fixed before measuring any simulated displacement.

Positions in mm. Sections are vertical cuts of the F0 *front* in world XY.
Once resolved, each sample keeps the same triangle and barycentric weights.
"""
import json
from pathlib import Path
import numpy as np


# Name, projected X, end heights. Endpoints straddle a single designed fold.
SECTIONS = [
    ("R_cuff_1",-233,1136.25,1147.75),("R_cuff_2",-233,1147.75,1165),
    ("R_cuff_3",-233,1165,1192.5),("R_elbow",-233,1207.25,1223.5),
    ("L_cuff_1",235,1126.75,1143.75),("L_cuff_2",235,1143.75,1160.5),
    ("L_cuff_3",235,1160.5,1186.5),("L_elbow",235,1186.5,1203.5),
    ("L_axilla_1",198,1372.5,1391),("L_axilla_2",198,1391,1410.75),
    ("R_axilla_1",-187,1379.25,1393.25),("R_axilla_2",-187,1393.25,1410),
    ("R_waist",-77,1099.75,1128.5),("R_oblique",-77,1170.75,1193.75),
    ("R_abdomen",-77,1227,1249.25),("R_rib",-77,1292,1316.75),
    ("R_chest",-77,1361,1387.5),("L_chest",85,1352.25,1370.75),
    ("L_rib",85,1287,1304.5),("L_abdomen",85,1231.5,1255),
    ("L_oblique",85,1205.25,1231.5),("L_waist",85,1099,1121)
]


def front_section(xyz,faces,x,y0,y1):
    q = xyz[faces]
    mask = (q[:,:,0].min(1)<=x)&(q[:,:,0].max(1)>=x)
    mask &= (q[:,:,1].min(1)<=y1)&(q[:,:,1].max(1)>=y0)
    ids = np.flatnonzero(mask)
    a,b,c = np.moveaxis(q[ids],1,0)
    u,v = b-a,c-a
    def det(p,q):
        return p[...,0]*q[...,1]-p[...,1]*q[...,0]
    total = det(u,v)
    front = total>1.e-9
    ids,a,u,v,total = [p[front] for p in (ids,a,u,v,total)]
    y = np.linspace(y0,y1,161)
    xy = np.column_stack((np.full_like(y,x),y))
    d = xy[:,None]-a[None,:,:2]
    r,s = det(d,v)/total,det(u,d)/total
    z = a[:,2]+r*u[:,2]+s*v[:,2]
    z[np.minimum(np.minimum(r,s),1-r-s)<-1e-7] = -np.inf
    at = z.argmax(axis=1)
    i = np.arange(len(y))
    if not np.all(np.isfinite(z[i,at])):
        raise ValueError("A section fell outside the front panel")
    w = np.stack([1-r-s,r,s],axis=2)
    return ids[at],w[i,at]


def heights(path):
    chord = path[:,-1]-path[:,0]
    unit = chord/np.linalg.norm(chord,axis=1,keepdims=True)
    cross = np.cross(unit[:,None],path-path[:,:1])
    return np.linalg.norm(cross,axis=2)


class Marks:
    def __init__(self,xyz,faces):
        self.names = [row[0] for row in SECTIONS]
        face,weight = zip(*(front_section(xyz,faces,*row[1:]) for row in SECTIONS))
        self.face = np.stack(face)
        self.vertices = faces[self.face]
        self.weight = np.stack(weight)
        self.rest = self.section(xyz)
        height = heights(self.rest)
        self.peak = height.argmax(axis=1)
        self.ids = np.arange(len(self.names))
        self.h0 = height[self.ids,self.peak]
        self.crest = self.rest[self.ids,self.peak]
        if self.h0.min()<.2:
            raise ValueError("A material section missed its ridge")

    def section(self,xyz):
        return np.einsum("ijk,ijkl->ijl",self.weight,xyz[self.vertices])

    def measure(self,xyz):
        path = self.section(xyz)
        h = heights(path)
        current = h[self.ids,self.peak]
        travel = np.linalg.norm(path[self.ids,self.peak]-self.crest,axis=1)
        strongest = h.argmax(axis=1)
        shift = np.linalg.norm(self.rest[self.ids,strongest]-self.crest,axis=1)
        return current,current/self.h0,travel,shift

    def save(self,path):
        path = Path(path)
        np.savez_compressed(path/"sections.npz",faces=self.face,weights=self.weight,
                            vertices=self.vertices,rest=self.rest,crest=self.peak)
        marks = {}
        for i,(name,x,y0,y1) in enumerate(SECTIONS):
            marks[name] = dict(x=x,low=y0,high=y1,vertexIds=self.vertices[i,self.peak[i]].tolist(),
                               weights=self.weight[i,self.peak[i]].tolist(),peak=self.crest[i].tolist(),
                               initialHeight=float(self.h0[i]))
        (path/"sections.json").write_text(json.dumps(marks,indent=2),encoding="utf-8")
