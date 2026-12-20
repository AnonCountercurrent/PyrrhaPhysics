"""Build reviewed normal-map banks solely from isolated public test fixtures."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import uuid

from bake_contract import digest, generate, sealed, temporary
from bake_worker import invoke, options


def seal(path, value):
    raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode("utf8")
    path.write_bytes(raw)
    stamp = digest(raw)
    path.with_suffix(".sha256").write_bytes((stamp+"\n").encode("ascii"))
    return stamp


def source(exe, core, root, size=32, flip=False, other=False, uv="texture", bits=16):
    folder, _ = generate(core, root, size)
    meta = json.loads((folder/"snapshot.json").read_bytes())
    meta["texture"].update(invertGreen=flip,bits=bits)
    meta["receiver"]["uvSet"] = uv
    if other:
        meta["receiver"]["shapeId"] = "other"
    # Use deliberately different normals at each of three poses.
    n = meta["sampleBytes"]
    path = folder/"poses.bin"
    poses = bytearray(path.read_bytes())
    for k in (1,2):
        start = k*n+4+4*3*8
        for i in range(6):
            struct.pack_into("<3f",poses,start+12*i,.3*k,-.1,1.)
        meta["samples"][k]["sha256"] = digest(poses[k*n:(k+1)*n])
    path.write_bytes(poses)
    sealed(folder,meta)
    stamp = digest((folder/"snapshot.json").read_bytes())
    review = invoke(options(exe,folder,"inspect"))[0]["reviewSha256"]
    complete = invoke(options(exe,folder,"render","--expect",stamp,"--review",review))[0]
    return dict(snapshotId=folder.name,snapshotSha256=stamp,batchSha256=complete["batchSha256"])


def selection(root, first, second):
    key = uuid.uuid4().hex
    folder = root/"data"/"pyrrha"/"atlases"/key
    folder.mkdir(parents=True)
    doc = dict(format="pyrrha.normalSelection",version=1,id=key,allowDistinctNodes=False,
               regions=["Inside","Outside"],weights=[1.,0.,0.,1.,.25,.75,.5,.5],
               neutral=dict(first,name="Neutral",frame=-1),
               layers=[dict(first,name="Bend",frame=0),dict(second,name="Raise",frame=1)])
    return folder/"selection.json", doc


def inspect(exe,path,key):
    return [exe,"inspect-atlas","--input",str(path),"--expect",key]


def check(exe,core,root):
    one = source(exe,core,root)
    two = source(exe,core,root)
    path,doc = selection(root,one,two)
    key = seal(path,doc)
    command = inspect(exe,path,key)
    first,events = invoke(command)
    assert first==invoke(command)[0]
    report = first["report"]
    assert report["covered"]==1024 and report["padded"]==0
    assert report["selectionSha256"]==key and len(report["archiveSha256"])==64
    assert not report["distinctNodes"] and not report["allowDistinctNodes"]
    assert [p["frame"] for p in report["poses"]]==[-1,0,1]
    assert [q["frame"] for q in events if q["phase"]=="checkingPixels"]==[-1,0,1]
    assert all(p["rotation"]["sideChanged"]==0 for p in report["poses"][1:])
    assert sorted(a.name for a in path.parent.iterdir())==["selection.json","selection.sha256"]
    invoke(command[:-1]+["0"*64],1)
    invoke(command[:-2],1)
    invoke(command+["--request","../x"],1)
    marker = path.parent/"cancel.request"
    marker.touch()
    invoke(command,2)
    assert invoke(command+["--request",uuid.uuid4().hex])[0]==first
    marker.unlink()

    def fail(change,contains=None):
        result = invoke(inspect(exe,path,seal(path,change)),1)[0]
        if contains:
            assert contains in result["message"], result

    fail(b'{"format":"other",'+path.read_bytes()[1:],"Duplicate")
    entry = doc["layers"][0]
    for invalid in (dict(version=True),dict(version=3),dict(other=2),dict(id="a"*32),
                    dict(regions=[]),dict(weights=[]),dict(weights=[.4,.4]*4),
                    dict(weights=[.5,.5]*5),dict(weights=[1.,True]*4),dict(weights=[-1.,2.]*4),
                    dict(layers=[]),dict(regions=["one","one"]),dict(allowDistinctNodes=1)):
        fail(dict(doc,**invalid))
    for change in (dict(frame=1.2),dict(frame=True),dict(frame=4294967296),dict(frame=2**64-1),
                   dict(frame=2),dict(frame=-1),dict(name="Neutral"),dict(name="a/b"),dict(name=""),
                   dict(snapshotId="../"+one["snapshotId"]),dict(batchSha256="f"*64),
                   dict(snapshotSha256="0"*64),dict(extra="data")):
        fail(dict(doc,layers=[dict(entry,**change)]))
    renamed = dict(doc,regions=["All"],weights=[],layers=[dict(entry,name="\u5de6\u8896")])
    summary = invoke(inspect(exe,path,seal(path,renamed)))[0]
    assert summary["reviewSha256"]!=first["reviewSha256"] and summary["report"]["regions"]==["All"]
    assert summary["report"]["poses"][1]["name"]=="\u5de6\u8896"
    different = source(exe,core,root,other=True)
    linked = dict(doc,layers=[dict(different,name="Second",frame=0)])
    fail(linked,"different scene nodes")
    stamp = seal(path,dict(linked,allowDistinctNodes=True))
    assert invoke(inspect(exe,path,stamp))[0]["report"]["distinctNodes"]
    for change in (dict(uv="other"),dict(size=48),dict(flip=True),dict(bits=8)):
        bad = source(exe,core,root,**change)
        fail(dict(doc,allowDistinctNodes=True,layers=[dict(bad,name="Second",frame=0)]))
    flip = source(exe,core,root,flip=True)
    other,data = selection(root,flip,flip)
    assert invoke(inspect(exe,other,seal(other,data)))[0]["report"]["material"]["texture"]["invertGreen"]

    # Even a fully resealed foreign PNG must disagree with the sampled pose.
    textures = root/"data"/"pyrrha"/"bakes"/two["snapshotId"]/"textures"
    saved = {p:p.read_bytes() for p in textures.rglob("*") if p.is_file()}
    image = textures/"frame-1"/"normal.png"
    image.write_bytes(saved[image][:-1])
    fail(doc,"checksum")
    image.write_bytes(saved[textures/"frame-0"/"normal.png"])
    current = image.with_name("pose.json")
    info = json.loads(saved[current])
    info["normal"] = json.loads(saved[textures/"frame-0"/"pose.json"])["normal"]
    catalog = textures/"batch.json"
    batch = json.loads(saved[catalog])
    batch["poses"][-1]["sha256"] = seal(current,info)
    altered = dict(doc["layers"][1],batchSha256=seal(catalog,batch))
    fail(dict(doc,layers=[altered]),"differs from the baked pose")
    for p,raw in saved.items():
        p.write_bytes(raw)
    assert seal(path,doc)==key and invoke(command)[0]==first
    assert sorted(a.name for a in path.parent.iterdir())==["selection.json","selection.sha256"]


def cancel_check(exe,core,root):
    source_doc=source(exe,core,root,1024)
    path,doc=selection(root,source_doc,source_doc)
    stamp=seal(path,doc)
    command=inspect(exe,path,stamp)
    token=uuid.uuid4().hex
    marker=path.parent/("cancel-"+token+".request")
    with subprocess.Popen(command+["--request",token],stdout=subprocess.PIPE) as job:
        for line in job.stdout:
            event=json.loads(line)
            if event["phase"]=="checkingPixels" and event["completed"]==1:
                marker.touch()
        assert job.wait(timeout=20)==2 and event["phase"]=="cancelled" and marker.exists()
    assert sorted(p.name for p in path.parent.iterdir())==[marker.name,"selection.json","selection.sha256"]
    assert invoke(command+["--request",uuid.uuid4().hex])[0]["report"]["covered"]==1024**2


if __name__=="__main__":
    with temporary(sys.argv[3]) as directory:
        check(sys.argv[1],sys.argv[2],Path(directory))
        cancel_check(sys.argv[1],sys.argv[2],Path(directory))
