"""Truth values, damaged publications and live cancellation for cache comparison."""
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


review, layer_fixture, project = sys.argv[1:]
unit = 1000./1024


def digest(value):
    return hashlib.sha256(value).hexdigest()


def read(folder):
    return json.loads((folder/"result.json").read_bytes())


def fixture(folder, samples, start=0, **options):
    folder.mkdir()
    (folder/"output").mkdir()
    hashes = []
    whole = hashlib.sha256()
    with (folder/"output/positions.bin").open("xb") as target:
        for block in samples:
            count = len(block)//12
            assert count*12 == len(block)
            hashes.append(digest(block))
            whole.update(block)
            target.write(block)
    frames = len(hashes)
    locations = dict(path="output/positions.bin", type="float32",
                     shape=[frames,count,3], bytes=frames*count*12)
    doc = dict(schemaVersion=1,jobId=folder.name,clothId="cloth",backend="diagnostic.offset",
               workerVersion="1",toolVersion="1",backendVersion="1",units="m",space="world",
               byteOrder="little",upAxis="Y",fps=25,vertexCount=count,startFrame=start,
               endFrame=start+frames-1,inputHash="1"*64,topologyHash="c"*64,
               frameHashes=hashes,positions=locations,outputHash=whole.hexdigest())
    doc.update(options)
    (folder/"result.json").write_bytes(json.dumps(doc).encode())
    return folder


def request(a,b):
    return dict(schemaVersion=1, jobId=a.name, otherJobId=b.name, clothId=read(a)["clothId"],
                manifestSha256=digest((a/"result.json").read_bytes()),
                otherManifestSha256=digest((b/"result.json").read_bytes()), thresholdMm=4*unit)


def run(a,b,code=0,raw=None,**extra):
    data = raw if raw is not None else json.dumps(dict(request(a,b),**extra)).encode()
    r = subprocess.run([review,"compare","--input",str(a/"result.json")],
                       input=data,capture_output=True,timeout=20)
    assert r.returncode == code, (r.returncode,r.stderr[-400:],r.stdout[-500:])
    records = [json.loads(line) for line in r.stdout.splitlines()]
    result = records.pop()
    if code:
        assert result["phase"] == "failed" and result["message"]
        assert not any(e["phase"] == "complete" for e in records)
        return
    assert result["phase"] == "complete"
    assert [e["index"] for e in records[:2]] == [0,1]
    assert result["a"]["jobId"] == a.name and result["b"]["jobId"] == b.name
    rows = []
    for event in records[2:]:
        assert event["phase"] == "comparing" and 1 <= len(event["rows"]) <= 128
        rows.extend(event["rows"])
        assert event["last"] == result["startFrame"]+len(rows)-1
    assert result["endFrame"] == result["startFrame"]+len(rows)-1
    return result, rows


