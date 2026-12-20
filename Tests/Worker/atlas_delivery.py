"""Verify atomic atlas publication, independent use and rejection of mixed records."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from atlas_worker import inspect, source, selection, seal
from bake_contract import digest, temporary
from bake_worker import invoke


def arguments(exe,path,stamp,review):
    return [exe,"publish-atlas","--input",str(path),"--expect",stamp,"--review",review]


def verify(exe,folder,stamp):
    return [exe,"verify-atlas","--input",str(folder/"atlas.json"),"--expect",stamp]


def fingerprints(folder):
    return {path.name:digest(path.read_bytes()) for path in folder.iterdir() if path.is_file()}


def tamper(exe,folder,expected):
    for name in ("atlas.json","atlas.sha256","layers.bin"):
        file=folder/name
        saved=file.read_bytes()
        for body in (b"",saved[:-1],saved+b"\0",saved[:-1]+bytes([saved[-1]^1])):
            file.write_bytes(body)
            invoke(verify(exe,folder,expected),1)
        file.write_bytes(saved)
    file=folder/"atlas.json"
    saved=file.read_bytes()
    original=json.loads(saved)

    def reject(data,marker):
        answer=invoke(verify(exe,folder,seal(file,data)),1)[0]
        assert marker in answer["message"],answer

    reject(dict(original,version=2),"Unsupported")
    reject(dict(original,contract=dict(original["contract"],file="../layers.bin")),"Unsupported")
    reject(dict(original,reviewSha256="0"*64),"review")
    # Reseal both the report and manifest. These small test values use
    # identical compact JSON spellings in Python and the native worker.
    def change(edit,reason):
        doc=json.loads(saved)
        report=doc["report"]
        edit(report)
        raw=json.dumps(report,sort_keys=True,separators=(",",":")).encode()
        doc["reviewSha256"]=digest(raw)
        reject(doc,reason)

    change(lambda r:r.update(covered=17),"footprint")
    change(lambda r:r.update(archiveBytes=2**35),"too large")
    change(lambda r:r.update(regions=["test","test"]),"region")
    change(lambda r:r.update(archiveSha256="a"*64),"checksum")
    change(lambda r:r["poses"][1]["rotation"].update(nearAntipode=4),"rotation")
    change(lambda r:r["poses"][0].update(normalSha256="a"*64),"neutral")
    change(lambda r:r["material"]["texture"].update(width=16),"material")
    change(lambda r:r["poses"][1].update(name="Neutral"),"Duplicate")
    change(lambda r:r.update(distinctNodes=True),"identity")
    assert seal(file,saved)==expected


def deliver(exe,core,root):
    refs=source(exe,core,root,32)
    path,doc=selection(root,refs,refs)
    stamp=seal(path,doc)
    review=invoke(inspect(exe,path,stamp))[0]
    cmd=arguments(exe,path,stamp,review["reviewSha256"])
    output=path.parent/"atlas"
    old=path.parent/".atlas-old.partial"
    old.mkdir()
    keep=old/"keep"
    keep.write_bytes(b"intact")
    for args in (cmd[:-2],cmd[:-1]+["a"*64],cmd[:-3]+["c"*64]+cmd[-2:]):
        invoke(args,1)
        assert not output.exists() and not (path.parent/".atlas.lock").exists()
    result,events=invoke(cmd)
    assert events[-1]["phase"]=="publishingAtlas"
    assert result["report"]==review["report"] and result["reviewSha256"]==review["reviewSha256"]
    expected=result["atlasSha256"]
    files=fingerprints(output)
    assert set(files)=={"atlas.json","atlas.sha256","layers.bin"}
    assert files["atlas.json"]==expected and files["layers.bin"]==result["report"]["archiveSha256"]
    assert str(root).encode() not in (output/"atlas.json").read_bytes()
    assert invoke(verify(exe,output,expected))[0]==result
    assert "published" in invoke(cmd,1)[0]["message"]
    assert files==fingerprints(output) and keep.read_bytes()==b"intact"
    assert list(path.parent.glob(".atlas-*.partial"))==[old]
    other=shutil.copytree(output,root/"export \u957f\u8896")
    # Hide the fixture's cache output in this temporary project.
    positions=root/"cache"/"pyrrha"/"contract"/"output"/"positions.bin"
    missing=positions.with_suffix(".missing")
    positions.rename(missing)
    try:
        invoke(inspect(exe,path,stamp),1)
        assert invoke(verify(exe,other,expected))[0]==result
    finally:
        missing.rename(positions)
    tamper(exe,other,expected)
    assert files==fingerprints(other) and invoke(verify(exe,other,expected))[0]==result
    assert files==fingerprints(output)


def cancel(exe,core,root):
    refs=source(exe,core,root,1024,flip=True)
    path,doc=selection(root,refs,refs)
    stamp=seal(path,doc)
    review=invoke(inspect(exe,path,stamp))[0]
    cmd=arguments(exe,path,stamp,review["reviewSha256"])
    key=uuid.uuid4().hex
    marker=path.parent/("cancel-"+key+".request")
    blocked=False
    with subprocess.Popen(cmd+["--request",key],stdout=subprocess.PIPE) as job:
        for line in job.stdout:
            event=json.loads(line)
            if event["phase"]=="mapping":
                assert "active" in invoke(cmd,1)[0]["message"]
                blocked=True
            if event["phase"]=="verifyingAtlas" and event["completed"]==0:
                assert len(list(path.parent.glob(".atlas-*.partial/layers.bin")))==1
                marker.touch()
        assert blocked and job.wait(timeout=30)==2 and event["phase"]=="cancelled"
    assert marker.is_file() and not (path.parent/"atlas").exists()
    assert not list(path.parent.glob(".atlas*"))
    result=invoke(cmd+["--request",uuid.uuid4().hex])[0]
    assert invoke(verify(exe,path.parent/"atlas",result["atlasSha256"]))[0]==result


if __name__=="__main__":
    with temporary(sys.argv[3]) as directory:
        deliver(sys.argv[1],sys.argv[2],Path(directory))
        cancel(sys.argv[1],sys.argv[2],Path(directory))
