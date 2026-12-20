"""Check the native high-cell raster against independent receiver-only UV coverage."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
from uuid import uuid4

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"Source/Python"))
from pyrrha_sequence import Sequence
from map_study import shuffled

TEXEL = np.dtype([("face","<u4"),("u","<f4"),("v","<f4")])


def reference(uv,size):
    # Solve a 2x2 system per receiver triangle, without using the source mesh.
    owner = np.full((size,size),-1,dtype=np.int32)
    for index,triangle in enumerate(uv):
        a,b,c = triangle*size
        m = np.array([b-a,c-a]).T
        assert np.linalg.det(m)>0
        lo = np.floor(triangle.min(axis=0)*size).astype(int)
        hi = np.ceil(triangle.max(axis=0)*size).astype(int)
        y,x = np.mgrid[lo[1]:hi[1],lo[0]:hi[0]]
        samples = np.stack((x+.5,y+.5),axis=-1)
        w = np.matmul(samples-a,np.linalg.inv(m).T)
        weights = np.concatenate((1-w.sum(axis=-1,keepdims=True),w),axis=-1)
        inside = np.ones(x.shape,dtype=bool)
        for j in range(3):
            dx,dy = triangle[(j+2)%3]-triangle[(j+1)%3]
            inclusive = dy<0 or (dy==0 and dx<0)
            inside &= weights[:,:,j] >= (-1e-12 if inclusive else 1e-12)
        row,col = size-1-y[inside],x[inside]
        assert (owner[row,col]==-1).all(),index
        owner[row,col]=index
    return owner


def verify(path,stats,owner,uv,table,n):
    size = len(owner)
    result = np.memmap(path,TEXEL,"r",shape=owner.shape)
    active = result["face"]!=0xffffffff
    assert np.array_equal(active,owner>=0),np.count_nonzero(active!=(owner>=0))
    assert active.sum()==stats["covered"]
    assert stats["missedSource"]==len(table)-len(np.unique(result["face"][active]))
    assert not stats["missedReceiver"] and not stats["missedIslands"]
    assert stats["islands"]==1 and stats["seams"]==23 and stats["boundary"]==120
    assert stats["mirrored"]==0 and abs(stats["area"]-0.850365)<1e-6
    peak = 0
    for start in range(0,size,64):
        iy,ix = np.nonzero(active[start:start+64])
        if not len(ix):
            continue
        iy += start
        values = result[iy,ix]
        ids = values["face"]
        cell = table[ids]
        u,v = [values[key].astype(float) for key in ("u","v")]
        w = np.stack([1-u-v,u,v],axis=1)
        assert w.min()>=-6e-8 and w.max()<=1
        fine = cell[:,1:].reshape(-1,3,2)
        coarse = np.einsum("nk,nkj->nj",w,fine)/n
        b = np.concatenate((1-coarse.sum(axis=1,keepdims=True),coarse),axis=1)
        assert np.array_equal(owner[iy,ix],cell[:,0])
        reconstructed = np.einsum("nk,nkj->nj",b,uv[cell[:,0]])
        desired = np.stack([ix+.5,size-iy-.5],axis=1)
        peak = max(peak,np.abs(reconstructed*size-desired).max())
    assert peak<0.00002,peak
    stats["peakPixels"] = float(peak)
    stats["bytes"] = path.stat().st_size


def run(args):
    root = args.project/"data"
    study = root/args.maps
    meta = json.loads((study/"report.json").read_bytes())
    source_info = json.loads((root/meta["reference"]/"reference.json").read_bytes())
    receiver = Sequence(root/"pyrrha"/"sequences"/source_info["low"])
    uv = np.asarray(receiver.mesh.uv,dtype="<f4").reshape(-1,2)
    ids = np.asarray(receiver.mesh.uv_ids,dtype="<u4").reshape(-1,3)
    samples = uv[ids].astype(float)
    folder = root/("Raster_"+uuid4().hex[:12])
    folder.mkdir()
    print(folder,flush=True)
    fixture = folder/"uv.bin"
    with fixture.open("xb") as stream:
        stream.write(struct.pack("<I",len(uv)))
        stream.write(uv.tobytes())
        stream.write(ids.tobytes())
    results=[]
    mixed = {}
    for record in meta["records"]:
        key = record["name"]
        if not key.endswith("-mixed"):
            continue
        rng = np.random.default_rng(20261218)
        rng.permutation(record["vertices"])
        rng.permutation(record["sourceFaces"])
        rng.integers(0,3,size=(record["sourceFaces"],1))
        mesh = (np.array(receiver.bind_pose().world()).reshape(-1,3),np.asarray(receiver.mesh.corners).reshape(-1,3))
        _,_,order,rotation = shuffled(mesh,rng)
        variant = folder/(key+".uv")
        remap = ids[order[:,None],rotation]
        with variant.open("xb") as stream:
            stream.write(struct.pack("<I",len(uv)))
            stream.write(uv.tobytes())
            stream.write(remap.tobytes())
        mixed[key]=(variant,uv[remap].astype(float),np.argsort(order))
    for size in args.sizes:
        owner = reference(samples,size)
        for record in meta["records"]:
            key = record["name"]
            layout,triangles,remap = mixed.get(key,(fixture,samples,None))
            expected = owner if remap is None else np.where(owner<0,-1,remap[owner])
            path = folder/("{}-{}.bin".format(key,size))
            raw = subprocess.check_output([str(args.exe),str(study/(key+".bin")),
                                            str(layout),str(size),str(path)],text=True)
            ms,area,*rest = raw.split()
            counts = "islands seams boundary mirrored covered missedSource missedReceiver missedIslands".split()
            info = dict(zip(counts,map(int,rest)))
            info.update(size=size,name=key,ms=float(ms),area=float(area))
            table=np.fromfile(study/(key+".cells"),"<u4")[len(receiver.bind_pose().world())//3:].reshape(-1,7)
            verify(path,info,expected,triangles,table,record["grid"])
            results.append(info)
            print(key,size,round(info["ms"],2),info["covered"],info["missedSource"],
                  info["peakPixels"],flush=True)
    (folder/"report.json").write_text(json.dumps(dict(maps=args.maps,records=results),indent=2),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("exe",type=Path)
    parser.add_argument("project",type=Path)
    parser.add_argument("maps")
    parser.add_argument("--sizes",type=int,nargs="+",default=[512,1024,2048])
    run(parser.parse_args())
