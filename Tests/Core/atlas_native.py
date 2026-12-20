"""Independent comparison of signed atlas weights, padding, endpoints and blends."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from time import perf_counter
from uuid import uuid4

import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.spatial.transform import Rotation

from pose_decode import angle,stats
from sleeve_catalog import SAMPLES,require
from sleeve_fields import Field
from sleeve_rotation import unit,decode,compress,expand,rotate,length,compact_axes
from sleeve_sweep import model_from


def cases(field):
    points = {k:SAMPLES[k] for k in field.names}
    points.update(Compound=[84.,22.,15.],Edge=[120.,32.,32.],Falloff=[128.,19.,8.],
                  Beyond=[140.,22.,9.])
    return {n:dict(angles=list(v),table=field.model.driver.blend(v,np.eye(3)).factors[:,1:].tolist())
            for n,v in points.items()}


def invoke(probe,field,folder,tests):
    data = folder/"input.bin"
    out = folder/"result.bin"
    with data.open("xb") as stream:
        stream.write(struct.pack("<II",len(field.names)-1,len(tests)))
        stream.write(field.model.regions.astype("<f8").tobytes())
        for image in field.images:
            stream.write(image.astype("<u2").tobytes())
        for row in tests.values():
            stream.write(np.asarray(row["table"],"<f8").tobytes())
    command = [str(probe),str(field.s.folder/"snapshot.json"),str(data),str(out)]
    native = subprocess.run(command,capture_output=True,timeout=120)
    require(native.returncode==0,repr(native.stderr))
    lines = native.stdout.decode().splitlines()
    start,pack = map(float,lines[0].split())
    require(len(lines)==1+len(tests),"Incomplete trials")
    for row,line in zip(tests.values(),lines[1:]):
        seconds,back,long = line.split()
        row.update(nativeSeconds=float(seconds),back=int(back),overPi=int(long))
    return out,dict(setup=start,pack=pack,inputHash=sha256(data.read_bytes()).hexdigest())


def owners(valid,radius):
    squared = np.rint(distance_transform_edt(~valid)**2).astype(int)
    area = valid.astype("u1")
    area[(squared>0)&(squared<=radius*radius)] = 2
    y,x = np.nonzero(area==2)
    expected = squared[y,x]
    h,w = valid.shape
    # Choose minimum global address among all equidistant covered centers.
    best = np.full(len(y),h*w)
    for dy in range(-radius,radius+1):
        for dx in range(-radius,radius+1):
            k = np.flatnonzero(expected==dx*dx+dy*dy)
            if not len(k):
                continue
            row,col = y[k]+dy,x[k]+dx
            active = (row>=0)&(col>=0)&(row<h)&(col<w)
            k = k[active]
            pos = row[active]*w+col[active]
            best[k] = np.minimum(best[k],np.where(valid.ravel()[pos],pos,w*h))
    require((best<h*w).all(),"Missing padding reference")
    return area,best


def read(path,field,tests):
    area,donors = owners(field.valid,field.s.meta["texture"]["padding"])
    h,w = area.shape
    empty,padded = area==0,area==2
    ref = np.unravel_index(donors,area.shape)
    offset = 0

    def block(dtype,shape):
        nonlocal offset
        v = np.memmap(path,mode="r",dtype=dtype,offset=offset,shape=shape)
        offset+=v.nbytes
        return v

    require(np.array_equal(block("u1",(h,w)),area) and
            np.array_equal(block("<u4",(len(donors),)),donors),"Changed coverage or donors")
    masks = block("<u2",(h,w,2))
    require(masks.sum(axis=2).max()<=65535 and not masks[empty].any() and
            np.array_equal(masks[padded],masks[ref]),"Invalid stored masks")
    layers = []
    for name in field.names[1:]:
        codes = block("<i2",(h,w,2))
        flags = block("u1",(h,w))
        require(not codes[empty].any() and not flags[~field.valid].any() and
                np.array_equal(codes[padded],codes[ref]),"Incorrect layer padding "+name)
        layers.append((codes,flags))
    size = offset+field.images[0].nbytes
    output = {}
    for name,item in tests.items():
        image = block("<u2",(h,w,3))
        require(np.all(image[empty]==[32768,32768,65535]) and
                np.array_equal(image[padded],image[ref]),"Incorrect output padding "+name)
        require(np.sum(image[:,:,2][field.valid]<32768)==item["back"],"Decoded Z count")
        if name in ("Neutral","Beyond"):
            require(np.array_equal(image,field.images[0]),"Incorrect neutral restore")
        item["rgbSha256"]=sha256(image).hexdigest()
        output[name]=image
    require(offset==path.stat().st_size,"Unconsumed output bytes")
    return masks,layers,output,dict(covered=field.count,blank=int(empty.sum()),padded=len(donors),
                                    bytes=size,donorBytes=len(donors)*4,maskBytes=masks.nbytes)


def compare(field,tests,masks,layers,output):
    errors = {name:[] for name in tests}
    details = {name:dict(maxChannel=0,overPi=0,oneCode=0) for name in tests}
    deviations = []
    riskCount = np.zeros((len(layers),4),dtype=int)
    for y,x,lo,b,_,_ in field.chunks():
        raw,logs,poles = field.relative(y,x)
        region = field.regions(lo,b)
        rs = masks[y,x].astype(float)/65535
        local = np.column_stack([rs,1.-rs.sum(axis=1)])
        deviations.append(abs(region-local).max(axis=1))
        base = raw[:,0]
        codes = np.stack([a[y,x] for a,_ in layers],axis=1)
        flags = np.stack([r[y,x] for _,r in layers],axis=1)
        expected = compress(logs[:,1:],base[:,None],16)
        require(np.array_equal(codes,expected),"Different rotation codes")
        rotation = expand(codes,base[:,None])
        ref = rotate(rotation,base[:,None])
        back = raw[:,1:,2]<=0
        test = np.stack([back,length(logs[:,1:])>np.radians(170),poles[:,1:],
                         (ref[:,:,2]<=0)!=back],axis=-1)
        riskCount+=test.sum(axis=0)
        require(np.array_equal(test@np.array([1,2,4,8]),flags),"Layer risk mismatch")
        for name,row in tests.items():
            # Derive the continuous full-precision response independently of the tables.
            blend = field.model.driver.blend(row["angles"],region)
            exact = rotate(np.einsum("ni,nij->nj",blend.factors,logs),base)
            table = np.asarray(row["table"])
            require(np.max(abs(blend.factors[:,1:]-region@table))<1.e-9,"Different driver")
            total = np.einsum("ni,nij->nj",local@table,rotation)
            direction = Rotation.from_rotvec(total).apply(base)
            rgb = np.floor((np.clip(direction,-1.,1.)+1.)*32767.5+.5).astype("i4")
            if field.green:
                rgb[:,1]=65535-rgb[:,1]
            rgb[~np.any(total,axis=-1)] = field.images[0][y,x][~np.any(total,axis=-1)]
            sample = output[name][y,x]
            delta = abs(rgb-sample)
            require(delta.max()<=1,"Invalid decoded pixel "+name)
            rec = details[name]
            rec["maxChannel"]=max(rec["maxChannel"],int(delta.max()))
            rec["oneCode"]+=int((delta>0).any(axis=1).sum())
            rec["overPi"]+=int((length(total)>np.pi).sum())
            errors[name].append(angle(decode(sample,field.green),exact))
    for name,row in tests.items():
        info = details[name]
        require(row["overPi"]==info["overPi"],"Missing long rotation")
        row.update(**info,errorDeg=stats(np.concatenate(errors[name])))
    dev = stats(np.concatenate(deviations))
    require(dev["max"]<1.01/65535,"Region masks changed")
    return dict(maxRegionComponent=dev,risks=riskCount.tolist())


def filtering(field,layers):
    faces = field.lookup[0]
    rows,cols = np.nonzero((faces[:,:-1]>=0)&(faces[:,:-1]==faces[:,1:]))
    y,x = rows[::5],cols[::5]
    a,b = [decode(field.images[0][y,x+i],field.green) for i in (0,1)]
    change = np.argmin(abs(a),axis=1)!=np.argmin(abs(b),axis=1)
    middle = unit(a+b)
    u,v = compact_axes(middle)
    report = dict(points=len(y),differentFrameChoice=int(change.sum()))
    require(change.any(),"Missing coordinate chart change")
    for name,(codes,_) in zip(field.names[1:],layers):
        left,right = codes[y,x],codes[y,x+1]
        good = unit(rotate(expand(left,a),a)+rotate(expand(right,b),b))
        mean = (left.astype(float)+right)*(.5*np.pi/32767.)
        wrong = rotate(u*mean[:,:1]+v*mean[:,1:],middle)
        err = angle(good,wrong)
        i = err.argmax()
        report[name] = dict(all=stats(err),changed=stats(err[change]),gt10=int((err>10.).sum()),
                            worst=[int(x[i]),int(y[i])])
    return report


def run(probe,study,digest,partial=False):
    start = perf_counter()
    project,bank,model = model_from(study,digest,partial,geometry="torso")
    field = Field(bank,model)
    folder = project/"data"/("sleeve-atlas-"+uuid4().hex[:8])
    folder.mkdir()
    tests = cases(field)
    out,native = invoke(probe,field,folder,tests)
    print(folder.name,native,flush=True)
    masks,layers,output,storage = read(out,field,tests)
    report = compare(field,tests,masks,layers,output)
    spatial = filtering(field,layers)
    result = dict(version=1,controls=field.names,complete=bank.complete,studySha256=digest,
                  bankSha256=bank.key,probeSha256=sha256(probe.read_bytes()).hexdigest(),
                  rawSha256=sha256(out.read_bytes()).hexdigest(),native=native,layout=storage,
                  check=report,tests=tests,filtering=spatial,seconds=perf_counter()-start)
    path = folder/"atlas.json"
    with path.open("x",encoding="utf-8") as f:
        json.dump(result,f,allow_nan=False,indent=2)
    for name,row in tests.items():
        print(name,row["maxChannel"],row["oneCode"],round(row["errorDeg"]["max"],6),row["nativeSeconds"])
    print(folder.name,sha256(path.read_bytes()).hexdigest(),round(result["seconds"],3))


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("probe",type=Path)
    args.add_argument("study",type=Path)
    args.add_argument("digest")
    args.add_argument("--partial",action="store_true")
    run(**vars(args.parse_args()))
