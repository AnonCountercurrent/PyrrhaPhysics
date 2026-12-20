"""Scan, render and independently replay a clip with no Maya or GPU dependency."""
from copy import deepcopy
import json
from pathlib import Path
import struct
import subprocess
import zlib
import sys
from uuid import uuid4
from zlib import crc32

from bake_contract import call, digest, temporary
from bake_worker import invoke
from clip_receiver import prepare

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Core"))
from pose_files import decode


def submit(worker, producer, probe, project, first=-1, size=32, texture=None):
    snapshot, clip, manifest=prepare(worker,producer,project,first=first,size=size,texture=texture)
    key=uuid4().hex
    stamp=call(probe,"create",project,key,clip,manifest)
    return snapshot, clip, key, stamp


def check(baker,worker,producer,probe,project):
    base=project/"data"/"pyrrha"
    maps=base/"clipMaps"
    snap,clip,key,stamp=submit(worker,producer,probe,project)
    source=base/"clipReceivers"/key
    before={f.name:digest(f.read_bytes()) for f in source.iterdir()}
    args=["--project",str(project),"--receiver",key,"--expect",stamp]
    inspect=[baker,"inspect-motion",*args]
    report,steps=invoke(inspect)
    assert not report["verified"] and not maps.exists()
    assert [v["frame"] for v in steps if v["phase"]=="inspectingMotion"]==[-1,0,1]
    summary=report["report"]
    assert summary["mapping"]["covered"]==1024 and summary["mapping"]["cells"]==2
    assert summary["count"]==3 and summary["uncompressedBytes"]==3*13*1024
    assert summary["receiverSha256"]==stamp and summary["clipId"]==clip
    assert summary["texture"]["bits"]==16 and summary["normalChannels"]==["tangent","bitangent","normal"]
    assert summary["snapshotId"]==snap.name and summary["deviationBytes"]==12288
    invoke(inspect[:-1]+["0"*64],1)
    invoke(inspect+["--request","../bad"],1)
    invoke(inspect[:5]+["../"+key]+inspect[6:],1)
    task=uuid4().hex
    render=[baker,"render-motion",*args,"--id",task,"--review",report["reviewSha256"]]
    invoke(render[:-1]+["0"*64],1)
    assert not list(maps.iterdir())
    marker=source/"cancel.request"
    marker.touch()
    invoke(render,2)
    assert invoke(inspect+["--request",uuid4().hex])[0]==report
    marker.unlink()
    stream=source/"receiver.bin"
    saved=stream.read_bytes()
    stream.write_bytes(saved[:-1]+bytes([saved[-1]^1]))
    bad,events=invoke(render,1)
    assert events[-1]["frame"]==1 and "checksum" in bad["message"]
    stream.write_bytes(saved)
    assert not list(maps.iterdir())

    saved_dir=maps/(".old-"+task+".partial")
    saved_dir.mkdir()
    (saved_dir/"test.txt").write_bytes(b"keep")
    done,events=invoke(render)
    assert done["report"]==summary and not done["verified"] and done["id"]==task
    assert events[-1]["phase"]=="publishingMotion"
    invoke(render,1)
    out=maps/task
    path=out/"motion.json"
    side=out/"motion.sha256"
    manifest=path.read_bytes()
    sha=done["batchSha256"]
    lookup=[baker,"inspect-motion-index","--project",str(project),"--id",task,"--batch",sha]
    header=subprocess.run(lookup,capture_output=True,check=True,timeout=15)
    assert json.loads(header.stdout)==dict(report,phase="summary",id=task,batchSha256=sha)
    invoke(lookup[:-1]+["0"*64],1)
    invoke(lookup[:-3]+["../"+task,"--batch",sha],1)
    invoke(lookup+["--request",uuid4().hex],1)
    assert digest(manifest)==sha and side.read_bytes()==(sha+"\n").encode()
    assert done["bytes"]==sum(f.stat().st_size for f in out.iterdir())
    index=json.loads(manifest)
    assert index["review"]==summary and index["reviewSha256"]==report["reviewSha256"]
    for v in (dict(index,review=dict(summary,count=9)),dict(index,id=uuid4().hex),
              dict(index,reviewSha256="e"*64),dict(index,frames=[])):
        bogus=json.dumps(v,separators=(",",":")).encode()
        path.write_bytes(bogus)
        side.write_bytes((digest(bogus)+"\n").encode())
        invoke(lookup[:-1]+[digest(bogus)],1)
    path.write_bytes(manifest)
    side.write_bytes((sha+"\n").encode())
    for i,row in enumerate(index["frames"]):
        assert row["frame"]==i-1 and row["fileFrame"]==i+1
        for channel in ("normal","risk","deviation"):
            entry=row[channel]
            name=channel+(".%04d."%(i+1))+("f32" if channel=="deviation" else "png")
            data=(out/name).read_bytes()
            assert name==entry["path"] and len(data)==entry["bytes"] and digest(data)==entry["sha256"]
            if channel=="deviation":
                assert len(data)==4096
            else:
                raw=decode(data,32,32,entry["bitsPerChannel"])
                assert digest(raw)==entry["decodedSha256"]
                if channel=="normal":
                    assert raw==struct.pack("<3H",13107,32768,58982)*1024
                else:
                    assert raw[::3]==bytes([255])*1024 and not any(raw[1::3])

    verify=[baker,"verify-motion",*args,"--id",task,"--batch",sha]
    proof,events=invoke(verify)
    assert proof==dict(done,verified=True)
    assert [v["frame"] for v in events if v["phase"]=="checkingMotion"]==[-1,0,1]
    assert [v["completed"] for v in events if v["phase"]=="checkingFit"]==[0,1,2,3]
    assert events[-1]["phase"]=="verifiedMotion"
    invoke(verify[:-1]+["1"*64],1)
    nonce=uuid4().hex
    marker=source/("cancel-"+nonce+".request")
    marker.touch()
    invoke(verify+["--request",nonce],2)
    marker.unlink()
    for file in out.iterdir():
        data=file.read_bytes()
        file.write_bytes(data[:-2])
        invoke(verify,1)
        file.write_bytes(data)
    extra=out/"normal.0004.png"
    extra.write_bytes(b"x")
    invoke(verify,1)
    extra.unlink()

    def modified(doc):
        raw=(json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode()
        path.write_bytes(raw)
        side.write_bytes((digest(raw)+"\n").encode())
        return invoke(verify[:-1]+[digest(raw)],1)[0]["message"]

    for field,value in (("frame",0),("fileFrame",0),("stats",{})):
        moved=deepcopy(index)
        moved["frames"][0][field]=value
        modified(moved)
    corrupt=deepcopy(index)
    corrupt["frames"][0]["normal"]["path"]="../normal.png"
    modified(corrupt)
    file=out/"normal.0001.png"
    data=file.read_bytes()
    # Change PNG container metadata or depth and recompute the file hashes.
    fake=(out/"risk.0001.png").read_bytes()
    chunk=b"gAMA"+struct.pack(">I",45455)
    gamma=data[:33]+struct.pack(">I",4)+chunk+struct.pack(">I",crc32(chunk))+data[33:]
    for replacement,why in ((gamma,"Unexpected clip PNG chunk"),(fake,"Invalid clip PNG header"),
                            (data+b"x","trailing bytes")):
        changed=deepcopy(index)
        file.write_bytes(replacement)
        item=changed["frames"][0]["normal"]
        item.update(bytes=len(replacement),sha256=digest(replacement))
        msg=modified(changed)
        assert why in msg or "Expected non-interlaced" in msg,msg
    for pos in (30,len(data)-13,len(data)-1):
        damaged=bytearray(data)
        damaged[pos]^=1
        file.write_bytes(damaged)
        changed=deepcopy(index)
        changed["frames"][0]["normal"]["sha256"]=digest(damaged)
        assert "chunk checksum mismatch" in modified(changed)
    file.write_bytes(data)

    # Preserve image dimensions and depth. Change every encoded risk flag
    # and update the supplied image hashes.
    risk=out/"risk.0001.png"
    old=risk.read_bytes()

    def png_part(name,payload):
        chunk=name+payload
        return struct.pack(">I",len(payload))+chunk+struct.pack(">I",crc32(chunk))

    pixels=bytes(3*32)
    substitute=old[:33]+png_part(b"IDAT",zlib.compress((b"\0"+pixels)*32))+png_part(b"IEND",b"")
    assert decode(substitute,32,32,8)==bytes(3*1024)
    changed=deepcopy(index)
    risk.write_bytes(substitute)
    changed["frames"][0]["risk"].update(bytes=len(substitute),sha256=digest(substitute),
                                        decodedSha256=digest(bytes(3*1024)))
    assert "recomputed pixel values" in modified(changed)
    risk.write_bytes(old)
    path.write_bytes(manifest)
    side.write_bytes((sha+"\n").encode())
    assert invoke(verify)[0]==proof
    assert set(maps.iterdir())=={out,saved_dir} and (saved_dir/"test.txt").read_bytes()==b"keep"
    assert before=={f.name:digest(f.read_bytes()) for f in source.iterdir()}

    # Start at a positive offset within the same snapshot layout.
    texture=dict(bits=8,invertGreen=True,deviationMm=.25,padding=0,width=24,height=33)
    _,_,key,pin=submit(worker,producer,probe,project,first=0,texture=texture)
    subset=["--project",str(project),"--receiver",key,"--expect",pin]
    other=invoke([baker,"inspect-motion",*subset])[0]
    assert other["report"]["count"]==2 and other["report"]["texture"]==texture
    assert other["report"]["normalChannels"][1]=="negativeBitangent"
    invoke([baker,"verify-motion",*subset,*verify[-4:]],1)
    dest=uuid4().hex
    result=invoke([baker,"render-motion",*subset,"--id",dest,"--review",other["reviewSha256"]])[0]
    assert invoke([baker,"verify-motion",*subset,"--id",dest,"--batch",result["batchSha256"]])[0]["verified"]

    start=(maps/dest/"normal.0001.png").read_bytes()
    assert decode(start,24,33,8)==bytes([51,128,230])*(24*33)
    assert (maps/dest/"deviation.0002.f32").stat().st_size==4*24*33

    # Interrupt after receiving live progress. Late cancellation must leave
    # existing receipts and this orphaned staging directory intact.
    _,_,active,dig=submit(worker,producer,probe,project,size=512)
    src=["--project",str(project),"--receiver",active,"--expect",dig]
    review=invoke([baker,"inspect-motion",*src])[0]["reviewSha256"]
    nonce=uuid4().hex
    target=uuid4().hex
    marker=base/"clipReceivers"/active/("cancel-"+nonce+".request")
    args=[baker,"render-motion",*src,"--id",target,"--review",review,"--request",nonce]
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        while True:
            item=json.loads(proc.stdout.readline())
            if item["phase"]=="renderingMotion":
                marker.touch()
                break
        remaining,err=proc.communicate(timeout=25)
        assert proc.returncode==2 and json.loads(remaining.splitlines()[-1])["phase"]=="cancelled",err
    marker.unlink()
    assert set(maps.iterdir())=={out,saved_dir,maps/dest}

    # Make an internally consistent test capture from a clip claiming a
    # different computation build. Only a fresh fit can detect this change.
    _,clip,original=prepare(worker,producer,project)
    path=base/"fitClips"/clip/"clip.json"
    cl=path.read_bytes()
    phrase=b'"toolVersion":"'
    pos=cl.index(phrase)+len(phrase)
    altered=cl[:pos]+b"test-"+cl[pos:]
    assert digest(cl)==original
    path.write_bytes(altered)
    path.with_suffix(".sha256").write_bytes((digest(altered)+"\n").encode())
    key=uuid4().hex
    stamp=call(probe,"create",project,key,clip,digest(altered))
    src=["--project",str(project),"--receiver",key,"--expect",stamp]
    review=invoke([baker,"inspect-motion",*src])[0]["reviewSha256"]
    dest=uuid4().hex
    issued=invoke([baker,"render-motion",*src,"--id",dest,"--review",review])[0]
    assert not issued["verified"]
    bad,events=invoke([baker,"verify-motion",*src,"--id",dest,"--batch",issued["batchSha256"]],1)
    assert "differs on independent replay" in bad["message"] and events[-1]["phase"]=="checkingFit"
    assert (maps/dest/"motion.json").is_file()


if __name__=="__main__":
    from bake_seams import check as cuts
    for test in (check, cuts):
        with temporary(sys.argv[5]) as root:
            test(*sys.argv[1:5],Path(root))
