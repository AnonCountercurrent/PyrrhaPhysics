"""Static guard fixtures with known distances, reversals, and infeasible starts."""
from pathlib import Path
import csv
import io
import math
import struct
import subprocess
import sys
import tempfile


program, checks, project = sys.argv[1:]


def plane(z):
    return [(-.02,-.02,z),(.02,-.02,z),(0.,.02,z)]


def points(p):
    return b"".join(struct.pack("<fff",*v) for v in p)


def faces(p):
    return struct.pack("<"+"I"*len(p),*range(len(p)))


def mesh(p):
    return struct.pack("<II",len(p),len(p)//3)+points(p)+faces(p)


def exercise(root,label,start,goal,body,fail=False):
    read = root/(label+"-in.bin")
    result = root/(label+"-result.bin")
    read.write_bytes(mesh(start)+mesh(body)+points(start)+struct.pack("<Iddidd",1,.2,.2,125,.21,.4)+points(goal))
    out = subprocess.run([program,str(read),str(result)],capture_output=True,timeout=15)
    if fail:
        assert out.returncode and (not result.exists() or not result.stat().st_size), label
        return
    assert out.returncode==0,(label,out.stderr)
    xyz = list(struct.iter_unpack("<fff",result.read_bytes()))
    assert len(xyz)==len(start) and all(math.isfinite(k) for p in xyz for k in p)
    # Probe each unguarded target first, then the candidate under the same limits.
    source = root/(label+"-check.bin")
    verified = root/(label+"-measured.bin")
    source.write_bytes(struct.pack("<dd",.001,0.)+mesh(body)+struct.pack(
        "<III",len(start),len(start)//3,2)+faces(start)+points(goal)+points(xyz))
    doc = subprocess.run([checks,str(source),str(verified)],capture_output=True,timeout=15)
    assert doc.returncode==0,(label,doc.stderr)
    raw,corrected = csv.DictReader(io.StringIO(doc.stdout.decode("ascii")))
    assert float(corrected["body"])>=1. and int(corrected["cuts"])==0
    assert verified.read_bytes().endswith(result.read_bytes())
    failed = subprocess.run([program,str(read),str(result)],capture_output=True,timeout=15)
    assert failed.returncode and result.read_bytes()==points(xyz)
    return xyz,raw


def test(root):
    start,body = plane(.01),plane(0)
    xyz,_ = exercise(root,"free",start,plane(.004),body)
    assert all(abs(p[2]-.004)<1e-6 for p in xyz)
    xyz,_ = exercise(root,"through",start,plane(-.015),body)
    assert all(.001<p[2]<.0011 for p in xyz)
    wrong = plane(.011)+plane(.011)
    xyz,raw = exercise(root,"two",plane(.01)+plane(.013),wrong,body)
    assert int(raw["cutsBefore"])==1
    assert min(b[2]-a[2] for a,b in zip(xyz[:3],xyz[3:]))>=.001
    flip = [start[0],start[2],start[1]]
    xyz,_ = exercise(root,"flip",start,flip,body)
    a,b,c = xyz
    area = (b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1])
    assert area>=.19*.04*.04
    exercise(root,"close",plane(.00099),start,body,True)
    exercise(root,"overlap",start+start,start+plane(.02),body,True)
    exercise(root,"invalid",start,[start[0],start[1],(math.nan,0,0)],body,True)


if __name__=="__main__":
    base = Path(project)/"data" if project else None
    if base:
        base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="袖片 guard ",dir=str(base) if base else None) as folder:
        test(Path(folder))
