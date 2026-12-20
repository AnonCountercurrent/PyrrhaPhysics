"""Measure real texture residuals, keeping encoding separate from prediction."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

import rotation_fixture
from pose_decode import angle,recover,stats
from sleeve_catalog import require,SAMPLES
from sleeve_decode import axes,interpolate,summarize
from sleeve_fields import Field,validate
from sleeve_rotation import unit,logarithm,rotate,compress,expand,decode,combine,length
from sleeve_sweep import model_from
from pose_rgb import unpack_rgb
from sleeve_training import compatible,asset


def measure(field,index):
    t0 = perf_counter()
    s = field.views[index]
    t, = s.meta["frames"]
    source = axes(s,t)
    sample = field.names[index]
    methods = ("skin","neutral","rgb16","axis32","rg16","rg8")
    records = {k:np.empty(field.count) for k in methods+("rotation","error16","extension")}
    masks = {}
    seen = 0
    poles = back = 0
    risks = []
    for y,x,lo,b,hi,a in field.chunks():
        n,basis,mm = interpolate(source,lo,b,hi,a)
        origin = decode(field.images[0][y,x],field.green)
        direction = decode(field.images[index][y,x],field.green)
        # Every knot must select its full response for every local mask.
        weights = field.model.driver.blend(SAMPLES[sample],field.regions(lo,b))
        require(not weights.outside and np.all(weights.factors[:,index]==1.) and
                np.count_nonzero(weights.factors)==len(lo),"Different endpoint factors")
        truth = unit(np.einsum("ij,ijk->ik",n,np.linalg.inv(basis)))
        exact = np.rint(np.clip(.5*truth+.5,0.,1.)*65535).astype(np.int32)
        if field.green:
            exact[:,1] = 65535-exact[:,1]
        require(abs(exact-field.images[index][y,x].astype(np.int32)).max()<=1,
                "Direction disagrees with high sample")
        delta,ambiguous = logarithm(origin,direction)
        if index==0:
            require(not np.any(delta),"Neutral residual")
        precise = rotate(delta.astype("<f4"),origin)
        p16 = rotate(expand(compress(delta,origin,16),origin),origin)
        p8 = rotate(expand(compress(delta,origin,8),origin),origin)
        active = slice(seen,seen+len(x))
        for k,v in zip(methods,(None,origin,direction,precise,p16,p8)):
            world = basis[:,2] if v is None else recover(v,basis)
            records[k][active] = angle(world,n)
        records["rotation"][active] = np.rad2deg(length(delta))
        records["error16"][active] = angle(p16,direction)
        records["extension"][active] = mm
        poles += int(ambiguous.sum())
        back += int((truth[:,2]<=0).sum())
        for i in np.flatnonzero(records["rotation"][active]>170.):
            risks.append(dict(x=int(x[i]),y=int(y[i]),face=int(lo[i]),
                              degrees=float(records["rotation"][seen+i]),ambiguous=bool(ambiguous[i])))
        for k,values in field.masks(lo,b).items():
            if k not in masks:
                masks[k]=np.empty(field.count,bool)
            masks[k][active] = values
        seen+=len(x)
    require(seen==field.count and records["rgb16"].max()<.01 and
            records["error16"].max()<.004,"Reconstruction or coverage failure")
    areas = {}
    for key,mask in masks.items():
        area = {m:summarize(records[m][mask]) for m in methods}
        area.update(count=int(mask.sum()),rotationDeg=stats(records["rotation"][mask]),
                    positionMm=stats(records["extension"][mask]))
        areas[key]=area
    item=dict(frame=t,regions=areas,ambiguous=poles,negativeOrZeroZ=back,
              nearAntipode=int((records["rotation"]>170).sum()),
              nearPixels=risks,angle16=stats(records["error16"]),elapsed=perf_counter()-t0)
    w = areas["whole"]
    print(sample,back,poles,item["nearAntipode"],*(round(w[m]["p95"],6) for m in methods),
          round(w["rg16"]["max"],6),round(item["elapsed"],2),flush=True)
    return item



def sweep(field):
    step = 71
    y,x = np.unravel_index(np.flatnonzero(field.valid)[::step],field.valid.shape)
    regions = np.concatenate([field.regions(lo,b) for _,_,lo,b,_,_ in field.chunks()])[::step]
    directions,logs,poles = field.relative(y,x)
    base = directions[:,0]
    driver = field.model.driver

    def evaluate(v):
        blend = driver.blend(v,regions)
        return combine(base,directions,logs,blend.factors)

    for j,name in enumerate(field.names):
        actual,linear,_,_ = evaluate(SAMPLES[name])
        require(angle(actual,directions[:,j]).max()<1.e-7 and
                angle(linear,directions[:,j]).max()<1.e-7,"Knot mismatch")
    for value in ([135.,21.,12.],[52.,42.,5.],[-20.,9.,9.],[17.,0.,-10.]):
        require(angle(base,evaluate(value)[0]).max()<1.e-9,"Range fallback mismatch")
    jumps = []
    for axis,knots in enumerate(driver.knots):
        for k in [x[0] for x in knots]:
            center = np.array([30.,12.,14.])
            center[axis] = k
            offset = np.eye(3)[axis]*1.e-6
            jumps.append(float(angle(evaluate(center-offset)[0],evaluate(center+offset)[0]).max()))
    require(max(jumps)<.0001,"Discontinuous driver")

    def path(values):
        changes,distances,linear_changes = [],[],[]
        cancelled = long = 0
        prev = prev_linear = None
        for v in values:
            output,linear,delta,zero = evaluate(v)
            long += int(np.sum(length(delta)>np.pi))
            cancelled += int(zero.sum())
            distances.append(angle(output,linear))
            if prev is not None:
                changes.append(angle(output,prev))
                linear_changes.append(angle(linear,prev_linear))
            prev,prev_linear = output,linear
        return dict(count=len(values),cancelled=cancelled,overPi=long,
                    differenceDeg=stats(np.concatenate(distances)),
                    stepDeg=stats(np.concatenate(changes)),
                    linearStepDeg=stats(np.concatenate(linear_changes)))

    return dict(stride=step,points=len(y),poles=int(poles.sum()),boundaryDeg=max(jumps),
                flex=path(np.linspace([0.,0.,0.],[120.,0.,0.],121)),
                compound=path(np.linspace([0.,32.,0.],[120.,0.,32.],121)),
                extended=path(np.linspace([110.,15.,16.],[140.,15.,16.],31)))


def metadata_checks(field,bank):
    index = json.loads(asset(bank.project,bank.file).read_bytes())
    catalog = json.loads(asset(bank.project,index["catalog"]).read_bytes())
    for j,name in enumerate(bank.names):
        entry = bank.entries[name]
        other = bank.entries[bank.names[j-1]]
        rotation_fixture.reject(lambda:compatible(dict(entry,job=other["job"]),name,catalog))
        folder = field.views[j].folder/"textures"/("frame-"+str(entry["frame"]))
        info = json.loads((folder/"pose.json").read_bytes())
        for channel in ("normal","risk"):
            raw = bytearray((folder/(channel+".png")).read_bytes())
            raw[len(raw)//2] ^= 1
            require(sha256(raw).hexdigest()!=info[channel]["sha256"],"Undetected corruption")
            try:
                unpack_rgb(raw,info["width"],info["height"],info[channel]["bitsPerChannel"])
            except AssertionError:
                continue
            raise ValueError("Undetected PNG corruption")
    s = field.s
    t, = s.meta["frames"]
    path = s.folder/"textures"/("frame-"+str(t))/"pose.json"
    info = json.loads(path.read_bytes())
    args = (t,field.valid.shape,s.meta["texture"])
    for bad in [dict(frame=t+1),dict(origin="lowerLeft"),dict(colorSpace="sRGB"),
                dict(width=512),dict(normal=dict(info["normal"],bitsPerChannel=8)),
                dict(stats=dict(info["stats"],contestedPadding=1))]:
        rotation_fixture.reject(lambda:validate(dict(info,**bad),*args))


def run(study,digest,partial=False):
    start = perf_counter()
    rotation_fixture.run()
    project,bank,model = model_from(study,digest,partial,geometry="torso")
    field = Field(bank,model)
    metadata_checks(field,bank)
    print("Verified",field.count,"texels",field.names,flush=True)
    probe = sweep(field)
    measurements = {n:measure(field,j) for j,n in enumerate(field.names)}
    size = field.valid.size
    layers = len(field.names)-1
    report = dict(version=1,study=study.resolve().relative_to(project).as_posix(),studySha256=digest,
                  bankSha256=bank.key,complete=bank.complete,controls=field.names,
                  texture=field.s.meta["texture"],coverage=field.coverage,covered=field.count,
                  excluded=int(size-field.count),sweep=probe,measurements=measurements,
                  rawBytes=dict(rgb16=size*6*(layers+1),axis32=size*12*layers,
                                residual16=size*4*layers,residual8=size*2*layers,base=size*6),
                  elapsed=perf_counter()-start)
    folder = project/"data"/("sleeve-rotation-"+uuid4().hex[:8])
    folder.mkdir()
    path = folder/"study.json"
    with path.open("x",encoding="utf-8") as f:
        json.dump(report,f,allow_nan=False,indent=2)
    print(folder.name,sha256(path.read_bytes()).hexdigest(),round(report["elapsed"],3),flush=True)


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("study",type=Path)
    args.add_argument("digest")
    args.add_argument("--partial",action="store_true")
    run(**vars(args.parse_args()))
