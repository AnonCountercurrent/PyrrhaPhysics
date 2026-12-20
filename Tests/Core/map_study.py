"""Compare the native binding against independent Maya and generator evidence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
from uuid import uuid4

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"Source/Python"))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Maya"))
from pyrrha_sequence import Sequence
from hem_resolution import Take, fields


def points(seq):
    return (np.array(seq.bind_pose().world()).reshape(-1,3),
            np.array(seq.mesh.corners).reshape(-1,3))


def mesh_data(stream,mesh):
    p,t = mesh
    stream.write(struct.pack("<II",len(p),len(t)))
    stream.write(p.astype("<f4").tobytes())
    stream.write(t.astype("<u4").tobytes())


def topology(mesh):
    p,t = mesh
    return sha256(struct.pack("<I",len(p))+t.astype("<u4").tobytes()).hexdigest()


def shuffled(mesh, rng):
    p,t = mesh
    vertex = rng.permutation(len(p))
    face = rng.permutation(len(t))
    rotation = rng.integers(0,3,size=(len(t),1))
    order = (rotation+np.arange(3))%3
    tri = np.argsort(vertex)[t[face[:,None],order]]
    return (p[vertex],tri), vertex, face, order


def check(folder,exe,name,a,b,n,parent,bary,anchors,shuffle=False):
    if shuffle:
        rng = np.random.default_rng(20261218)
        a, src, i, ic = shuffled(a,rng)
        b, dst, j, jc = shuffled(b,rng)
        anchors = np.argsort(src)[anchors[dst]]
        parent = np.argsort(j)[parent[i]]
        bary = bary[i[:,None],ic]
        bary = np.take_along_axis(bary,jc[parent,None,:],axis=2)
    fixture = folder/(name+".bin")
    cells = folder/(name+".cells")
    with fixture.open("xb") as stream:
        stream.write(struct.pack("<i",n))
        for mesh in a,b:
            mesh_data(stream,mesh)
    raw = subprocess.check_output([str(exe),str(fixture),str(cells)], text=True)
    time,error,source,target = raw.split()
    assert source==topology(a) and target==topology(b)
    found = np.fromfile(cells, "<u4").astype("int64")
    assert np.array_equal(found[:len(anchors)],anchors)
    data = found[len(anchors):].reshape(-1,7)
    assert np.array_equal(data[:,0],parent)
    uv = data[:,1:].reshape(-1,3,2)
    reconstructed = np.concatenate([n-uv.sum(axis=2,keepdims=True),uv],axis=2)
    assert np.array_equal(reconstructed,bary)
    result = dict(name=name,ms=float(time),maxMm=1000*float(error),vertices=len(a[0]),
                  sourceFaces=len(a[1]),receiverFaces=len(b[1]),grid=n,storedBytes=cells.stat().st_size,
                  cellSha256=sha256(cells.read_bytes()).hexdigest(),source=source,target=target)
    print(name,result["sourceFaces"],time,result["maxMm"],result["storedBytes"])
    return result


def run(args):
    root = args.project/"data"
    audit = root/args.audit
    doc = fields(audit/"reference.json")
    sequences = root/"pyrrha"/"sequences"
    a,b = [points(Sequence(sequences/doc[k])) for k in ("high","low")]
    folder = root/("MaterialMap_"+uuid4().hex[:12])
    folder.mkdir()
    print(folder,flush=True)
    records = []
    with np.load(audit/"transfer.npz") as x:
        parent,bary,anchors,n = x["parent"],x["bary"],x["anchors"],int(x["segments"])
    def verify(key,mesh,grid,base,weights):
        for shuffle in (False,True):
            name = key+("-mixed" if shuffle else "")
            records.append(check(folder,args.exe,name,mesh,b,grid,base,weights,anchors,shuffle))
    verify("uniform",a,n,parent,bary)
    for name in args.graded:
        ref = fields(root/name/"mapping.json")
        meta = fields(root/name/"demo.json")
        assert meta["verified"] and meta["id"]==name
        take = Take(args.project,meta,"lift")
        assert np.array_equal(anchors[b[1]],ref["base"])
        n = ref["segments"]
        cells = np.asarray(ref["cells"])
        uv = cells[:,1:].reshape(-1,3,2)
        bary = np.concatenate([n-uv.sum(axis=2,keepdims=True),uv],axis=2)
        verify("graded"+str(n),(take.samples[0],take.faces),n,cells[:,0],bary)
    (folder/"report.json").write_text(json.dumps(dict(reference=args.audit,graded=args.graded,
                                         records=records),indent=2),encoding="utf8")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe",type=Path)
    parser.add_argument("project",type=Path)
    parser.add_argument("audit")
    parser.add_argument("graded",nargs="*")
    run(parser.parse_args())
