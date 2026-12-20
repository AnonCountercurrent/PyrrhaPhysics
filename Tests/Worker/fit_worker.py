"""Independent fit receipt checks, damaged source rejection and exact replay."""
import json
from pathlib import Path
import subprocess
import sys
import uuid

from bake_contract import call, digest, generate, temporary


def invoke(args, body=None, status=0):
    data = body if isinstance(body, bytes) else json.dumps(body).encode("ascii")
    result = subprocess.run(args, input=data, capture_output=True, timeout=40)
    assert result.returncode == status, (args, result.returncode, result.stdout, result.stderr)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    final = events[-1]
    assert final["phase"] == ["complete", "failed", "cancelled"][status]
    if status == 0:
        assert [v["phase"] for v in events[:-1]] == [
            "checking", "targets", "fitting", "comparing" if args[1]=="verify" else "publishing"]
    elif status == 1:
        assert final["message"]
    return final


def run(exe, core, project):
    folder, sha = generate(core, project)
    original = {p.name:digest(p.read_bytes()) for p in folder.iterdir()}
    root = folder.parent.parent/"fits"
    request = dict(schemaVersion=1,frame=1,clearanceMm=1.,budgetMm=80.,maximumP95Mm=5.,locked=[])
    def task(source=folder,expected=sha):
        return [exe,"fit","--input",str(source/"snapshot.json"),"--expect",expected,"--id",uuid.uuid4().hex]

    def create(args,options):
        receipt = invoke(args,options)
        key = args[-1]
        output = root/key
        assert key==receipt["id"] and receipt["snapshotSha256"]==args[5] and not receipt["verified"]
        content = (output/"fit.json").read_bytes()
        doc = json.loads(content)
        stamp = digest(content)
        assert stamp==receipt["manifestSha256"] and (output/"fit.sha256").read_bytes()==(stamp+"\n").encode()
        assert doc["id"]==key and doc["request"]==options and doc["accepted"]==receipt["accepted"]
        assert doc["receiver"]["vertices"]==4 and doc["source"]["cacheId"]=="mount"
        assert doc["snapshotSha256"]==args[5] and doc["snapshotId"]==Path(args[3]).parent.name
        if receipt["accepted"]:
            for file,field in [("points.bin","fittedSha256"),("original.bin","originalSha256")]:
                data = (output/file).read_bytes()
                assert digest(data)==doc["arrays"][field] and len(data)==48==doc["arrays"]["bytesPerArray"]
        else:
            assert doc["arrays"] is None and not list(output.glob("*.bin"))
        verify = [exe,"verify",*args[2:],"--manifest",stamp]
        assert invoke(verify)==dict(receipt,verified=True)
        return output,doc,verify

    args = task()
    out,doc,verify = create(args,request)
    assert doc["accepted"] and doc["targets"]==[] and doc["report"]["final"]["self"] is None
    assert doc["report"]["after"]["p95Mm"]<1.
    invoke(args,request,1)
    invoke(verify[:-1]+["0"*64],status=1)
    invoke(task(expected="1"*64),request,1)
    invoke(task()[:-1]+["../bad"],request,1)
    invoke(task(),b'{"frame": 1, "frame": 2}',1)
    for bad in (dict(frame=2),dict(frame=True),dict(budgetMm=0),dict(locked=[4]),dict(locked=[1,1]),
                dict(locked=[2,1]),dict(locked=[.5]),dict(clearanceMm=-1),dict(maximumP95Mm="bad"),
                dict(schemaVersion=2),dict(unused=None),dict(refinement="bind-area"),
                dict(schemaVersion=2,refinement=True),dict(schemaVersion=2,refinement="unknown"),
                dict(schemaVersion=2,refinement="bind-area",extra=1),dict(schemaVersion=3,refinement="bind-area")):
        invoke(task(),dict(request,**bad),1)
    pending = task()
    marker = folder/("cancel-fit-"+pending[-1]+".request")
    marker.touch()
    invoke(pending,request,2)
    marker.unlink()
    assert list(root.iterdir())==[out]

    assert "refinement" not in doc["report"] and doc["method"]["algorithm"]=="material-projection-1"
    precise = dict(request,schemaVersion=2,refinement="bind-area")
    fine_out,fine,fine_verify = create(task(),precise)
    assert fine["method"]["algorithm"]=="material-projection-2"
    assert fine["method"]["refinement"]["steps"]==40
    detail = fine["report"]["refinement"]
    assert detail["baseline"]==doc["report"]["after"] and detail["limits"]==doc["report"]["final"]
    assert 0<=detail["selectedStep"]<=detail["attemptedSteps"]<=40
    for key in ("p95Mm","maximumMm","rmsMm"):
        assert fine["report"]["after"][key]<=detail["baseline"][key]
    # Refuse a mixed method even if both local hashes are replaced.
    package = fine_out/"fit.json"
    precise_bytes = package.read_bytes()
    for change in (dict(method=doc["method"]),dict(request=request),
                   dict(report=doc["report"]),dict(report=dict(fine["report"],refinement=dict(
                       detail,selectedStep=41)))):
        modified = json.dumps(dict(fine,**change)).encode()
        package.write_bytes(modified)
        (fine_out/"fit.sha256").write_bytes((digest(modified)+"\n").encode())
        invoke(fine_verify[:-1]+[digest(modified)],status=1)
    package.write_bytes(precise_bytes)
    (fine_out/"fit.sha256").write_bytes((digest(precise_bytes)+"\n").encode())
    assert invoke(fine_verify)["verified"]
    _,held,_ = create(task(),dict(precise,frame=-1))
    assert held["report"]["refinement"]["decision"]=="baseline-stationary"
    assert held["arrays"]["originalSha256"]==held["arrays"]["fittedSha256"]
    _,excess,_ = create(task(),dict(precise,budgetMm=.01,maximumP95Mm=.01))
    assert not excess["accepted"] and excess["arrays"] is None
    _,pinned,_ = create(task(),dict(precise,locked=[0,1,2,3]))
    assert not pinned["accepted"] and not pinned["report"]["refinement"]["selectedStep"]
    assert invoke(verify)["verified"]

    # An end user can decline an over-budget candidate without any points saved.
    _,bad,_ = create(task(),dict(request, budgetMm=.01, maximumP95Mm=.01))
    assert not bad["accepted"] and bad["report"]["final"]["atBudget"]>0
    _,locked,_ = create(task(),dict(request, locked=[3]))
    assert not locked["accepted"] and locked["report"]["after"]["worst"]==3
    _,bind,_ = create(task(),dict(request,frame=-1))
    assert bind["accepted"] and bind["arrays"]["originalSha256"]==bind["arrays"]["fittedSha256"]

    for path in [out/"original.bin",out/"points.bin",out/"fit.sha256",out/"fit.json",folder/"poses.bin",
                 project/"cache"/"pyrrha"/"contract"/"input"/"samples.bin"]:
        raw = path.read_bytes()
        path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        invoke(verify,status=1)
        path.write_bytes(raw)
    # Supply a freshly hashed but false report. Replaying must still reject it.
    path = out/"fit.json"
    raw = path.read_bytes()
    doc["report"]["after"]["p95Mm"] = 239.
    changed = (json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode()
    path.write_bytes(changed)
    (out/"fit.sha256").write_bytes((digest(changed)+"\n").encode())
    failure = invoke(verify[:-1]+[digest(changed)],status=1)
    assert "replay" in failure["message"]
    path.write_bytes(raw)
    (out/"fit.sha256").write_bytes((digest(raw)+"\n").encode())
    assert invoke(verify)["verified"]

    key = uuid.uuid4().hex
    other = folder.parent/key
    expected = call(core,"targets",project,key)
    for t in [-1,0,1]:
        _,case,_ = create(task(other,expected),dict(request,frame=t,maximumP95Mm=25))
        assert case["accepted"] and [x["id"] for x in case["targets"]]==["floor","roof"]
        step = (t+1)*4
        assert all(x["step"]==step for x in case["targets"])
        initial = case["report"]["initial"]["targets"]
        assert abs(initial[0]["mm"]-10)<.0001
        assert abs(initial[1]["mm"]-(10-.5*step))<.0001
        assert min(x["mm"] for x in case["report"]["final"]["targets"])>=1.
    _,two,_ = create(task(other,expected),dict(precise,maximumP95Mm=25))
    assert two["accepted"] and len(two["report"]["final"]["targets"])==2
    invoke(task(other,expected),dict(request,clearanceMm=7.),1)
    assert original=={p.name:digest(p.read_bytes()) for p in folder.iterdir()}
    assert not list(root.glob(".partial-*"))


if __name__=="__main__":
    with temporary(sys.argv[3]) as directory:
        run(sys.argv[1],sys.argv[2],Path(directory))
