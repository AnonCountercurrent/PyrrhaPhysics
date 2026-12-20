"""Independent kinematics for the eight rigid influences of the test shirt."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from sleeve_drape import Pattern, distances
from sleeve_angles import SAMPLES, DRIVERS
from sleeve_catalog import require

JOINTS = ["Pelvis","Spine"]+[side+"_"+bone for side in ("Left","Right")
                             for bone in ("Shoulder","Elbow","Wrist")]
PARENTS = [-1,0,1,2,3,1,5,6]
# (influence, local axis, sign) ordered as the anatomical input triplet.
AXES = [(3,"y",-1.),(2,"z",1.),(1,"y",1.)]
PROBES = dict(Diagonal=(39.,17.,13.),Deep=(110.,30.,29.),Boundary=(120.,32.,32.),
              Over=(131.,37.,35.),Negative=(-8.,-7.,-10.))


def checked(path, stamp):
    data = path.read_bytes()
    require(sha256(data).hexdigest()==stamp, "Changed "+path.name)
    return data


def numbers(rows, shape):
    a = np.asarray(rows,dtype=float)
    require(a.shape==shape and np.isfinite(a).all(),"Invalid numeric buffer")
    return a


def angles(value):
    return numbers(value,(3,))


def transform(r, x):
    return np.einsum("...ij,...j->...i",r,x)


def world(record):
    m = numbers(record["worldCm"],(8,16)).reshape(8,4,4).transpose(0,2,1).copy()
    m[:,:3,3] *= .01
    a = m[:,:3,:3]
    require(np.max(abs(m[:,3]-[0,0,0,1]))<1.e-10 and
            np.max(abs(a.transpose(0,2,1)@a-np.eye(3)))<1.e-9 and
            np.all(np.linalg.det(a)>0),"Only rigid joint transforms are supported")
    return m


def coupled(skin):
    q = Rotation.from_matrix(skin[:,:3,:3]).as_quat()
    t = skin[:,:3,3]
    dual = .5*np.c_[q[:,3:]*t + np.cross(t,q[:,:3]),-np.sum(t*q[:,:3],axis=1)]
    return q,dual


class Mesh:
    def __init__(self, spec, bind, garment):
        self.pattern = pattern = Pattern(garment)
        n = len(pattern.points)
        self.bind = numbers(bind,(n,3))
        self.faces = np.array(pattern.faces)
        self.weights = w = numbers(spec["weights"],(n,8))
        require(spec["skinMethod"]==1 and (w>=0).all() and np.max(abs(w.sum(axis=1)-1))<1.e-10
                and spec["spanCm"]==(15. if garment else 11.5),"Invalid skin")
        require(np.array_equal(self.faces.ravel(),spec["faces"]) and
                distances(self.bind,np.asarray(pattern.points)*.01).max()<.0005,"Different rest or indexing")
        self.reference = w.argmax(axis=1)

    def deform(self, pair):
        q,d = pair
        signs = np.where(q[self.reference]@q.T<0.,-1.,1.)
        w = self.weights*signs
        real,dual = w@q,w@d
        length = np.linalg.norm(real,axis=1,keepdims=True)
        require(np.all(length>1.e-6),"Ambiguous dual quaternion")
        real /= length
        dual /= length
        a,b = real[:,:3],dual[:,:3]
        t = 2*(real[:,3:]*b-dual[:,3:]*a+np.cross(a,b))
        r = Rotation.from_quat(real).as_matrix()
        return transform(r,self.bind)+t,r


class Rig:
    def __init__(self, meta):
        require(meta["version"]==1 and meta["plugs"]==list(DRIVERS) and meta["joints"]==JOINTS
                and meta["parents"]==PARENTS and meta["matrixFormat"]=="row-cm" and
                meta["space"]=="world-m" and meta["angleUnit"]=="degrees","Wrong skeleton or units")
        records = meta["samples"]
        neutral = records["Neutral"]
        self.bind = world(neutral)
        self.inverse = np.linalg.inv(self.bind)
        self.low = Mesh(meta["low"],neutral["low"],True)
        self.body = Mesh(meta["body"],neutral["body"],False)
        self.local = self.bind.copy()
        for i,p in enumerate(PARENTS):
            if p>=0:
                self.local[i] = self.inverse[p]@self.bind[i]
        expected = {**SAMPLES,**PROBES}
        require(set(records)==set(expected),"Unexpected rig checks")
        self.errors = {}
        for name,value in expected.items():
            ref = records[name]
            require(np.max(abs(angles(ref["angles"])-value))<1.e-9,"Incorrect joint channel")
            matrices = self.evaluate(value)
            delta = float(np.max(abs(matrices-world(ref))))
            require(delta<2.e-9,"Joint evaluation disagrees with Maya")
            low,_,body = self.at(value)
            a = float(distances(low,numbers(ref["low"],low.shape)).max())
            b = float(distances(body,numbers(ref["body"],body.shape)).max())
            require(max(a,b)<.001,"Skin differs at %s, %.6f / %.6f mm"%(name,a,b))
            self.errors[name]=dict(maxMatrix=delta,lowMm=a,bodyMm=b)

    def evaluate(self, pose):
        current = self.local.copy()
        for deg,(joint,axis,sign) in zip(angles(pose),AXES):
            rot = Rotation.from_euler(axis,sign*deg,degrees=True).as_matrix()
            current[joint,:3,:3] = current[joint,:3,:3]@rot
        for i,parent in enumerate(PARENTS):
            if parent>=0:
                current[i] = current[parent]@current[i]
        return current

    def at(self, pose):
        pair = coupled(self.evaluate(pose)@self.inverse)
        x,r = self.low.deform(pair)
        return x,r,self.body.deform(pair)[0]


def read(path, stamp):
    return Rig(json.loads(checked(path,stamp)))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("rig", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    rig = read(args.rig,args.digest)
    for k,v in rig.errors.items():
        print(k,*["%.4g"%x for x in v.values()])
