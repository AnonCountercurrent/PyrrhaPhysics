"""Synthetic checks of the static surface acceptance boundary."""
import json
from pathlib import Path
from struct import pack
import subprocess
import sys
from uuid import uuid4

from bake_contract import temporary


def plane(z):
    return [(0.,0.,z),(.04,0.,z),(0.,.04,z)]


def points(data):
    return b"".join(pack("<3f",*p) for p in data)


def mesh(data):
    n = len(data)
    return pack("<2I",n,n//3)+points(data)+pack("<%dI"%n,*range(n))


def run(root,exe):
    base = plane(.01)+plane(.04)
    floor = plane(0.)
    def compare(goal,start=base,mode="project",alter=None):
        raw = mesh(start)+mesh(floor)+points(base)+points(goal)
        job = root/uuid4().hex
        job.mkdir()
        path = job/"in.bin"
        path.write_bytes(alter(raw) if alter else raw)
        out = job/"result.bin"
        op = [exe,str(path),str(out),mode]
        r = subprocess.run(op,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if alter:
            assert r.returncode==1 and not out.exists(),r.stdout
            return
        assert r.returncode==0 and path.read_bytes()==raw,r.stderr
        doc = json.loads(r.stdout)
        assert out.exists()==bool(doc["final"])
        data = None
        if out.exists():
            data = out.read_bytes()
            assert len(data)==len(goal)*12 and doc["final"]["ok"]
            repeated = subprocess.run(op,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            assert repeated.returncode==1 and out.read_bytes()==data
        return doc,data

    good = plane(.02)+plane(.05)
    for mode in ("check","project"):
        doc,result = compare(good,mode=mode)
        assert doc["status"]=="unchanged" and result==points(good)
        assert doc["goal"]==doc["final"] and doc["steps"]==0
        bad,result = compare(good,plane(.0004)+plane(.04),mode)
        assert bad["status"]=="invalid-start" and not result and bad["goal"]["ok"]
    penetrating = [(0.,0.,-.008)]+base[1:]
    folded = plane(.04)+plane(.04)
    for candidate,key in ((penetrating,"body"),(folded,"self")):
        check,result = compare(candidate,mode="check")
        assert check["status"]=="invalid-target" and not result
        assert check["goal"][key]["mm"]==0 and not check["goal"]["ok"]
        repair,after = compare(candidate)
        assert repair["status"]=="adjusted" and repair["steps"]>0
        assert min(repair["final"][k]["mm"] for k in ("body","self"))>=1.
        assert after!=points(candidate) and after==compare(candidate)[1]
    flip = [base[i] for i in (0,2,1,3,4,5)]
    bad,_ = compare(flip,mode="check")
    assert bad["goal"]["reversed"]==1 and bad["goal"]["badAreas"]==1
    for alter in (lambda x:x[:-1],lambda x:x[:9],lambda x:x+b" ",lambda x:x[:-4]+pack("<f",float("nan"))):
        compare(good,alter=alter)
    print("Shape, body, self, rejection, deterministic repair and I/O passed.")


if __name__=="__main__":
    with temporary(sys.argv[2]) as directory:
        run(Path(directory),sys.argv[1])
