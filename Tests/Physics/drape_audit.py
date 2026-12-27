"""Distinguish point samples, intersurface contacts and non-adjacent self contact."""
import csv
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def write(root,name,points,faces):
    stem = root/name
    stem.with_suffix(".xyz").write_bytes(b"".join(struct.pack("<3f",*v) for v in points))
    stem.with_suffix(".tri").write_bytes(b"".join(struct.pack("<3I",*f) for f in faces))
    return stem


def run(tool,root):
    def read(*args,code=0):
        proc = subprocess.run([tool,*map(str,args)],capture_output=True,text=True)
        assert proc.returncode==code,(proc.returncode,args,proc.stderr)
        return list(csv.DictReader(proc.stdout.splitlines()))

    a = [(0,0,0),(2,0,0),(0,2,0)]
    # No test point lies on the plane. An edge goes through the face interior.
    b = [(.5,.5,-.25),(.5,.5,.25),(3,0,.5)]
    target = write(root,"target",a,[(0,1,2)])
    source = write(root,"source",b,[(0,1,2)])
    rows = read("--vertices",source,target)
    assert len(rows)==3
    for i,row in enumerate(rows):
        assert int(row["vertex"])==i and int(row["face"])==0
        assert math.isclose(float(row["distance_m"]),(.25,.25,math.sqrt(1.25))[i])
    row, = read("--pair",source,target,code=2)
    assert float(row["distance_m"])==0
    twins = write(root,"twins",a+b,[(0,1,2),(3,4,5)])
    row, = read("--self-band",twins,.001,.0005,code=2)
    assert row["conflicts"]=="1" and float(row["min_within_range_m"])==0
    row, = read(twins.with_suffix(".tri"),twins.with_suffix(".xyz"),6,1,code=2)
    assert float(row["distance_if_within_range_m"])==0
    disjoint = write(root,"separate",a+[(x,y,1) for x,y,_ in a],[(0,1,2),(3,4,5)])
    row, = read("--self-band",disjoint,.001,.0005)
    assert row["pairs"]=="0" and not row["min_within_range_m"]
    row, = read("--self-band",disjoint,.75,.26)
    assert row["pairs"]=="1" and row["conflicts"]=="0" and float(row["min_within_range_m"])==1
    row, = read(disjoint.with_suffix(".tri"),disjoint.with_suffix(".xyz"),6,2)
    assert float(row["distance_if_within_range_m"])==1.
    for args in [(6,0),(6,33),(0,1),(6,"2.2"),(6,1,"inf"),(6,1,"0.1mm"),(2**62,1)]:
        read(disjoint.with_suffix(".tri"),disjoint.with_suffix(".xyz"),*args,code=1)
    read("--self-band",disjoint,.75,".26mm",code=1)
    read("--self-band",disjoint,.75,"nan",code=1)
    rows = read("--vertices",source,disjoint)
    assert [int(r["face"]) for r in rows[:2]]==[0,0]
    bad = write(root,"invalid",a,[(0,1,4)])
    read("--vertices",source,bad,code=1)
    bad.with_suffix(".xyz").write_bytes(b"x")
    read("--vertices",bad,target,code=1)


if __name__=="__main__":
    project = Path(sys.argv[2])/"data" if len(sys.argv)>2 and sys.argv[2] else None
    if project:
        project.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="drape-audit-",dir=project) as tmp:
        run(sys.argv[1],Path(tmp))
