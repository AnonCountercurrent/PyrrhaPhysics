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
        if result.get("samplesPerFrame", 1) > 1:
            assert event["lastIndex"] == len(rows)-1
        else:
            assert event["last"] == result["startFrame"]+len(rows)-1
    assert len(rows) == (result["endFrame"]-result["startFrame"])*result.get("samplesPerFrame", 1)+1
    return result, rows


def selected(a, b, ids, rate=1, **kw):
    result, rows = run(a, b, schemaVersion=3, samplesPerFrame=rate, selectedVertices=ids, **kw)
    assert result["schemaVersion"] == 3 and result["samplesPerFrame"] == rate
    assert result["selectedCount"] == len(ids) and result["vertices"] == read(a)["vertexCount"]
    assert result["selectionSha256"] == digest(json.dumps(ids, separators=(",", ":")).encode())
    chosen = set(ids)
    assert all(r[1] in chosen and r[4] <= len(ids) for r in rows)
    return result, rows


def subset(root, a, b):
    for left, right in ((a,b), (b,a)):
        result, rows = selected(left, right, [1,2])
        assert result["worst"] == dict(frame=0, vertex=1, mm=5*unit)
        assert result["firstOver"] == 0 and result["framesOver"] == 1
        assert rows[0] == rows[3] == [0,1,0,0,0]
        assert rows[1][:2] == [4*unit,2] and math.isclose(rows[1][2],3.95*unit)
        assert math.isclose(rows[1][3],math.sqrt(12.5)*unit) and rows[1][4] == 0
        assert selected(left, right, [2])[0]["firstOver"] is None
        assert selected(left, right, [1,2], thresholdMm=0)[1][1][4] == 2
        assert selected(left, right, [0,1,2,3])[1] == run(left, right)[1]
    for ids in (None, [], [1,1], [2,1], [2,4], [1.], [False], [-1], "1", [2**32+1],
                2, {"a": 0}, [[1]], [1,None], ["0"]):
        run(a,b,1,schemaVersion=3,samplesPerFrame=1,selectedVertices=ids)
    run(a,b,1,schemaVersion=3,samplesPerFrame=1)
    run(a,b,1,schemaVersion=3,selectedVertices=[1])
    run(a,b,1,schemaVersion=1,selectedVertices=[1])
    run(a,b,1,schemaVersion=2,samplesPerFrame=2,selectedVertices=[1])
    raw = json.dumps(dict(request(a,b),schemaVersion=3,samplesPerFrame=1,selectedVertices=[1])).encode()
    run(a,b,1,raw[:-1]+b', "selectedVertices": [2]}')
    run(a,b,1,raw+b"\x00truncated")
    # Exercise a selection spanning multiple reads, including a tied peak.
    root = root / 'many'
    root.mkdir()
    block = bytes(12*20000)
    left = fixture(root/("3"*32), [block]*2)
    right = fixture(root/("4"*32), [block]*2)
    _, rows = selected(left, right, list(range(5,20000)))
    assert rows == [[0,5,0,0,0]]*2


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
    subset(root,a,b)
    run(a,a,1)
    run(a,b,1,schemaVersion=2,samplesPerFrame=2)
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


def recordings(root):
    subprocess.run([layer_fixture, "compare", str(root)], check=True)
    joint, peer, pulse, eight, six, prime, end, outside = [root/(key*32) for key in "abdef012"]
    for other, rate, step, maximum in ((six, 6, 8, 7), (eight, 2, 3, 5), (joint, 3, 4, 7)):
        for a, b in ((pulse, other), (other, pulse)):
            legacy, rows = run(a, b)
            assert legacy["schemaVersion"] == 1 and legacy["framesOver"] == 0
            assert all(row == [0,0,0,0,0] for row in rows)
            event, rows = run(a, b, schemaVersion=2, samplesPerFrame=rate)
            assert event["schemaVersion"] == 2 and event["samplesPerFrame"] == rate
            assert event["startFrame"] == -2 and event["endFrame"] == (1 if rate == 3 else 62)
            assert event["samplesOver"] == (2 if rate == 6 else 1)
            assert event["firstOverIndex"] == step
            assert event["worst"] == dict(index=step, vertex=3 if maximum == 5 else 7, mm=maximum*unit)
            for i, row in enumerate(rows):
                if rate in (3, 6) and i == step:
                    assert row[:2] == [7*unit, 7] and row[4] == 1
                    assert math.isclose(row[2], 1.75*unit) and math.isclose(row[3], 7*unit/4)
                elif rate in (2, 6) and i == 3*rate//2:
                    assert row[:2] == [5*unit, 3] and row[4] == 1
                    assert math.isclose(row[2], 4.25*unit) and math.isclose(row[3], math.sqrt(50)*unit/4)
                else:
                    assert row == [0,0,0,0,0]
            region, local = selected(a, b, [7], rate)
            visible = rate in (3,6)
            assert region["samplesOver"] == int(visible)
            assert region["firstOverIndex"] == (step if visible else None)
            assert region["worst"] == dict(index=step if visible else 0, vertex=7, mm=7*unit if visible else 0)
            if visible:
                assert local[step] == [7*unit,7,7*unit,7*unit,1]
            assert selected(a, b, [0,1], rate)[0]["samplesOver"] == 0
    focus, _ = selected(pulse, six, [3], 6)
    assert focus["firstOverIndex"] == 9 and focus["worst"] == dict(index=9, vertex=3, mm=5*unit)
    run(pulse, six, 1, schemaVersion=3, samplesPerFrame=3, selectedVertices=[3])
    identical, rows = run(eight, six, schemaVersion=2, samplesPerFrame=2)
    assert len(rows) == 129 and identical["samplesOver"] == 0 and identical["firstOverIndex"] is None
    assert identical["worst"] == dict(index=0, vertex=0, mm=0)
    run(pulse, six, 1, samplesPerFrame=6)
    run(pulse, six, 1, schemaVersion=2)
    for rate in (False, 1, 2, 3, 6.0, "6", 129, -6, 2**32+6):
        run(pulse, six, 1, schemaVersion=2, samplesPerFrame=rate)
    for other in (prime, end, outside):
        run(pulse, other, 1, schemaVersion=2, samplesPerFrame=6)
    for version, offset in ((pulse, 0), (pulse, 8), (peer, 8), (joint, -1)):
        # Even a sample outside the common interval or in a peer must verify.
        path = version/"output/substeps.bin"
        raw = path.read_bytes()
        corrupt = bytearray(raw)
        corrupt[offset] ^= 1
        path.write_bytes(corrupt)
        run(pulse, joint, 1, schemaVersion=2, samplesPerFrame=3)
        run(pulse, joint, 1, schemaVersion=3, samplesPerFrame=3, selectedVertices=[7])
        path.write_bytes(raw)
    run(pulse, joint, schemaVersion=2, samplesPerFrame=3)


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
    whole = request(a,b)
    local = dict(whole, schemaVersion=3, samplesPerFrame=1, selectedVertices=list(range(1,55000,2)))
    for index, options in enumerate((whole,local)):
        stop = root/("cancel-"+str(index))
        argv = [review,"compare","--input",str(a/"result.json"),"--cancel-file",str(stop)]
        data = json.dumps(options).encode()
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
        recordings(path/"recorded")
        large(path)
