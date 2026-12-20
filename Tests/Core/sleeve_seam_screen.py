"""Verify VP2 redraws and compare a registered band and a seam-crossing contrast."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re
from uuid import uuid4

import numpy as np
from PIL import Image

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_selection import write


TIMES = [24,30,31,32,33,34,35,36,37,55,72,143]
MODES = ("old","new","repeat","sequence","high")


def validate(file,digest):
    doc = json.loads(checked(file,digest))
    project = file.resolve().parents[2]
    folder = file.parent
    require(doc["version"]==1 and doc["times"]==TIMES and
            re.fullmatch(r"gui-[0-9a-f]{32}", folder.name) and
            re.fullmatch(r"SleeveMapped_[0-9a-f]{12}",doc["stem"]) and
            json.loads((folder/"result.json").read_bytes())["ok"], "Incomplete run")
    proof = json.loads(checked(project/"data"/doc["stem"]/"applied.json",doc["receipt"]))
    checked(project/proof["scene"],proof["sceneSha256"])
    task = json.loads(checked(project/proof["task"],proof["taskSha256"]))
    original = json.loads(checked(project/task["baseline"],task["baselineSha256"]))
    for key,pin,record in (("old","before",original),("new","after",task)):
        reply = record["result"]
        require(reply["verified"] and reply["id"]==doc[key] and reply["batchSha256"]==doc[pin],
                "Changed package")
        root = project/"data"/"pyrrha"/"clipMaps"/doc[key]
        batch = json.loads(checked(root/"motion.json",doc[pin]))
        require(batch["review"]==reply["report"], "Changed batch")
        for t in TIMES:
            frame = batch["frames"][t-24]
            name = "normal.%04d.png"%(t-23)
            require(frame["frame"]==t and frame["normal"]["path"]==name==doc["samples"][str(t)]["image"],
                    "Changed frame")
            checked(root/name,frame["normal"]["sha256"])
    require(doc["witnesses"]==dict(arm=[592,622,3./56],corner=[622,652,55./56]) and
            doc["lights"]==dict(east=[-12,60,0],west=[-12,-60,0]) and
            doc["cm"]==5.5 and len(doc["files"])==2+len(TIMES)*4*len(MODES) and
            set(doc["files"])==set(doc["settling"]), "Wrong exposure or view")
    for row in doc["samples"].values():
        require(row["errorMm"]<.001 and row["maxNormalDifference"]<1.e-6 and set(row["poses"])==set(MODES)-{"high"} and
                row["poses"]["new"]==row["poses"]["old"]==row["poses"]["repeat"] and
                all(row["poses"]["sequence"][k]==row["poses"]["new"][k]
                    for k in ("points","normal","layout")), "Changed pose")
    return doc,project


def read(root,doc,key):
    history = doc["settling"][key]
    require(2<=len(history)<=6 and history[-1]==history[-2]==doc["files"][key],"Unstable frame")
    for i,stamp in enumerate(history):
        checked(root/"passes"/(key+"-%d.png"%i),stamp)
    raw = checked(root/(key+".png"),history[-1])
    with Image.open(BytesIO(raw)) as image:
        require(image.size==(doc["width"],doc["height"]), "Wrong viewport size")
        return np.asarray(image.convert("RGB"))


def stats(v):
    require(len(v)>0 and np.isfinite(v).all(),"Empty or invalid region")
    return dict(mean=float(np.mean(v)),p95=float(np.percentile(v,95)),max=float(np.max(v)),n=len(v))


def delta(a,b,where):
    d = np.abs(a[where].astype(float)-b[where])
    return dict(**stats(np.mean(d,axis=1)),changed=int(np.any(d!=0.,axis=1).sum()))


def bilinear(image,xy):
    q = xy-.5
    i = np.floor(q).astype(int)
    u,v = (q-i).T
    x,y = i.T
    return (image[y,x]*(1.-u)[:,None]+image[y,x+1]*u[:,None])*(1.-v)[:,None]+(
            image[y+1,x]*(1.-u)[:,None]+image[y+1,x+1]*u[:,None])*v[:,None]


def compare(doc,folder,bg,t,camera,light):
    key = "{}-{}-{}".format(t,camera,light)
    images = {mode:read(folder,doc,key+"-"+mode) for mode in MODES}
    masks = {mode:np.any(x!=bg,axis=2) for mode,x in images.items()}
    for mode,image in images.items():
        foreground = image[masks[mode]]
        require(len(foreground)>0 and np.ptp(foreground,axis=1).max()<=1 and
                np.ptp(foreground[:,0])>0, "Invalid gray reference or texture "+key+"-"+mode)
    require(all(np.array_equal(masks["new"],masks[k]) for k in ("old","repeat","sequence")),
            "Different silhouettes on the same mesh")
    meta = doc["samples"][str(t)]["cameras"][camera]
    a,mid,b = np.array(meta["pixels"])
    width,height = doc["width"],doc["height"]
    require(np.linalg.norm(mid-[width*.5,height*.5])<.25, "Changed aim")
    length = np.linalg.norm(b-a)
    factor = length/np.linalg.norm(np.diff(np.array(meta["track"])[[0,2],:2],axis=0))*.1
    require(abs(factor*10.*doc["cm"]-width)<.5,"Unexpected camera scale")
    v = (b-a)/length
    normal = np.array([-v[1],v[0]])
    y,x = np.ogrid[:height,:width]
    along = (x+.5-a[0])*v[0]+(y+.5-a[1])*v[1]
    across = (x+.5-a[0])*normal[0]+(y+.5-a[1])*normal[1]
    region = (np.abs(across)<=1.25*factor)&(along>0)&(along<length)
    joint = masks["new"]&masks["high"]
    stripe = joint&region
    require(stripe.sum()>100 and joint.sum()>1000,"Missing fabric")
    # Sample one screen pixel on each side, excluding the edge endpoints.
    steps = np.arange(2.,length-2.)[:,None]
    line = a+v*steps
    line = line[((line > 3.)&(line < [width-3,height-3])).all(axis=1)]
    for side in (-1,1):
        visible = bilinear(joint[:,:,None].astype(float),line+side*normal)
        line = line[visible[:,0]>.9999]
    require(len(line)>20,"Too few crossing samples")
    contrast = {}
    for mode,image in images.items():
        diff = bilinear(image,line+normal)-bilinear(image,line-normal)
        contrast[mode] = stats(np.mean(np.abs(diff),axis=1))
    def vs_high(area):
        return {name:delta(images[name],images["high"],area) for name in MODES[:-1]}
    return dict(key=key,frame=t,camera=camera,light=light,mmPixels=factor,
                lowHit=meta["lowHit"], highHit=meta["highHit"],
                coverage=float(stripe.sum()/region.sum()), pixels=meta["pixels"],
                across=contrast,band=vs_high(stripe),whole=vs_high(joint),
                changed=delta(images["old"],images["new"],stripe),
                sequence=delta(images["sequence"],images["new"],masks["new"]),
                repeated=delta(images["repeat"],images["new"],masks["new"]),
                visible=int(masks["new"].sum()), maskDifference=int((masks["high"]!=masks["new"]).sum()))

def summary(rows):
    result={}
    for field in ("across","band","whole"):
        old = np.array([r[field]["old"]["mean"] for r in rows])
        new = np.array([r[field]["new"]["mean"] for r in rows])
        diff = new-old
        trial = dict(pairs=len(rows),lower=int((diff<0).sum()),higher=int((diff>0).sum()),
                     old=float(old.mean()),new=float(new.mean()),
                     best=rows[int(diff.argmin())]["key"],bestChange=float(diff.min()),
                     worst=rows[int(diff.argmax())]["key"],worstChange=float(diff.max()))
        if field=="across":
            trial["high"]=float(np.mean([r[field]["high"]["mean"] for r in rows]))
        result[field]=trial
    return result


def run(file,digest):
    doc,project = validate(file,digest)
    folder = project/"images"/file.parent.name
    blank = read(folder,doc,"empty")
    require(np.all(blank==blank[0,0]) and np.array_equal(read(folder,doc,"last"),blank),"Background drift")
    rows=[]
    for t in TIMES:
        for camera in doc["witnesses"]:
            for light in doc["lights"]:
                rows.append(compare(doc,folder,blank[0,0],t,camera,light))
        print(t,rows[-1]["key"],rows[-1]["repeated"]["max"],flush=True)
    groups = {k:summary([r for r in rows if k in (r["camera"],r["light"])])
              for k in ("arm","corner","east","west")}
    report = dict(version=1,source=file.parent.name,sha256=digest,frames=TIMES,
                  width=doc["width"],height=doc["height"],before=doc["before"],after=doc["after"],
                  count=len(doc["files"]),draws=sum(map(len,doc["settling"].values())),
                  rows=rows,all=summary(rows),groups=groups)
    out = project/"data"/("sleeve-screen-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name,write(out/"scores.json",report))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("file",type=Path)
    p.add_argument("digest")
    run(**vars(p.parse_args()))
