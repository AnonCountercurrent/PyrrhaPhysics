"""Cross-check a pressure/lift strength study and publish a local offline review page."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import struct
from uuid import uuid4

from pressure_study import load, save, stamp

ANGLES = dict(front=(20,40,53,60,66,80,84,85,87,90,100,120),end=(53,60,66,80,85,87),under=(60,80,85))
REJECTED = ("report","target","proxy","tracking")


def directory(path, parent, pattern):
    assert path.resolve().parent == parent.resolve() and re.fullmatch(pattern,path.name)
    return path


def pictures(root, doc, sha, digest):
    path = root/"poses.json"
    assert stamp(path)==digest and load(root/"result.json")["ok"]
    pack = load(path)
    assert pack["id"] == doc["id"] and pack["sha256"]==sha
    expected = []
    for item in doc["versions"]:
        if item["phase"] == "complete":
            expected.extend("{}-{}-{:03d}.png".format(item["name"],view,t)
                            for view,frames in ANGLES.items() for t in frames)
        else:
            expected.extend(item["name"]+"-"+key+".png" for key in REJECTED)
    assert len(expected)==len(set(expected)) and set(expected)==set(pack["images"])
    assert re.search(r"Captured {} images {}".format(len(expected),digest),
                     (root/"steps.log").read_text(encoding="utf-8"))
    for name, checksum in pack["images"].items():
        assert re.fullmatch("(Free|Lift)[0-9]{2}-[a-z]+(-[0-9]{3})?[.]png",name)
        file = root/"frames"/name
        assert stamp(file)==checksum
        with file.open("rb") as source:
            header = source.read(24)
        assert header[:8]==b"\x89PNG\r\n\x1a\n" and min(struct.unpack_from(">II",header,16))>=450
    return len(expected)


def spec(settings):
    fields = deepcopy(settings)
    fields.pop("bound",None)
    del fields["strength"]
    return fields


def physics(manifest, names, strength):
    data = deepcopy(manifest)
    del data["jobId"], data["inputHash"]
    bodies = data["physics"]["colliders"]
    body, = (o for o in bodies if names[o["id"]]=="Forearm")
    assert body["strength"]==strength
    del body["strength"]
    return data


def extract(stats, info, doc, job, folder):
    assert stats["job"] == info["job"] == job.name
    assert all(stats[k] == info[k] for k in ("name","phase","grab","gapMm"))
    assert stamp(job/"job.json") == info["captureSha256"]
    assert stamp(folder/stats["name"]/"section.json") == stats["section"]
    for name, digest in info["evidence"].items():
        assert Path(name).name == name and stamp(job/name) == digest
    for field in (key for key in stats if key.endswith(("-proxy","-target"))):
        assert stamp(folder/stats["name"]/(field+".csv")) == stats[field]["csv"]
    result = {k:stats[k] for k in ("name","job","phase","grab","gapMm","steps","frames","contacts","self",
                                  "maxIterations","advanceS","elapsedS","layers")}
    problem = stats["failure"]
    if problem:
        assert stats["phase"] == "failed" and not (job/"result.json").exists()
        assert problem["reason"] in ("tracking","clearance") and problem["step"]==stats["steps"]+1
        measurement, = (r for r in problem["measurements"] if doc["colliders"][r["id"]] == problem["collider"])
        result["first"] = dict(frame=problem["frame"],step=problem["step"],collider=problem["collider"],
                               reason=problem["reason"], centerMm=problem["scheduledMm"],
                               nearestMm=[1000*x for x in problem["witnesses"]["target"]["secondM"]],
                               targetMm=measurement["target"]["marginMm"],proxyMm=measurement["proxy"]["marginMm"],
                               trackingMm=measurement["trackingMm"],digest=problem["record"])
    else:
        assert stats["phase"]=="complete" and stats["frames"]==121
        assert stamp(job/"result.json")==info["resultSha256"]
        assert stamp(job/"output"/"positions.bin")==load(job/"result.json")["outputHash"]
        assert info["allPoints"] and info["reopenedHash"]==load(job/"job.json")["inputHash"]
    motion = stats["motion"]
    for key in ("grip","settle"):
        if key in motion:
            result[key] = motion[key]
    hem = motion["hem"]
    result.update(heights=hem["heightChangeMm"],velocityMmS=hem["velocityMmS"])
    assert len(result["heights"])==stats["frames"]
    return result


def run(batches):
    if not __debug__:
        raise RuntimeError("Assertions required")
    root = Path(batches[0][0]).resolve().parents[1]
    assert root.name == "data" and (root.parent/"workspace.mel").is_file()
    reference = base = None
    source = {}
    rows = {}
    jobs = set()
    index = dict(version=1, columns=[], views=ANGLES, rejected=REJECTED)
    for path, sha, gui, receipt in batches:
        file = Path(path).resolve()
        folder = directory(file.parent,root,"lift-study-[0-9a-f]{8}")
        assert file.name=="study.json" and stamp(file)==sha
        summary = load(file)
        collection = directory(root/summary["source"],root,"PressureLift_[0-9a-f]{12}")
        shot = collection/"lift.json"
        assert stamp(shot)==summary["sha256"]
        doc = load(shot)
        assert doc["id"]==collection.name
        settings = summary["settings"]
        assert settings==doc["settings"]
        strength = settings["strength"]
        assert strength not in rows
        if reference is None:
            reference, base = doc, summary
            index["options"] = spec(settings)
            index["spacing"] = {key:value["pairs"] for key,value in summary["schedules"].items()}
        else:
            assert doc["sourceBoundSha256"]==reference["boundSha256"]
            assert settings["bound"]==[reference["id"],base["sha256"]]
            assert summary["inputs"]==base["inputs"]
            assert all(summary[k]==base[k] for k in ("probe","review","schedules"))
            assert spec(settings)==index["options"]
            assert all(doc[k]==reference[k] for k in ("binding","topologyHash","clothId","colliders","grip",
                                                     "other","workerSha256","palmClearance","hem","armXCm"))
        scenes = root.parent/"scenes"/doc["id"]
        assert stamp(scenes/"Bound.mb")==doc["boundSha256"]
        count = pictures(directory(root/gui,root,"gui-[0-9a-f]{32}"),doc,summary["sha256"],receipt)
        result = dict(source=doc["id"],sourceSha256=summary["sha256"],study=folder.name,sha256=sha,images=count,
                      gallery=gui,receipt=receipt,strength=strength,rows=[])
        assert len(summary["rows"])==len(doc["versions"])==len(settings["gaps"])*2
        for item, stats in zip(doc["versions"],summary["rows"]):
            job = directory(root.parent/"cache"/"pyrrha"/item["job"],root.parent/"cache"/"pyrrha","[a-f0-9]{32}")
            assert job.name not in jobs
            jobs.add(job.name)
            for key in ("input","scene"):
                if key in item:
                    assert Path(item[key]).name==item[key] and stamp(scenes/item[key])==item[key+"Sha256"]
            meta = physics(load(job/"job.json"),doc["colliders"],strength)
            assert source.setdefault(item["name"],meta)==meta
            for stream in (job/"input").glob("*.bin"):
                group = str(item["grab"]) if stream.name=="strengths.bin" else (
                    str(item["gapMm"]) if stream.name=="motion.bin" else "all")
                assert stamp(stream)==summary["inputs"][stream.name+"/"+group]
            result["rows"].append(extract(stats,item,doc,job,folder))
        rows[strength] = result
        result["completed"] = sum(r["phase"]=="complete" for r in result["rows"])
        print(strength, result["completed"], count, flush=True)
    index["columns"] = [rows[k] for k in sorted(rows)]
    assert len(rows)>=2
    view = root/("lift-view-"+uuid4().hex[:8])
    view.mkdir()
    payload = (json.dumps(index, ensure_ascii=False, allow_nan=False, separators=(",",":"))
               .replace("<", "\\u003c").replace(">", "\\u003e"))
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    assert template.count("%%DATA%%")==1
    (view/"index.html").write_text(template.replace("%%DATA%%",payload),encoding="utf8")
    print(view.name,save(view/"cases.json",index),stamp(view/"index.html"))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch",nargs=4,action="append",required=True,dest="batches")
    run(**vars(parser.parse_args()))
