"""Exercise independent drive blocks in a single physical job, including disabled-contact controls."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from uuid import uuid4


CASES = ("press","repeat","reverse","film","flat","up","pass","passUp","alone","quiet","mas")
COUNT = {"inner":81,"outer":49}


def stamp(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def read(file):
    return json.loads(file.read_bytes())


def check(job, doc):
    spec = doc["physics"]
    name = job.name
    assert doc["jobId"]==name and doc["clothId"]=="two-disconnected-sheets"
    assert spec["selfContact"]==(name not in ("pass","passUp"))
    assert spec["material"]["thickness"]==.001 and spec["material"]["arealDensity"]==.2
    assert spec["gravityY"]==0 and spec["solver"]["linearRelativeTolerance"]==1.e-7
    assert spec["substeps"]*doc["fps"]==180 and spec["substeps"]*doc["endFrame"]==216
    assert (spec["solver"].get("femPreconditioner")=="mas")==(name=="mas")
    ids = ["outer"] if name=="alone" else ["inner"] if name=="quiet" else ["inner","outer"]
    assert [d["id"] for d in spec["drives"]]==ids
    ranges = {}
    base = 0
    for part in ids[::-1] if name=="reverse" else ids:
        ranges[part] = (base,base+COUNT[part])
        base += COUNT[part]
    assert base==doc["vertexCount"]
    array = doc["driveStreams"]
    def values(desc,code):
        data = (job/desc["path"]).read_bytes()
        assert len(data)==desc["bytes"]
        return struct.unpack("<"+str(len(data)//4)+code,data)
    indices = values(array["indices"],"I")
    weights = values(array["weights"],"f")
    triangles = values(doc["triangles"],"I")
    targets = values(array["targets"],"f")
    strength = values(array["strengths"],"f")
    rest = values(doc["samples"],"f")[:3*base]
    assert weights==(1.,)*base and len(targets)==217*3*base
    assert len(strength)==217*len(ids)
    masks = {}
    offset = 0
    for k,drive in enumerate(spec["drives"]):
        part = drive["id"]
        start,end = ranges[part]
        n = COUNT[part]
        assert indices[offset:offset+n]==tuple(range(start,end)) and drive["pointCount"]==n
        faces = [triangles[i:i+3] for i in range(0,len(triangles),3) if start<=triangles[i]<end]
        assert all(start<=min(t)<=max(t)<end for t in faces)
        assert len(faces)==(128 if part=="inner" else 72)
        masks[part] = dict(first=start,count=n,faces=len(faces),channel=k)
        up = name in ("up","passUp")
        for t in range(217):
            assert abs(strength[t*len(ids)+k]-(.35 if part=="inner" else .65))<1.e-6
            for i in range(n):
                j = (t*base+offset+i)*3
                v = (i+start)*3
                assert targets[j]==rest[v] and targets[j+2]==rest[v+2]
                if (part=="inner")!=up or t<=18 or t>=204:
                    assert targets[j+1]==rest[v+1]
                elif 102<=t<=132:
                    goal = rest[v+1]+(.036 if up else -.036)+(0 if name=="flat" else .08*rest[v])
                    assert abs(targets[j+1]-goal)<1.e-8
        offset+=n
    return masks


def execute(job,worker,runtime,expected=0):
    env = os.environ.copy()
    paths = runtime.read_text().splitlines()
    assert len(paths)==3 and all(Path(d).is_dir() for d in paths)
    env["PATH"] = os.pathsep.join(paths+[str(Path(paths[-1])/"x64"),env["PATH"]])
    with (job/"engine.log").open("xb") as stream:
        code = subprocess.call([str(worker),"run","--job",str(job/"job.json")],
                               stdout=stream,stderr=subprocess.STDOUT,env=env,timeout=180)
    if code!=expected:
        print((job/"engine.log").read_bytes()[-1250:].decode("utf-8","replace"))
        if (job/"status.json").exists():
            print(read(job/"status.json"))
        raise RuntimeError("Unexpected worker status {} for {}".format(code,job.name))
    assert read(job/"status.json")["phase"]==("complete","failed","cancelled")[expected]
    assert (job/"result.json").exists()==(expected==0)


def run(core,worker,runtime,root):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    folder = root/"cache"/"pyrrha"
    folder.mkdir(parents=True)
    subprocess.run([str(core),"create",str(folder)],check=True,timeout=90)
    report = dict(schema=1,worker=stamp(worker),core=stamp(core),cases={})
    for title in ("damaged","cancelled"):
        duplicate = root/title/"cache"/"pyrrha"/"press"
        shutil.copytree(folder/"press",duplicate)
        if title=="damaged":
            with (duplicate/"input"/"targets.bin").open("r+b") as stream:
                stream.write(struct.pack("<f",.45))
            execute(duplicate,worker,runtime,1)
        else:
            (duplicate/"cancel.request").touch()
            execute(duplicate,worker,runtime,2)
        assert not (duplicate/"output"/"positions.bin").exists()
        report[title] = read(duplicate/"status.json")["phase"]
    for name in CASES:
        job = folder/name
        doc = read(job/"job.json")
        masks = check(job,doc)
        execute(job,worker,runtime)
        subprocess.run([str(core),"verify",str(job)],check=True,timeout=60)
        result = read(job/"result.json")
        assert stamp(job/"output"/"positions.bin")==result["outputHash"]
        with (job/"steps.csv").open(newline="") as stream:
            steps = list(csv.DictReader(stream))
        assert [int(v["step"]) for v in steps]==list(range(1,217))
        assert all(int(v["iterations"])>0 and float(v["fixed_error_m"])==0 for v in steps)
        with (job/"drives.csv").open(newline="") as stream:
            drives = list(csv.DictReader(stream))
        for part,m in masks.items():
            samples = drives[m["channel"]::len(masks)]
            assert len(samples)==216
            assert all(r["id"]==part and int(r["active"])==m["count"] and math.isfinite(float(r["max_error_m"]))
                       for r in samples)
        xyz = list(struct.iter_unpack("<fff",(job/"output"/"positions.bin").read_bytes()))
        count = doc["vertexCount"]
        assert len(xyz)==(doc["endFrame"]+1)*count and all(math.isfinite(d) for p in xyz for d in p)
        hold = xyz[(120//doc["physics"]["substeps"])*count:][:count]
        levels = {}
        for part,m in masks.items():
            i = m["first"]
            levels[part] = 1000*sum(p[1] for p in hold[i:i+m["count"]])/m["count"]
        report["cases"][name] = dict(blocks=masks,inputHash=doc["inputHash"],outputHash=result["outputHash"],
                meanMm=levels,peak=max(int(v["iterations"]) for v in steps),
                sha256={key:stamp(job/key) for key in ("job.json","result.json","steps.csv","drives.csv")})
        print(name,levels,flush=True)
    cases = report["cases"]
    assert cases["repeat"]["inputHash"]==cases["press"]["inputHash"]
    heights = {key:v["meanMm"] for key,v in cases.items()}
    assert abs(heights["pass"]["inner"])<.001 and abs(heights["pass"]["outer"]-heights["alone"]["outer"])<.1
    assert heights["press"]["inner"]<-1 and heights["press"]["outer"]>heights["alone"]["outer"]+1
    assert heights["up"]["outer"]>25 and heights["up"]["inner"]<heights["passUp"]["inner"]-1
    assert abs(heights["quiet"]["inner"])<.001 and heights["passUp"]["inner"]>34
    assert stamp(worker)==report["worker"] and stamp(core)==report["core"]
    with (root/"layers.json").open("x") as f:
        json.dump(report,f,allow_nan=False,indent=2)
    print(root.name,stamp(root/"layers.json"))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    for arg in ("core","worker","runtime","project"):
        parser.add_argument(arg,type=Path)
    parser.add_argument("--keep",action="store_true")
    opt = parser.parse_args()
    base = opt.project/"data" if (opt.project/"workspace.mel").is_file() else None
    if opt.keep:
        assert base is not None
        path = base/("layer-test-"+uuid4().hex[:8])
        path.mkdir()
        print(path.name,flush=True)
        run(opt.core,opt.worker,opt.runtime,path)
    else:
        with tempfile.TemporaryDirectory(prefix="Pyrrha-layers-",dir=base) as directory:
            run(opt.core,opt.worker,opt.runtime,Path(directory))
