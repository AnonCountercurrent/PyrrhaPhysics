"""Reconstruct the training knots and exercise the kinematic driver in isolation."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import time
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from sleeve_blend import Corrector, Driver, MAX_ANGLES, FADE
from sleeve_kinematics import Rig, SAMPLES, checked, distances, transform
from sleeve_training import Training, names, compatible, asset
from sleeve_catalog import require


def refuses(test):
    try:
        test()
    except ValueError:
        return
    raise AssertionError("Unexpectedly admitted malformed test input")


def errors(bank, rig_doc, driver):
    for k,bad in (("space","local"),("angleUnit","radians"),("parents",[-1]*8),
                  ("plugs",rig_doc["plugs"][::-1]),("joints",rig_doc["joints"][::-1])):
        refuses(lambda:Rig(dict(rig_doc,**{k:bad})))
    wrong = deepcopy(rig_doc)
    wrong["samples"]["Neutral"]["worldCm"][1][0] *= 1.05
    refuses(lambda:Rig(wrong))
    wrong = deepcopy(rig_doc)
    wrong["low"]["faces"][:3] = wrong["low"]["faces"][:3][::-1]
    refuses(lambda:Rig(wrong))
    wrong = deepcopy(rig_doc)
    wrong["samples"]["Neutral"]["low"][:2] = wrong["samples"]["Neutral"]["low"][:2][::-1]
    refuses(lambda:Rig(wrong))
    f = asset(bank.project,bank.file)
    refuses(lambda:checked(f,"f"*64))
    doc = json.loads(checked(f,bank.key))
    alternate = dict(doc["poses"],Return90=doc["poses"]["Neutral"])
    refuses(lambda:names(dict(doc,poses=alternate),True))
    refuses(lambda:names(dict(doc,complete=not doc["complete"]),True))
    if not bank.complete:
        refuses(lambda:names(doc,False))
    catalog = json.loads(checked(asset(bank.project,doc["catalog"]),doc["catalogSha256"]))
    for change in (dict(angles=[0,1,2]),dict(job="a"*32),dict(pose="Flex22")):
        refuses(lambda:compatible(dict(doc["poses"]["Neutral"],**change),"Neutral",catalog))
    refuses(lambda:Driver(bank.names[::-1]))
    for v in [(0,0),(181,0,0),(float("nan"),0,1),[0,0,np.inf]]:
        refuses(lambda:driver.blend(v))
    refuses(lambda:driver.blend([0,0,0],[[1,1,1]]))


def run(bank, stamp, rig, proof, partial=False):
    spec = json.loads(checked(rig,proof))
    data = Training(bank,stamp,Rig(spec),partial)
    start = time.perf_counter()
    model = Corrector(data)
    errors(data,spec,model.driver)
    rigid = Rotation.from_euler("xyz",[57,121,-76],degrees=True).as_matrix()
    offset = np.array([3.,-2.,-1.])
    samples = {}
    for i,name in enumerate(data.names):
        value = SAMPLES[name]
        skin,r,_ = data.rig.at(value)
        a,blend = model.apply(value,skin,r)
        b,_ = model.apply(value,skin,r,False)
        c,_ = model.apply(value,transform(rigid,skin)+offset,rigid@r)
        diff = float(distances(a,data.captured[name]).max())
        error = float(distances(transform(rigid,a)+offset,c).max())
        require(diff<.001 and error<1.e-9 and np.array_equal(a,b) and not blend.outside
                and np.array_equal(blend.factors,np.eye(len(data.names))[i][None,:]+
                                   np.zeros_like(blend.factors)),"Training knot failed")
        samples[name] = dict(**data.proof[name],reproductionMm=diff,rigidMm=error)
        print(name,*(round(v,8) for v in samples[name].values()))
    jumps = []
    for axis,table in enumerate(model.driver.knots):
        for value in [-FADE[axis],*(t for t,i in table),MAX_ANGLES[axis]+FADE[axis]]:
            for other in [np.zeros(3),np.array([51.,17.,9.])]:
                u,v = other.copy(),other.copy()
                u[axis],v[axis] = value-1.e-6,value+1.e-6
                a,_ = model.residual(u)
                b,_ = model.residual(v)
                jumps.append(float(distances(a,b).max()))
        v = np.zeros(3)
        v[axis] = MAX_ANGLES[axis]+.5*FADE[axis]
        _,b = model.residual(v)
        require(b.outside==(axis,) and b.support==.5,"Incorrect support detection")
        v[axis] += FADE[axis]
        residual,b = model.residual(v)
        require(b.support==0. and np.array_equal(residual,model.neutral),"Not neutral off support")
    peak = max(jumps)
    require(peak<.0001,"Discontinuous contribution")
    u = (39.,17.,13.)
    d0 = distances(model.residual(u,False)[0],model.residual(u)[0])
    require(d0.max()>1.e-5,"Local control did not affect combined pose")
    sample = np.linspace([0.,0.,0.],MAX_ANGLES,101)
    then = time.perf_counter()
    previous = None
    motions = []
    for value in sample:
        x,skin,body,b = model.at(value)
        require(not b.outside and np.isfinite(x).all() and np.max(abs(b.factors.sum(axis=1)-1.))<1.e-12,
                "Invalid pose at sweep")
        if previous is not None:
            motions.append(float(distances(x,previous).max()))
        previous=x
    seconds = time.perf_counter()-then
    size = model.delta.nbytes+model.neutral.nbytes+model.regions.nbytes
    result = dict(version=1, bank=data.file,bankSha256=stamp,complete=data.complete,
                  controls=list(data.names),rig=rig.resolve().relative_to(data.project).as_posix(),
                  rigSha256=proof,rigTests=data.rig.errors,samples=samples,driverBytes=size,
                  outsideFadeDeg=FADE.tolist(),sweepCount=len(sample),maxKnotJumpMm=peak,
                  maxStepMm=max(motions),combinationDifferenceMm=float(d0.max()),
                  elapsed=time.perf_counter()-start,evalSeconds=seconds)
    folder = data.project/"data"/("sleeve-drive-"+uuid4().hex[:8])
    folder.mkdir()
    raw = json.dumps(result,indent=2,allow_nan=False).encode("utf-8")
    with (folder/"study.json").open("xb") as f:
        f.write(raw)
    print(size,"bytes",round(seconds,4),"s",round(peak,8),"mm",round(max(motions),5),"mm step")
    print(folder.name,sha256(raw).hexdigest(),data.complete)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bank",type=Path)
    parser.add_argument("stamp")
    parser.add_argument("rig",type=Path)
    parser.add_argument("proof")
    parser.add_argument("--partial",action="store_true")
    run(**vars(parser.parse_args()))
