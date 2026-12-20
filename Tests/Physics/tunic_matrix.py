"""Bind synchronized pressure plates, mesh witnesses and the terminal diagnostic to one report."""
import argparse
from pathlib import Path
import json
import re
import shutil
from uuid import uuid4

from pressure_study import load, stamp, save
from tunic_audit import check_evidence


def read_bundle(root, ref, document):
    folder, expected = ref
    assert re.fullmatch(r"[a-zA-Z0-9_-]+",folder)
    path = root/folder/document
    assert stamp(path)==expected
    return load(path)


def measured(line):
    if line["state"]!="measured":
        return dict(state=line["state"])
    result = {k:line[k] for k in ("xMm","tangentMm","state","spanMm","requiredMm",
                                 "slackMm","selected","intervalsMm")}
    result["hits"] = [dict(side=h["side"],local=h["local"],sign=h["normalSign"],
                           offset=h["depthMm"]-line["back"]["depthMm"]) for h in line["cloth"]]
    assert len(result["intervalsMm"])==len(result["hits"])+1
    return result


def inspect(source, item, report, audited, poses, target, pictures, used):
    scene = item["source"] if item["phase"]=="failed" else item
    assert all(item[k]==report[k] for k in ("job","name","phase","gapMm","grab"))
    assert re.fullmatch("[a-f0-9]{32}",item["job"]) and re.fullmatch("(Free|Lift)[0-9]{2}",item["name"])
    key = item["name"]
    failed = item["phase"]=="failed"
    row = dict(name=key, design=item["gapMm"], lift=item["grab"],failed=failed,
               scene=scene["scene"],job=item["job"],source=source,time=item["capture_and_solve_seconds"],
               views={}, pictures={})
    for name,entry in report["views"].items():
        details = {k:entry[k] for k in ("step","frame","gapMm")}
        for mode in ("target","proxy"):
            table = entry[mode]
            ref = table["focus"]
            details[mode] = dict(center=measured(ref["center"]),worst=measured(table["tightest"]),
                                 negative=table["shortOfSpace"])
            if failed:
                details[mode]["event"] = measured(ref["targetsecondM"])
        row["views"][name] = details
    if failed:
        incident = report["failure"]
        assert audited["failures"][key]==item["message"] and item["fallbackRestored"]
        body, = [c for c in incident["measurements"] if c["failed"]][:1]
        row.update(terminal=incident["frame"],collider=incident["collider"],
                   target=body["target"],proxy=body["proxy"],tracking=body["trackingMm"],
                   targetAddress=incident["targetAddress"],proxyAddress=incident["proxyAddress"],
                   gap=incident["rejected"]["gapMm"],step=incident["step"])
    else:
        verified = audited["versions"][key]
        assert verified["scene"] == item["scene"] and not verified["minGap"]["violations"]
        row.update(minimum=verified["combined"]["minimum"],
                   contacts=verified["solver"]["contacts"],grab=verified["grab"])
        for angle in ("front","hem"):
            for frame in (20,40,55,60,66,80,85,88,95,120):
                name = "{}-{}-{:03d}.png".format(key,angle,frame)
                pic = source+"-"+name
                asset = poses/"frames"/name
                assert stamp(asset)==pictures[name]
                used.add(name)
                with asset.open("rb") as raw,(target/"images"/pic).open("xb") as out:
                    shutil.copyfileobj(raw,out)
                assert stamp(target/"images"/pic)==pictures[name]
                row["pictures"][angle+str(frame)] = pic
    return row


def build(root, bundles):
    root = root.resolve()
    assert __debug__ and root.name=="data" and (root.parent/"workspace.mel").is_file()
    target = root/("pair-view-"+uuid4().hex[:10])
    target.mkdir()
    (target/"images").mkdir()
    cases = {}
    basis = {}
    proof = []
    inputs = {}
    for record in bundles:
        shot,sections,audit,captures = [record[i:i+2] for i in range(0,len(record),2)]
        source = read_bundle(root,shot,"shot.json")
        survey = read_bundle(root,sections,"sections.json")
        measured = read_bundle(root,audit,"audit.json")
        photos = read_bundle(root,captures,"poses.json")
        stem = source["id"]
        assert source["complete"] and re.fullmatch("PressPair_[0-9a-f]{12}",stem)
        assert stem==shot[0]==survey["id"]==measured["source"]==photos["id"]
        assert shot[1]==survey["sha256"]==measured["sha256"]==photos["sha256"]
        for k,v in survey["controls"].items():
            assert inputs.setdefault(k,v)==v
        fields = {k:source[k] for k in ("drape","grip","colliders","members","workerSha256")}
        fields.update({k:source["settings"][k] for k in ("substeps","strength","palm_strength","phases")})
        fields["reference"] = source.get("fromBound",source["bound"]["sceneSha256"])
        fields["probe"] = survey["probe"]
        fields["review"] = survey["review"]
        assert measured["probe"]==fields["probe"]
        if not basis:
            basis = fields
        assert fields==basis
        proof.append(dict(shot=shot,sections=sections,audit=audit,captures=captures))
        rows = {r["name"]:r for r in survey["rows"]}
        assert len(rows)==len(survey["rows"])==len(source["settings"]["gaps"])*2
        used = set()
        for item in source["versions"]:
            if item["name"]=="Drape":
                continue
            row = inspect(stem,item,rows[item["name"]],measured,root/captures[0],target,photos["images"],used)
            case = cases.setdefault(item["gapMm"],{})
            label = "lift" if item["grab"] else "free"
            assert label not in case
            case[label] = row
            scene = item["source"] if row["failed"] else item
            assert stamp(root.parent/"scenes"/stem/row["scene"])==scene["sceneSha256"]
            check_evidence(root.parent/"cache"/"pyrrha"/row["job"],item["evidence"])
        assert used==set(photos["images"])
    assert all(set(pair)=={"free","lift"} for pair in cases.values())
    data = [dict(design=gap,**cases[gap]) for gap in sorted(cases,reverse=True)]
    template = Path(__file__).with_suffix(".html")
    html = template.read_text(encoding="utf8").replace("__ROWS__",json.dumps(data,allow_nan=False))
    file = target/"index.html"
    with file.open("xb") as out:
        out.write(html.encode("utf8"))
    save(target/"sources.json",dict(inputs=inputs,reference=basis,series=proof,sha256=stamp(file)))
    print(target.name,stamp(file))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--bundle",nargs=8,action="append",required=True)
    args = parser.parse_args()
    build(args.root,args.bundle)