def known(root):
    flat = bytes(48)
    t = 1./1024
    motion = struct.pack("<12f",0,0,0, -3*t,0,0, 0,0,4*t, 0,3*t,-4*t)
    tie = struct.pack("<12f",5*t,0,0, 0,0,-5*t, 0,0,0, 0,0,0)
    a = fixture(root/("a"*32),[flat]*5,-3)
    b = fixture(root/("b"*32),[flat, motion, tie, flat],-2,inputHash="2"*64)
    for left,right in ((a,b),(b,a)):
        result, rows = run(left,right)
        assert (result["startFrame"],result["endFrame"]) == (-2,1)
        assert result["firstOver"] == -1 and result["framesOver"] == 2
        assert not result["sameMemberInput"] and not result["sameSolveInput"]
        assert result["worst"] == dict(frame=-1,vertex=3,mm=5*unit)
        assert rows[0] == rows[3] == [0,0,0,0,0]
        assert rows[1][:2] == [5*unit,3] and math.isclose(rows[1][2],4.85*unit)
        assert math.isclose(rows[1][3], math.sqrt(12.5)*unit) and rows[1][4] == 1
        assert rows[2][0:3] == [5*unit,0,5*unit] and rows[2][4] == 2
        assert run(left,right,thresholdMm=5*unit)[0]["firstOver"] is None
        assert run(left,right,thresholdMm=0)[1][1][4] == 3
    run(a,a,1)
    for field,value in (("otherJobId","../"+a.name),("jobId",b.name), ("unknown",5),
                        ("manifestSha256","0"*64),("otherManifestSha256","0"*64),("clothId","other"),
                        ("thresholdMm",-1),("thresholdMm",False),("thresholdMm",float("inf")),
                        ("thresholdMm",{}), ("schemaVersion",1.0)):
        run(a,b,1,**{field:value})
    raw = json.dumps(request(a,b)).encode()
    run(a,b,1,raw[:-1]+b', "schemaVersion": 1}')
    run(a,b,1,raw+b" "*4096)
    for field,value in (("clothId","other"),("topologyHash","b"*64),("fps",24),
                        ("outputHash","b"*64),("jobId",a.name)):
        d = read(b)
        path = b/"result.json"
        saved = path.read_bytes()
        path.write_text(json.dumps(dict(d,**{field:value})))
        run(a,b,1)
        path.write_bytes(saved)
    nan = struct.pack("<f",float("nan"))+bytes(44)
    run(a,fixture(root/("c"*32),[nan],-1),1)
    run(a,fixture(root/("d"*32),[flat],2),1)
    run(a,fixture(root/("e"*32),[bytes(60)],0),1)
    last = fixture(root/("f"*32),[flat]*3,1)
    result, rows = run(a,last)
    assert rows == [[0,0,0,0,0]] and result["worst"] == dict(frame=1,vertex=0,mm=0)
    # Corruption outside the time intersection is still corruption.
    path = last/"output/positions.bin"
    path.write_bytes(flat*2+motion)
    run(a,last,1)


def joint(root):
    subprocess.run([layer_fixture,"samples",str(root)],check=True)
    a, b, group = [root/(key*32) for key in "abc"]
    doc = read(a)
    points = (a/"output/positions.bin").read_bytes()
    size = doc["vertexCount"]*12
    ref = fixture(root/("d"*32),[points[k:k+size] for k in range(0,len(points),size)],-2,
                  topologyHash=doc["topologyHash"],clothId=doc["clothId"],fps=30,inputHash=doc["inputHash"])
    for left,right in ((a,ref),(ref,a)):
        ready,rows = run(left,right)
        assert ready["framesOver"] == 0 and ready["worst"]["mm"] == 0
        assert ready["sameMemberInput"] and not ready["sameSolveInput"]
        assert len(rows) == 4
    for file in (group/"complete.json",group/"mapping.json",b/"result.json", b/"output/positions.bin"):
        before = file.read_bytes()
        file.write_bytes(before[:-1]+bytes([before[-1]^1]))
        run(a,ref,1)
        run(ref,a,1)
        file.write_bytes(before)
    run(a,ref)


def large(root):
    # Check stream chunks and 32-bit frame endpoints without traversing out of range.
    for base, name in ((-2147483648,"0"),(2147483647-259,"1")):
        a = fixture(root/(name*31+"a"),[bytes(48)]*260,base)
        b = fixture(root/(name*31+"b"),[bytes(48)]*260,base)
        result, rows = run(a,b)
        assert len(rows)==260 and result["startFrame"]==base and result["endFrame"]==base+259
        assert result["worst"]["frame"] == base and result["firstOver"] is None
    a = fixture(root/("2"*32),[bytes(12*55000)]*130)
    b = fixture(root/("3"*32),[bytes(12*55000)]*4)
    stop = root/"cancel"
    argv = [review,"compare","--input",str(a/"result.json"),"--cancel-file",str(stop)]
    data = json.dumps(request(a,b)).encode()
    with subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        proc.stdin.write(data)
        proc.stdin.close()
        assert json.loads(proc.stdout.readline()) == {"phase":"verifying","index":0}
        stop.touch()
        assert proc.wait(timeout=15) == 2
        assert json.loads(proc.stdout.readlines()[-1]) == {"phase":"cancelled"}
    r = subprocess.run(argv,input=data,capture_output=True,timeout=10)
    assert r.returncode == 2 and json.loads(r.stdout) == {"phase":"cancelled"}


if __name__ == "__main__":
    parent = Path(project)/"data" if project else None
    if parent:
        parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="缓存比较 ",dir=str(parent) if parent else None) as temp:
        assert __debug__
        path = Path(temp)
        known(path)
        joint(path/"joint")
        large(path)
