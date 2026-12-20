"""Test signed atlas mixing, linear PNGs and recomputed portable checks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from atlas_delivery import arguments, fingerprints
from atlas_worker import inspect, source, selection, seal
from bake_contract import digest, temporary
from bake_worker import invoke

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Core"))
from pose_files import decode


def setup(exe,core,root,size,green):
    item=source(exe,core,root,size,flip=green)
    path,choice=selection(root,item,item)
    stamp=seal(path,choice)
    info=invoke(inspect(exe,path,stamp))[0]
    ready=invoke(arguments(exe,path,stamp,info["reviewSha256"]))[0]
    atlas=path.parent/"atlas"/"atlas.json"
    token=uuid.uuid4().hex
    task=root/"data"/"pyrrha"/"mixes"/token/"mix.json"
    task.parent.mkdir(parents=True)
    weights=[[[0,0],[0,0]],[[1,0],[0,1]],[[0,8],[0,8]],[[0,0],[0,0]]]
    samples=[dict(frame=t,coefficients=w) for t,w in zip([-7,0,3,14],weights)]
    request=dict(format="pyrrha.normalMix",version=1,id=token,atlasSha256=ready["atlasSha256"],
                 layers=["Bend","Raise"],neutral="Neutral",regions=choice["regions"],samples=samples)
    return task,request,atlas,ready["report"]


def command(exe,task,stamp,atlas,verify=False):
    return [exe,"verify-mix" if verify else "mix-atlas","--input",str(task),
            "--expect",stamp,"--atlas",str(atlas)]


def check(exe,core,root):
    task,request,atlas,source_report=setup(exe,core,root,32,True)
    target=task.parent/"textures"
    batch=request["samples"]
    for changes in (dict(version=2), dict(version=3, naming="sequence"), dict(naming="sequence"),
                    dict(version=2, naming="frames"), dict(other=0),dict(id=uuid.uuid4().hex),dict(neutral="Elsewhere"),
                    dict(layers=request["layers"][::-1]),dict(regions=request["regions"][::-1]),
                    dict(archive=""),dict(atlasSha256="f"*64),dict(samples=[]),
                    dict(samples=batch[::-1]),dict(samples=batch+batch),
                    *[dict(samples=[dict(batch[1],frame=v)]) for v in [2**63,1.5,False]],
                    *[dict(samples=[dict(batch[0],coefficients=w)]) for w in
                      [[[1.,0.]],[[0,1],[1]],[[True,0],[1,0]],[[10,-9],[1,0]]]]):
        stamp=seal(task,dict(request,**changes))
        invoke(command(exe,task,stamp,atlas),1)
        assert not target.exists()
    stamp=seal(task,request)
    args=command(exe,task,stamp,atlas)
    before=fingerprints(atlas.parent)
    result,events=invoke(args)
    assert [m["frame"] for m in events if m["phase"]=="mixing"]==[-7,0,3,14]
    assert events[-1]["phase"]=="publishingMix"
    output=result["report"]
    assert output["request"]==request and output["requestSha256"]==stamp
    assert output["normalChannels"]==["tangent","negativeBitangent","normal"]
    assert output["covered"]==1024 and output["padded"]==0
    records=output["outputs"]
    assert records[0]["normal"]["path"]=="normal.-000007.png"
    assert records[-1]["normal"]["path"]=="normal.000014.png"
    for k,record in enumerate(records):
        for name,bits in [("normal",16),("risk",8)]:
            details=record[name]
            raw=(target/details["path"]).read_bytes()
            assert details["sha256"]==digest(raw)
            values=decode(raw,32,32,bits)
            assert details["decodedSha256"]==digest(values)
            if name=="normal":
                if k in (0,3):
                    assert details["decodedSha256"]==source_report["poses"][0]["normalSha256"]
                if k==1:
                    assert len(set(bytes(values[i:i+6]) for i in range(0,len(values),6)))>10
            else:
                assert values[::3]==b"\xff"*1024
                assert [v for v in values if v not in (0,255)]==[]
                assert record["nonPositiveZ"]==sum(x>0 for x in values[1::3])
                assert record["beyondHalfTurn"]==sum(x>0 for x in values[2::3])
    assert records[2]["beyondHalfTurn"]==1024 and records[2]["nonPositiveZ"]==1024

    files=fingerprints(target)
    invoke(args,1)
    assert files==fingerprints(target)
    key=result["mixSha256"]
    folder=shutil.copytree(target,root/"preview \u8863\u6446")
    path=folder/"mixed.json"
    job=command(exe,path,key,atlas,True)
    assert invoke(job)[0]==result
    saved=path.read_bytes()
    for altered in (dict(output,covered=15),dict(output,outputs=records[:-1]),
                    dict(output,normalChannels=["x","y","z"]),dict(output,outputs=records[::-1])):
        invoke(command(exe,path,seal(path,altered),atlas,True),1)
    assert seal(path,saved)==key
    for kind in ("normal","risk"):
        a=folder/records[0][kind]["path"]
        raw=a.read_bytes()
        a.write_bytes((folder/records[2][kind]["path"]).read_bytes())
        assert "pixel" in invoke(job,1)[0]["message"]
        a.write_bytes(raw)
    invoke(command(exe,path,"1"*64,atlas,True),1)
    assert invoke(job)[0]==result and fingerprints(atlas.parent)==before


def sequence(exe, core, root):
    task, request, atlas, _ = setup(exe, core, root, 32, False)
    sample = request["samples"][0]
    times = [-2147483648, -12, -1, 0, 1, 2, 3, 5, 10, 49, 99999, 2147483647]
    request.update(version=2, naming="sequence", samples=[dict(sample, frame=t) for t in times])
    result = invoke(command(exe, task, seal(task, request), atlas))[0]
    doc = result["report"]
    assert doc["version"] == 2 and doc["request"] == request
    assert [v["frame"] for v in doc["outputs"]] == times
    for k, item in enumerate(doc["outputs"], 1):
        assert item["fileFrame"] == k
        for label in ("risk", "normal"):
            assert item[label]["path"] == "%s.%04d.png" % (label, k)
    path = task.parent/"textures"/"mixed.json"
    assert invoke(command(exe, path, result["mixSha256"], atlas, True))[0] == result
    raw = path.read_bytes()
    for field, value in (("fileFrame", 7), ("frame", 16)):
        bad = json.loads(raw)
        bad["outputs"][0][field] = value
        invoke(command(exe, path, seal(path, bad), atlas, True), 1)
    seal(path, raw)
    assert invoke(command(exe, path, result["mixSha256"], atlas, True))[0] == result


def cancel(exe,core,root):
    task,request,atlas,_=setup(exe,core,root,1024,False)
    request.update(version=2,naming='sequence')
    token=uuid.uuid4().hex
    args=command(exe,task,seal(task,request),atlas)
    marker=task.parent/("cancel-"+token+".request")
    blocked=False
    with subprocess.Popen(args+["--request",token],stdout=subprocess.PIPE) as job:
        for line in job.stdout:
            event=json.loads(line)
            if event["phase"]=="mixing":
                if event["completed"]==0:
                    assert "active" in invoke(args,1)[0]["message"]
                    blocked=True
                elif event["completed"]==2:
                    marker.touch()
        assert blocked and job.wait(timeout=40)==2 and event["phase"]=="cancelled"
    assert marker.exists() and not list(task.parent.glob(".textures*"))
    assert not (task.parent/"textures").exists()
    retry=invoke(args+["--request",uuid.uuid4().hex])[0]
    verified=command(exe,task.parent/"textures"/"mixed.json",retry["mixSha256"],atlas,True)
    assert invoke(verified)[0]==retry


if __name__=="__main__":
    with temporary(sys.argv[3]) as directory:
        check(sys.argv[1],sys.argv[2],Path(directory))
        sequence(sys.argv[1],sys.argv[2],Path(directory))
        cancel(sys.argv[1],sys.argv[2],Path(directory))
