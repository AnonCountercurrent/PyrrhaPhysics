"""Independent full-precision check of the C++ signed rotation codec."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from time import perf_counter
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from pose_decode import angle,stats
from sleeve_catalog import require
from sleeve_fields import Field
from sleeve_rotation import unit,compress,expand,rotate,logarithm,decode,length
from sleeve_sweep import model_from


def verify(probe, codes, details, weights, flip):
    count,layers = weights.shape
    require(codes.shape==(count,layers+1,3),"Unexpected array shape")
    sample = np.dtype([("rgb","<u2",3),("weight","<f4")])
    output = np.dtype([("uv","<i2",2),("flags","u1"),("normal","<f4",3)])
    items = np.empty(count,[("base","<u2",3),("detail","<u2",3),("samples",sample,layers)])
    items["base"] = codes[:,0]
    items["detail"] = details
    items["samples"]["rgb"] = codes[:,1:]
    items["samples"]["weight"] = weights
    data = struct.pack("<3I",count,layers,flip)+items.tobytes()
    proc = subprocess.run([str(probe)],input=data,capture_output=True,timeout=60)
    require(proc.returncode==0,repr(proc.stderr))
    dtype = np.dtype([("samples",output,layers),("long","u1"),("result","<f4",3),("detail","<f4",3)])
    result = np.frombuffer(proc.stdout,dtype)
    require(len(result)==count,"Incorrect native row count")
    samples = result["samples"]
    base = decode(codes[:,:1],flip)
    targets = decode(codes[:,1:],flip)
    residual,poles = logarithm(base,targets)
    expected = compress(residual,base,16)
    flags = poles.astype(int)+2*(length(residual)>np.radians(170))+4*(targets[:,:,2]<=0)
    flags += 8*((samples["normal"][:,:,2]<=0)!=(targets[:,:,2]<=0))
    require(np.array_equal(flags,samples["flags"]),"Different flags")
    mismatch = abs(samples["uv"].astype(int)-expected)
    require(mismatch.max()<=1,"Residual chart or direction mismatch")
    axes = expand(samples["uv"],base)
    truth = np.einsum("ij,ijk->ik",items["samples"]["weight"],axes)
    half = length(truth)>np.pi
    require((abs(length(truth)[half!=result["long"]]-np.pi)<1.e-12).all(),"Unreported long rotation")
    turns = Rotation.from_rotvec(truth)
    direction = turns.apply(base[:,0])
    coated = turns.apply(decode(details,flip))
    original = targets.reshape(-1,3)
    applied = samples["normal"].reshape(-1,3)
    own = Rotation.from_rotvec(axes.reshape(-1,3)).apply(np.repeat(base[:,0],layers,axis=0))
    err = angle(original,applied)
    decoded = angle(own,applied)
    mixed = angle(direction,result["result"])
    detail = angle(coated,result["detail"])
    # Include the complete quantization cost against uncompressed input.
    ideal = rotate(np.einsum("ij,ijk->ik",weights,residual),base[:,0])
    costs = angle(ideal,result["result"])
    # Measure float32 output lengths in double; do not round the norm to float32.
    directions = (applied,result["result"],result["detail"])
    norms = [np.max(abs(length(x.astype(float))-1)) for x in directions]
    rounded = [np.max(abs(length(x)-1)) for x in directions]
    require(max(norms)<1.e-7 and err.max()<.004 and max(decoded.max(),mixed.max(),detail.max())<.001,
            "Excessive native error "+repr((max(norms),err.max(),decoded.max(),mixed.max(),detail.max())))
    return (dict(endpoint=err,decoded=decoded,mixed=mixed,detail=detail,quantizedMix=costs),
            dict(differentCodes=int((mismatch!=0).sum()),antipodal=int(poles.sum()),
                 near=int(np.sum(flags&2!=0)),back=int(np.sum(flags&4!=0)),
                 sideChanges=int(np.sum((original[:,2]<=0)!=(applied[:,2]<=0))),
                 maxNorm32=float(max(rounded)),maxNorm64=float(max(norms)),
                 overPi=int(half.sum()),nativeSeconds=float(proc.stderr)))


def rgb16(v):
    return np.rint((unit(v)+1.)*32767.5).astype("<u2")


def synthetic(probe):
    rng = np.random.default_rng(82)
    n = 25000
    codes = rgb16(rng.normal(size=(n,5,3)))
    codes[:12,0] = [[32767,32768,65535],[32768,0,32767],[65535,32768,32767]]*4
    codes[:50,1] = 65535-codes[:50,0]
    codes[:50,2] = codes[:50,0]
    weights = rng.uniform(-1.25,1.25,size=(n,4))
    details = rgb16(rng.normal(size=(n,3)))
    values = []
    for flip in (False,True):
        err,report = verify(probe,codes,details,weights,flip)
        require(report["antipodal"]>=50 and report["overPi"]>0,"Missing edge cases")
        report.update(flip=flip,errors={k:stats(v) for k,v in err.items()})
        values.append(report)
    return values


def run(probe,study,digest,partial=False):
    begin = perf_counter()
    trials = synthetic(probe)
    print("Synthetic",[(p["differentCodes"],p["overPi"]) for p in trials],flush=True)
    project,bank,model = model_from(study,digest,partial,geometry="torso")
    field = Field(bank,model)
    sums,blocks = {},{}
    rng = np.random.default_rng(820)
    value = [84.,22.,15.]
    for y,x,lo,b,_,_ in field.chunks():
        codes = np.stack([pixels[y,x] for pixels in field.images],axis=1)
        detail = rgb16(rng.normal(size=(len(x),3)))
        weights = model.driver.blend(value,field.regions(lo,b)).factors[:,1:]
        err,report = verify(probe,codes,detail,weights,field.green)
        for k,v in report.items():
            sums[k] = max(sums.get(k,0),v) if k.startswith("max") else sums.get(k,0)+v
        for k,v in err.items():
            blocks.setdefault(k,[]).append(v)
    result = dict(version=1,complete=bank.complete,studySha256=digest,bankSha256=bank.key,pose=value,
                  probeSha256=sha256(probe.read_bytes()).hexdigest(),synthetic=trials,
                  members=list(field.names),covered=field.count,relative=field.count*(len(field.names)-1),
                  totals=sums,errors={k:stats(np.concatenate(v)) for k,v in blocks.items()},
                  seconds=perf_counter()-begin)
    print(sums,{k:v["max"] for k,v in result["errors"].items()},flush=True)
    folder = project/"data"/("sleeve-codec-"+uuid4().hex[:8])
    folder.mkdir()
    path = folder/"codec.json"
    with path.open("x",encoding="utf-8") as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
    print(folder.name,sha256(path.read_bytes()).hexdigest(),round(result["seconds"],3))


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("probe",type=Path)
    args.add_argument("study",type=Path)
    args.add_argument("digest")
    args.add_argument("--partial",action="store_true")
    run(**vars(args.parse_args()))
