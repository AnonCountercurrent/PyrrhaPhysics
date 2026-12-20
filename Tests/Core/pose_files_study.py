"""Read real pose packages without the Windows imaging library."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from pose_decode import angle, recover, stats, Material, Pose, BAKE
from pose_files import read_pose


def verify(path,m,raw):
    metadata,data=read_pose(path)
    key="low" if path.name.startswith("low") else "skin"
    t=metadata["frame"]
    flip=path.name.endswith("-flip")
    depth=metadata["normal"]["bitsPerChannel"]
    assert ("negativeBitangent" in metadata["normal"]["channels"])==flip
    assert metadata["width"]==metadata["height"]==m.size
    dtype=np.dtype("<u1" if depth==8 else "<u2")
    reference=np.memmap(raw/("{}-{}.bin".format(t,key)),BAKE,"r",shape=m.valid.shape)
    codes=np.frombuffer(data["normal"],dtype).reshape(m.size,m.size,3)
    direction=reference["value"].astype(float)
    if flip:
        direction[:,:,1]*=-1
    expected=np.floor((direction+1)*.5*((1<<depth)-1)+.5)
    assert np.array_equal(codes,expected)
    flags=reference["flags"]
    risk=np.frombuffer(data["risk"],"u1").reshape(m.size,m.size,3)
    for j in range(3):
        assert np.array_equal(risk[:,:,j],np.where(flags&(1<<j),255,0))
    assert data["deviation"]==reference["mm"].tobytes()
    assert int(m.valid.sum())==metadata["stats"]["covered"]
    pose=Pose(m,t,key)
    errors=[]
    for y,x,i,j,a,b in m.blocks():
        world,basis,_=pose.at(i,j,a,b)
        decoded=codes[y,x].astype(float)*(2/((1<<depth)-1))-1
        if flip:
            decoded[:,1]*=-1
        errors.append(angle(world,recover(decoded,basis)))
    result=stats(np.concatenate(errors))
    assert result["max"]<(0.01 if depth==16 else 1)
    print(path.name,result,flush=True)
    return dict(name=path.name,degrees=result,normal=metadata["normal"]["sha256"],
                risk=metadata["risk"]["sha256"],raw=metadata["deviation"]["sha256"])


def run(args):
    root=args.project/"data"
    dest=root/("ReadPNG_"+uuid4().hex[:12])
    dest.mkdir()
    print(dest,flush=True)
    m=Material(args.project,args.audit,args.raster,args.size)
    results=[]
    for folder in sorted((root/args.maps).iterdir()):
        if folder.is_dir():
            results.append(verify(folder,m,root/args.raw))
    assert len(results)>=2
    (dest/"verified.json").write_text(json.dumps(dict(maps=args.maps,raw=args.raw,results=results),
                                         indent=2),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("audit")
    parser.add_argument("raster")
    parser.add_argument("raw")
    parser.add_argument("maps")
    parser.add_argument("size",type=int)
    run(parser.parse_args())
