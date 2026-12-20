"""Independent little-endian archive parser and dense-array round trip."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from time import perf_counter
from uuid import uuid4

import numpy as np

from atlas_native import cases, read
from sleeve_catalog import require
from sleeve_fields import Field
from sleeve_kinematics import checked
from sleeve_sweep import model_from


def parse(data,field,masks,layers,layout):
    shape = field.valid.shape
    n = field.valid.size
    c = layout["covered"]
    full = struct.unpack_from("<8s8I",data,0)
    require(full==(b"PYRNORM1",shape[1],shape[0],3,len(layers),int(field.green),c,layout["padded"],0),
            "Different atlas header")
    cursor=40

    def take(dtype,count):
        nonlocal cursor
        array = np.frombuffer(data,dtype,int(count),cursor)
        cursor+=array.nbytes
        return array

    def packed(count,width):
        bits = np.unpackbits(take("u1",(width*count+7)//8),bitorder="little")
        used = width*count
        require(not bits[used:].any(),"Nonzero tail")
        return bits[:used].reshape(count,width)@(2**np.arange(width))

    area = packed(n,2).reshape(shape)
    source = take("<u4",layout["padded"])
    require(np.array_equal(area==1,field.valid) and (area.ravel()[source]==1).all(),"Incorrect donors")
    base = take("<u2",5*c).reshape(c,5)
    require(np.array_equal(base[:,:3],field.images[0][field.valid]) and
            np.array_equal(base[:,3:],masks[field.valid]),"Changed neutral or masks")
    for codes,flags in layers:
        disk = take("<i2",c*2).reshape(c,2)
        require(np.array_equal(disk,codes[field.valid]) and np.array_equal(packed(c,4),flags[field.valid]),
                "Changed layer")
    require(cursor==len(data),"Incorrect archive length")
    return dict(header=40,area=(n+3)//4,padding=source.nbytes,base=c*6,weights=c*4,
                codes=4*c*len(layers),risks=((c+1)//2)*len(layers))


def run(probe,study,digest,atlas,stamp,partial=False):
    start = perf_counter()
    project,bank,model = model_from(study,digest,partial,geometry="torso")
    evidence = json.loads(checked(atlas,stamp))
    require(evidence["studySha256"]==digest and evidence["bankSha256"]==bank.key and
            evidence["complete"]==bank.complete,"Wrong atlas proof")
    field = Field(bank,model)
    reference = atlas.parent
    folder = project/"data"/("sleeve-archive-"+uuid4().hex[:8])
    folder.mkdir()
    path,out = folder/"layers.bin",folder/"decoded.bin"
    params = reference/"input.bin"
    checked(params,evidence["native"]["inputHash"])
    command=[str(probe),str(field.s.folder/"snapshot.json"),str(params),str(out),str(path)]
    native = subprocess.run(command,capture_output=True,timeout=120)
    require(native.returncode==0,repr(native.stderr))
    header,archive,*lines = native.stdout.decode().splitlines()
    key,t1,t2=archive.split()
    data=checked(path,key)
    require(checked(out,evidence["rawSha256"])==checked(reference/"result.bin",evidence["rawSha256"]),
            "Output arrays changed")
    tests=cases(field)
    require(len(lines)==len(tests),"Incorrect pose count")
    for (name,item),line in zip(tests.items(),lines):
        _,back,long = line.split()
        item.update(back=int(back),overPi=int(long))
        require(all(evidence["tests"][name][k]==v for k,v in item.items()),"Different pose report")
    weights,layers,_,layout = read(out,field,tests)
    parts = parse(data,field,weights,layers,layout)
    require(sum(parts.values())==len(data)<layout["bytes"],"Incorrect byte accounting")
    require(all(x["rgbSha256"]==evidence["tests"][name]["rgbSha256"] for name,x in tests.items()),
            "Output texture changed")
    png = [(v.folder/"textures"/("frame-"+str(v.meta["frames"][0]))/"normal.png").stat().st_size
           for v in field.views]
    result = dict(version=1,complete=bank.complete,studySha256=digest,bankSha256=bank.key,
                  atlasSha256=stamp,sha256=key,bytes=len(data),parts=parts,
                  dense=layout["bytes"],png=sum(png),rgb=field.valid.size*len(field.names)*6,
                  encodeSeconds=float(t1),decodeSeconds=float(t2),tests=list(tests),
                  decodedSha256=evidence["rawSha256"],seconds=perf_counter()-start)
    report = folder/"archive.json"
    with report.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(parts,len(data),layout["bytes"],sum(png),t1,t2)
    print(folder.name,sha256(report.read_bytes()).hexdigest(),round(result["seconds"],3))


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("probe",type=Path)
    args.add_argument("study",type=Path)
    args.add_argument("digest")
    args.add_argument("atlas",type=Path)
    args.add_argument("stamp")
    args.add_argument("--partial",action="store_true")
    run(**vars(args.parse_args()))
