"""Exercise receiver-only captures in an isolated Unicode Maya project."""
from copy import deepcopy
import json
from pathlib import Path
import struct
import sys
from uuid import uuid4

from bake_contract import call, digest, generate, sealed, temporary
from fit_clip import invoke


def prepare(worker, producer, project, first=-1, legacy=False, reject=False, size=32, texture=None,
            fixture=None):
    folder, stamp = generate(producer, project, size)
    if texture or fixture:
        index=folder/"snapshot.json"
        doc=json.loads(index.read_bytes())
        doc["texture"].update(texture or {})
        if fixture:
            fixture(folder, doc)
        sealed(folder,doc)
        stamp=digest(index.read_bytes())
    request = dict(schemaVersion=2, firstFrame=first, lastFrame=1, refinement="bind-area",
                   locked=[], clearanceMm=1., budgetMm=80., maximumP95Mm=25., maxCorrectionMm=1.5)
    if legacy:
        request.update(schemaVersion=1)
        del request["maxCorrectionMm"]
    if reject:
        request.update(locked=[0,1,2,3], maximumP95Mm=5.)
    task = uuid4().hex
    args = ["--input", str(folder/"snapshot.json"), "--expect", stamp, "--id", task]
    proof = invoke([worker,"fit-clip",*args], request)
    manifest = proof["manifestSha256"]
    assert proof["accepted"] == (not reject)
    replay = invoke([worker,"verify-clip",*args,"--manifest",manifest])
    assert replay == dict(proof,verified=True)
    return folder, task, manifest


def check(worker, producer, probe, project):
    base = project/"data"/"pyrrha"
    captures = base/"clipReceivers"
    original, task, manifest = prepare(worker,producer,project)
    clip = base/"fitClips"/task
    key = uuid4().hex
    folder = captures/key
    create = (probe,"create",project,key,task,manifest)
    call(probe,"abort",*create[2:])
    assert not list(captures.iterdir())
    call(*create[:-1],"0"*64,reject=True)
    call(probe,"create",project,"../bogus",task,manifest,reject=True)
    for mode in (dict(legacy=True),dict(reject=True)):
        _,bad,dig = prepare(worker,producer,project,**mode)
        call(probe,"create",project,key,bad,dig,reject=True)
    assert not list(captures.iterdir())
    stamp = call(*create)
    call(*create,reject=True)
    assert list(captures.iterdir())==[folder]
    check_args = (probe,"check",project,key)
    call(*check_args,stamp)
    call(*check_args,"0"*64,reject=True)
    # A new manifest digest does not make an inconsistent high source acceptable.
    clip_doc = clip/"clip.json"
    clip_side = clip/"clip.sha256"
    saved_clip = clip_doc.read_bytes()
    marker = b'"sourceSha256":"'
    pos = saved_clip.index(marker) + len(marker)
    payload = saved_clip[:pos] + b"0"*64 + saved_clip[pos+64:]
    clip_doc.write_bytes(payload)
    clip_side.write_bytes((digest(payload)+"\n").encode())
    err = call(probe,"abort",project,uuid4().hex,task,digest(payload),reject=True)
    assert b"original position streams disagree" in err, err
    clip_doc.write_bytes(saved_clip)
    clip_side.write_bytes((manifest+"\n").encode())
    call(probe,"check",project,"../"+key,stamp,reject=True)
    assert {f.name for f in folder.iterdir()}=={"receiver.bin","receiver.json","receiver.sha256"}
    index = folder/"receiver.json"
    side = folder/"receiver.sha256"
    data = folder/"receiver.bin"
    header = index.read_bytes()
    doc = json.loads(header)
    assert digest(header)==stamp and side.read_bytes()==(stamp+"\n").encode()
    raw = data.read_bytes()
    records = doc["samples"]
    assert doc["id"]==key and doc["clipSha256"]==manifest and doc["clipId"]==task
    assert doc["snapshotSha256"]==digest((original/"snapshot.json").read_bytes())
    assert doc["template"]["shapeId"]=="receiver"
    assert doc["bytesPerFrame"]==316 and len(raw)==3*316
    fitted = (clip/"points.bin").read_bytes()
    for i,record in enumerate(records):
        block=raw[316*i:316*(i+1)]
        assert record==dict(frame=i-1,sha256=digest(block))
        assert struct.unpack_from("<i",block)[0]==i-1
        assert struct.unpack_from("<12d",block,4)==struct.unpack_from("<12f",fitted,48*i)
        assert struct.pack("<3f",.6,0,.8)*6==block[100:172]
        assert struct.pack("<3f",.8,0,-.6)*6==block[172:244]
        assert struct.pack("<3f",0,1,0)*6==block[244:]
    for path in (index,side,data,original/"poses.bin",original/"layout.bin",original/"snapshot.json",
                 clip/"points.bin",clip/"original.bin",clip/"clip.json",clip/"substeps.bin"):
        saved=path.read_bytes()
        for value in (saved[:-1],saved+b"x",saved[:-1]+bytes([saved[-1]^1])):
            path.write_bytes(value)
            call(*check_args,stamp,reject=True)
        path.write_bytes(saved)

    def reseal(changed, expect):
        body=(json.dumps(changed,sort_keys=True,separators=(",",":"))+"\n").encode()
        index.write_bytes(body)
        side.write_bytes((digest(body)+"\n").encode())
        error=call(*check_args,digest(body),reject=True)
        assert expect in error,error

    assert header==(json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode()
    reseal(dict(doc,extra=[[[[[[[[[[1]]]]]]]]]]),b"nesting too deep")
    for bad in (dict(previewId="receiver"),dict(readerId="preview"),dict(readerId="../../reader")):
        reseal(dict(doc,**bad),b"review")
    for bad in (dict(first=0),dict(snapshotId=uuid4().hex),dict(substeps=1),dict(version=1.0),
                dict(bytesPerFrame=317),dict(samples=records[::-1]),dict(extra=True)):
        reseal(dict(doc,**bad),b"inconsistent")
    reseal(dict(doc,samples=records[:-1]),b"sample count")
    for pos,code,value,msg in ((0,"i",1,b"Incorrect receiver frame"),(4,"d",.001,b"differs from fit"),
                               (100,"f",float("nan"),b"Invalid receiver normal"),
                               (248,"f",-1.,b"mixed-handed")):
        edited=bytearray(raw)
        struct.pack_into("<"+code,edited,pos,value)
        data.write_bytes(edited)
        bad=deepcopy(doc)
        bad["samples"][0]["sha256"]=digest(edited[:316])
        reseal(bad,msg)
    data.write_bytes(raw)
    index.write_bytes(header)
    side.write_bytes((stamp+"\n").encode())
    call(*check_args,stamp)
    # A slice with an offset in the original snapshot.
    _,short,pin=prepare(worker,producer,project,first=0)
    short_id=uuid4().hex
    short_sha=call(probe,"create",project,short_id,short,pin)
    call(probe,"check",project,short_id,short_sha)
    assert not list(captures.glob(".partial-*"))


if __name__=="__main__":
    with temporary(sys.argv[4]) as root:
        check(*sys.argv[1:4],Path(root))
