"""Mix the checked atlas independently of the physical caches and compare every PNG."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from pose_rgb import unpack_rgb
from sleeve_kinematics import checked
from sleeve_selection import call,write,require


def mix(exe,project,atlas,atlas_hash,names,regions,frames,sequence=False):
    key=uuid4().hex
    directory=project/"data"/"pyrrha"/"mixes"/key
    directory.mkdir(parents=True)
    doc=dict(version=1,format="pyrrha.normalMix",id=key,atlasSha256=atlas_hash,
             neutral=names[0],layers=list(names[1:]),regions=regions,
             samples=[dict(frame=t,coefficients=table) for t,table in frames])
    if sequence:
        doc.update(version=2,naming="sequence")
    path=directory/"mix.json"
    stamp=write(path,doc)
    with path.with_suffix(".sha256").open("xb") as f:
        f.write((stamp+"\n").encode("ascii"))
    start=perf_counter()
    result,_=call([str(exe),"mix-atlas","--input",str(path),"--expect",stamp,"--atlas",str(atlas)])
    elapsed=perf_counter()-start
    folder=directory/"textures"
    published=folder/"mixed.json"
    report=json.loads(checked(published,result["mixSha256"]))
    require(report==result["report"] and report["request"]==doc and report["requestSha256"]==stamp,
            "Wrong mixed frames")
    start=perf_counter()
    replay,_=call([str(exe),"verify-mix","--input",str(published),"--expect",result["mixSha256"],
                   "--atlas",str(atlas)])
    require(replay==result,"Changed mixed atlas result")
    return folder,result,dict(mix=elapsed,verify=perf_counter()-start)


def png(folder,row,width,height):
    encoded=checked(folder/row["path"],row["sha256"])
    raw=unpack_rgb(encoded,width,height,row["bitsPerChannel"])
    require(sha256(raw.tobytes()).hexdigest()==row["decodedSha256"],"Decoded PNG mismatch")
    return raw


def run(exe,path,digest,reference,stamp):
    proof=json.loads(checked(path,digest))
    trial=json.loads(checked(reference,stamp))
    bank=path.parent/"standalone"/"atlas.json"
    atlas=proof["atlasSha256"]
    checked(bank,atlas)
    require(proof["bankSha256"]==trial["bankSha256"] and proof["complete"]==trial["complete"],
            "Different atlas trials")
    project=path.resolve().parents[2]
    tests=trial["tests"]
    frames=[(k+1,v["table"]) for k,v in enumerate(tests.values())]
    directory,result,timing=mix(exe,project,bank,atlas,trial["controls"],proof["report"]["regions"],frames)
    doc=result["report"]
    w,h=doc["width"],doc["height"]
    raw=checked(reference.parent/"result.bin",trial["rawSha256"])
    area=np.frombuffer(raw,"u1",w*h).reshape(h,w)
    require(len(doc["outputs"])==len(frames),"Wrong frame count")
    images=np.frombuffer(raw,"<u2",offset=len(raw)-6*w*h*len(frames)).reshape(-1,h,w,3)
    stages=[]
    for i,((label,test),row) in enumerate(zip(tests.items(),doc["outputs"])):
        normal=png(directory,row["normal"],w,h)
        risk=png(directory,row["risk"],w,h)
        require(row["frame"]==i+1 and np.array_equal(normal,images[i]) and
                row["normal"]["decodedSha256"]==test["rgbSha256"],"Mixed normal mismatch "+label)
        require(np.array_equal(risk[:,:,0],(area==1)*255) and not risk[area!=1].any()
                and np.array_equal(risk[:,:,1],((area==1)&(normal[:,:,2]<32768))*255)
                and (risk[:,:,1]>0).sum()==row["nonPositiveZ"]==test["back"] and
                (risk[:,:,2]>0).sum()==row["beyondHalfTurn"]==test["overPi"]==0,
                "Mixed risk mismatch "+label)
        stages.append(dict(name=label,frame=i+1,back=row["nonPositiveZ"],
                           normal=row["normal"]["bytes"],risk=row["risk"]["bytes"]))
    folder=project/"data"/("sleeve-mix-"+uuid4().hex[:8])
    folder.mkdir()
    data=dict(version=1,complete=proof["complete"],atlasSha256=atlas,bankSha256=proof["bankSha256"],
              reference=stamp,delivery=digest,textures=directory.relative_to(project).as_posix(),
              mixSha256=result["mixSha256"],frames=stages,timing=timing,
              bytes=sum(p.stat().st_size for p in directory.iterdir()))
    key=write(folder/"mix-check.json",data)
    print(data["textures"],data["bytes"],data["timing"])
    print(folder.name,key)


if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("exe",type=Path)
    args.add_argument("path",type=Path)
    args.add_argument("digest")
    args.add_argument("reference",type=Path)
    args.add_argument("stamp")
    run(**vars(args.parse_args()))
