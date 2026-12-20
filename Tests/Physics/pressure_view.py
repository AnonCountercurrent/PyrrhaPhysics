"""Export an offline matrix of actual pressure observations with no extrapolated results."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4


def checked(file, expected):
    data = file.read_bytes()
    if sha256(data).hexdigest()!=expected:
        raise ValueError("Modified source: "+file.name)
    return data


def extract(project, row, item, meta):
    assert re.fullmatch("[a-f0-9]{32}",row["job"]) and item["job"]==row["job"]
    root = project/"cache"/"pyrrha"/item["job"]
    job = json.loads(checked(root/"job.json",item["captureSha256"]))
    state = json.loads(checked(root/"status.json",item["evidence"]["status.json"]))
    assert job["jobId"]==item["job"] and row["verified"]==(state["phase"]=="complete")
    assert item["phase"]==state["phase"] and row["gapMm"]==item["gapMm"]
    assert state["completed"]==row["frames"] and not row["centerChanges"]
    sub = row["substeps"]
    assert job["physics"]["substeps"]==sub and row["phases"]==meta["settings"]["phases"]
    index, = [i for i,c in enumerate(job["physics"]["colliders"])
              if meta["colliders"][c["id"]]=="Forearm"]
    assert job["physics"]["colliders"][index]["strength"]==row["strength"]
    text = checked(root/"contact.csv",item["evidence"]["contact.csv"]).decode("ascii")
    arm = [r for r in csv.DictReader(text.splitlines()) if int(r["collider"])==index]
    fields = (("target_margin_m","visible",min),("proxy_margin_m","proxy",min),
              ("tracking_m","tracking",max))
    info = row["stats"]["contacts"]["Forearm"]
    assert info["rows"]==len(arm) and len(arm)<=120*sub
    for name,key,method in fields:
        i = method(range(len(arm)),key=lambda i:float(arm[i][name]))
        assert i+1==info[key]["step"] and abs(1000*float(arm[i][name])-info[key]["mm"])<1.e-10
    assert [int(r["step"]) for r in arm]==list(range(1,len(arm)+1))
    if row["verified"]:
        assert len(arm)==120*sub and not row["failure"]
        checked(root/"result.json",item["resultSha256"])
    else:
        assert not (root/"result.json").exists() and row["failure"]["message"]==state["message"]
        assert len(arm)<=row["failure"]["step"]
    curve = [[round(float(r[name])*1000,7) for name,_,_ in fields] for r in arm]
    return dict(row,curve=curve,target=item["targetMm"])


def run(file,digest):
    if not __debug__:
        raise RuntimeError("Assertions required")
    grid = json.loads(checked(file,digest))
    folder = file.resolve().parent
    project = folder.parents[1]
    assert folder.parent==project/"data" and re.fullmatch("pressure-grid-[a-f0-9]{8}",folder.name)
    data = {}
    for source,h in grid["sources"].items():
        assert re.fullmatch("Pressure_[a-f0-9]{12}",source)
        meta = json.loads(checked(project/"data"/source/"pressure.json",h))
        assert meta["id"]==source
        for item in meta["versions"]:
            assert item["job"] not in data
            data[item["job"]] = (item,meta)
    result = [extract(project,r,*data.pop(r["job"])) for r in grid["rows"]]
    assert not data
    payload = json.dumps(dict(source=folder.name,rows=result),ensure_ascii=True,
                         separators=(",",":"),allow_nan=False).replace("<","\\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    assert template.count("__DATA__")==1
    content = template.replace("__DATA__",payload).encode("utf8")
    out = folder.parent/("pressure-view-"+uuid4().hex[:8])
    out.mkdir()
    with (out/"index.html").open("xb") as f:
        f.write(content)
    print(out.name,sha256(content).hexdigest())


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("file",type=Path)
    p.add_argument("digest")
    run(**vars(p.parse_args()))
