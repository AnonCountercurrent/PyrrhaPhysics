"""Compare an actual clip delivery to a separately sampled, directly baked shot."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import struct
from time import perf_counter
from uuid import uuid4

import numpy as np

from filter_study import bilinear, check_padding
from pose_decode import angle, recover, unit
from pose_rgb import unpack_rgb
from sleeve_asymmetric import material, measure
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_motion_field import Shot, TIMES, image
from sleeve_motion_maps import basis, centers, compare
from sleeve_motion_summary import grouped
from sleeve_receiver_study import unpack
from sleeve_selection import write


def read(folder, row, key):
    item=row[key]
    name=key+(".%04d."%row["fileFrame"])+("f32" if key=="deviation" else "png")
    require(item["path"]==name, "Unexpected file frame")
    data=checked(folder/name,item["sha256"])
    require(len(data)==item["bytes"],"Truncated clip map")
    if key=="deviation":
        return np.frombuffer(data,"<f4").reshape(1024,1024)
    bits=16 if key=="normal" else 8
    rgb=unpack_rgb(data,1024,1024,bits)
    require(item["bitsPerChannel"]==bits and sha256(rgb.tobytes()).hexdigest()==item["decodedSha256"],
            "Changed RGB samples")
    return rgb


def score(shot,folder,receiver,index,offset,row):
    t=row["frame"]
    i=t-24
    with (receiver/"receiver.bin").open("rb") as stream:
        stream.seek(index["bytesPerFrame"]*i)
        block=stream.read(index["bytesPerFrame"])
    require(sha256(block).hexdigest()==index["samples"][i]["sha256"] and
            struct.unpack_from("<i",block)[0]==t and row["fileFrame"]==i+1,"Wrong scene or file frame")
    actual=unpack(block[4:])
    xyz,hn,preview,skin,drift=shot.samples_at(t)
    lookup=shot.lookups[1024]
    valid=lookup[0]>=0
    expected,flags,mm,meta=image(shot.base,shot.rows[i],"direct",valid)
    require(np.array_equal(actual[0],preview[0]) and np.array_equal(actual[1][:,:,2],preview[1][:,:,2]),
            "Changed receiver positions or normals")
    for key in ("risk","deviation"):
        require(row[key]["sha256"]==meta[key]["sha256"],"Different "+key)
    require(np.array_equal(read(folder,row,"risk"),flags) and
            np.array_equal(read(folder,row,"deviation"),mm),"Changed auxiliary maps")
    colors=read(folder,row,"normal")
    clean=colors.copy()
    clean[~valid]=[32768,32768,65535]
    require(check_padding(clean,colors,valid,8)==62300,"Incorrect edge padding")
    diff=np.abs(expected.astype(np.int32)-colors)
    changed=diff.any(axis=2)
    counts=dict(maxCode=int(diff.max()),channels=int(np.count_nonzero(diff)),pixels=int(changed.sum()),
                covered=int(changed[valid].sum()),identical=meta["normal"]["sha256"]==row["normal"]["sha256"])
    for k,v in row["stats"].items():
        if k not in ("maxFloatErrorDegrees","minAbsDet"):
            require(meta["stats"][k]==v,"Changed risk measurement")
    audit=centers(shot.s,lookup,xyz,hn,actual,colors,flags,mm,dict(meta,stats=row["stats"]))
    lo,b,hi,a,uv,masks=shot.samples
    world=unit(np.einsum("ni,nij->nj",a,hn[hi]))
    pos=np.einsum("ni,nij->nj",a,xyz[hi])
    filtered=compare(shot.s,masks,shot.samples,world,pos,actual,skin,{"direct":colors})
    weights,lo,b,uv,elbow=offset
    _,axes=basis(actual,shot.s,lo,b)
    _,old=basis(preview,shot.s,lo,b)
    target=unit(np.einsum("ni,nij->nj",weights,hn))
    decoded=recover(bilinear(colors,uv)*(2./65535)-1.,axes)
    reference=recover(bilinear(expected,uv)*(2./65535)-1.,old)
    return dict(frame=t,counts=counts,texels=audit,filtered=filtered["methods"]["direct"],
                offset=measure(angle(decoded,target),elbow,uv),
                compared=measure(angle(decoded,reference),elbow,uv))

def run(motion,batch,capture,receipt,textures,reference):
    start=perf_counter()
    shot=Shot(textures,reference)
    root=shot.project/"data"/"pyrrha"
    output=json.loads(checked(motion,batch))
    require(motion.resolve()==root/"clipMaps"/output["id"]/"motion.json" and output["version"]==1
            and output["format"]=="pyrrha.clipMaps" and [r["frame"] for r in output["frames"]]==TIMES,
            "Unexpected sequence")
    review=output["review"]
    desc=json.loads(checked(capture,receipt))
    a=desc["receiver"]
    receiver=root/"clipReceivers"/a["id"]
    index=json.loads(checked(receiver/"receiver.json",a["sha256"]))
    require(review["receiverId"]==a["id"] and review["receiverSha256"]==a["sha256"]
            and review["previewId"]==a["previewId"] and review["readerId"]==a["readerId"]
            and review["clipId"]==shot.info["clip"] and review["snapshotSha256"]==shot.info["snapshotSha256"]
            and index["clipSha256"]==review["clipSha256"] and review["normalChannels"]==
            ["tangent","bitangent","normal"] and review["colorSpace"]=="linear"
            and not review["texture"]["invertGreen"] and desc["taskSha256"]==shot.axes["sourceSha256"],
            "Different motion source")
    offset=material(shot)
    reports=[]
    with ThreadPoolExecutor(3) as pool:
        for row in pool.map(lambda r:score(shot,motion.parent,receiver,index,offset,r),output["frames"]):
            reports.append(row)
            print(row["frame"],row["counts"]["maxCode"],row["counts"]["pixels"],
                  row["compared"]["whole"]["max"],flush=True)
    methods=("texels","filtered","offset","compared")
    totals={key:sum(r["counts"][key] for r in reports) for key in ("channels","covered","pixels","identical")}
    totals["maxCode"]=max(r["counts"]["maxCode"] for r in reports)
    totals["worst"]=max((r["counts"]["pixels"],r["frame"]) for r in reports)
    stats=grouped((r["frame"],{key:r[key] for key in methods}) for r in reports)
    result=dict(version=1,seconds=perf_counter()-start,delivery=batch,receipt=receipt,reference=reference,
                totals=totals,stats=stats,frames=reports)
    folder=root.parent/("sleeve-map-check-"+uuid4().hex[:8])
    folder.mkdir()
    print(totals,{k:v["whole"]["max"] for k,v in stats.items() if "whole" in v})
    print(folder.name,write(folder/"check.json",result))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name,digest in (("motion","batch"),("capture","receipt"),("textures","reference")):
        p.add_argument(name,type=Path)
        p.add_argument(digest)
    run(**vars(p.parse_args()))
