"""Check local arc degeneracies, sample reconstruction and resource use."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from sleeve_arc import ArcCorrector,Cylinders
from sleeve_sweep import model_from
from sleeve_blend import SAMPLES,MAX_ANGLES,FADE
from sleeve_kinematics import transform, distances
from sleeve_catalog import require


def fixtures():
    # The first pair covers a known quarter-circle, the second touches
    # the cylinder axis and the last goes through an ambiguous half-turn.
    x = np.array([[[1.,0.,0.],[0.,1.,1.]],[[0.,0.,0.],[1.,0.,0.]],
                  [[1.,0.,0.],[-1.,0.,0.]]])
    k = np.tile([0.,0.,1.],(3,1))
    y = x.mean(axis=1)
    cyl = Cylinders(x,np.zeros_like(k),k,np.ones(3))
    out = y.copy()
    cyl.add(out,np.full((3,2),.5))
    require(np.allclose(out[0],[.5**.5,.5**.5,.5]) and np.array_equal(out[1:],y[1:]) and
            cyl.info["fallback"]==2,"Arc or degeneracy test failed")
    try:
        Cylinders(x,k,np.zeros_like(k),np.ones(3))
    except ValueError:
        return
    raise AssertionError("Missing axis accepted")


def mixed(model):
    sampled = {}
    q = Rotation.from_euler("xz",[72,13],degrees=True).as_matrix()
    t = np.array([1.4,-.24,3.])
    for name in model.driver.names:
        pose = SAMPLES[name]
        y,mask = model.residual(pose)
        base,_ = model.residual(pose,False)
        require(np.array_equal(base,y) and not mask.outside,"Altered training sample")
    for pose in ([35,15,14],[35,1,0],[0,15,21],[119,28,32],[122,32,32],[-11,21,25]):
        x,r,_ = model.rig.at(pose)
        a,_ = model.apply(pose,x,r)
        b,_ = model.apply(pose,transform(q,x)+t,q@r)
        require(distances(b,transform(q,a)+t).max()<1.e-8,"Rigid transform changed residual")
    for j,table in enumerate(model.driver.knots):
        for v in [-FADE[j],*(value for value,i in table),MAX_ANGLES[j]+FADE[j]]:
            pose = np.array([35.,15.,22.])
            pose[j] = v-1.e-6
            a,_ = model.residual(pose)
            pose[j] = v+1.e-6
            b,_ = model.residual(pose)
            sampled[(j,v)] = float(distances(a,b).max())
    require(max(sampled.values())<.0001,"Unexpected jump at a knot")
    return max(sampled.values())


def solve(study,digest,partial=False):
    fixtures()
    project,data,base = model_from(study,digest,partial)
    result = {}
    probes = np.linspace([0.,32.,0.],MAX_ANGLES*[1,0,1],201)
    a,b = (data.rig.low.bind+data.local[k] for k in ("Neutral","Turn"))
    r,s,m = [np.linalg.norm(x[:,[0,2]],axis=1) for x in (a,b,.5*(a+b))]
    inward = 1000*(.5*(r+s)-m)
    tags = np.array(data.rig.low.pattern.tags)
    hem = (tags[:,0]==0)&(tags[:,1]<=2)
    loss = np.percentile(inward[hem],[0,50,100]).tolist()
    for key in ("linear","waist","torso","sleeve"):
        model = base if key=="linear" else ArcCorrector(data,key)
        jump = mixed(model)
        start = time.perf_counter()
        for pose in probes:
            model.residual(pose)
        usec = 1.e6*(time.perf_counter()-start)/len(probes)
        extra = sum(v.nbytes for c in getattr(model,"charts",[]) for v in vars(c).values()
                    if isinstance(v,np.ndarray))
        result[key]=dict(arcBytes=extra,usPerResidual=usec,knotDeltaMm=jump,
                         charts=[c.info for c in getattr(model,"charts",[])])
        print(key,extra,round(usec,2),round(jump,9))
    folder = project/"data"/("sleeve-arc-"+uuid4().hex[:8])
    folder.mkdir()
    raw = json.dumps(dict(version=1,study=digest,complete=data.complete,count=int(hem.sum()),
                          example16Mm=float(inward[16]),hemChordDeficitMm=loss,
                          methods=result),indent=2,allow_nan=False).encode()
    with (folder/"arc.json").open("xb") as f:
        f.write(raw)
    print("hem",hem.sum(),loss)
    print(folder.name,sha256(raw).hexdigest())


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("study",type=Path)
    p.add_argument("digest")
    p.add_argument("--partial",action="store_true")
    solve(**vars(p.parse_args()))
