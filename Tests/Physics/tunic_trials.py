"""Compare dual-garment pressure trials to their exact original binding and schedules."""
import argparse
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from lift_study import arrays, summary
from pressure_study import expected, extreme, import_bytes, load, read_rows, save, stamp
from tunic_audit import check_evidence, NAMES
from tunic_sections import address, mapping, verify_failure


def bundle(root, ref):
    name, digest, audit, evidence = ref
    assert re.fullmatch("PressPair_[a-f0-9]{12}", name)
    assert re.fullmatch("tunic-audit-[a-f0-9]{10}", audit)
    raw, proof = root/name/"shot.json", root/audit/"audit.json"
    assert stamp(raw) == digest and stamp(proof) == evidence
    meta, result = load(raw), load(proof)
    assert meta["complete"] and meta["id"] == result["source"] == name and result["sha256"] == digest
    assert meta["settings"]["phases"] == [36,66,80,100] and meta["settings"]["segments"] == 1
    bound = root.parent/"scenes"/name/"Bound.mb"
    assert stamp(bound) == meta["bound"]["sceneSha256"]
    return meta, result


def label(item):
    return ("Drape" if item["name"] == "Drape" else "Lift" if item["grab"] else "Free", item["gapMm"])


def blocks(directory):
    doc = load(directory/"job.json")
    for k in ("triangles","samples","colliderTriangles","motion"):
        yield k, import_bytes(directory, doc[k])
    for k, ref in doc["driveStreams"].items():
        yield k, import_bytes(directory, ref)


def compare_inputs(path, original, meta, sub, strength):
    # Compare the merged job as well as the two original garment identities.
    job = load(path/"job.json")
    ref = load(original/"job.json")
    spec = deepcopy(ref["physics"])
    assert spec["substeps"] == 6 and sub%6 == 0
    spec["substeps"] = sub
    body, = (c for c in spec["colliders"] if meta["colliders"][c["id"]] == "Forearm")
    assert body["strength"] == 64000
    body["strength"] = strength
    assert spec == job["physics"]
    for key in ("schemaVersion","backend","byteOrder","space","units","upAxis","startFrame","endFrame",
                "vertexCount","fps","topologyHash","clothId"):
        assert job[key] == ref[key], key
    old = dict(blocks(original))
    compared = {}
    for k, stream in blocks(path):
        stride = sub//6 if k in ("motion","targets","strengths") else 1
        common = stream[::stride]
        assert common.shape == old[k].shape and common.dtype == old[k].dtype
        assert common.tobytes() == old[k].tobytes(), (path, k, np.max(np.abs(common-old[k])))
        compared[k] = dict(samples=len(common), stride=stride, digest=sha256(common.tobytes()).hexdigest())
    assert set(compared) == set(old)
    if sub == 6 and strength == 64000:
        assert job["inputHash"] == ref["inputHash"]
    return compared


def read_pair(group):
    members = load(group/"pair.json")["members"]
    assert all(re.fullmatch("[0-9a-f]{32}", m["jobId"]) for m in members)
    return {m["clothId"]:m for m in members}


def match(group, reference, meta):
    settings = meta["settings"]
    sub, strength = settings["substeps"], settings["strength"]
    current, old = read_pair(group), read_pair(reference)
    assert current.keys() == old.keys()
    for uid, member in current.items():
        a = group.parent / member["jobId"]
        b = group.parent / old[uid]["jobId"]
        compare_inputs(a,b,meta,sub,strength)
    return dict(common=compare_inputs(group/"simulation",reference/"simulation",meta,sub,strength),
                reference=reference.name, sameInputs=all(m["inputHash"] == old[k]["inputHash"]
                                                       for k,m in current.items()))


def positions(jobs, item, index):
    folder = jobs/item["jobs"][index]
    doc = load(folder/"result.json")
    assert stamp(folder/doc["positions"]["path"]) == doc["outputHash"] == item["verification"][index]["outputHash"]
    return import_bytes(folder, doc["positions"])


def difference(jobs, a, b):
    row = dict(first=a["job"], second=b["job"])
    def iterations(item):
        return [int(r["iterations"]) for r in read_rows(jobs/item["job"]/"simulation"/"steps.csv")]
    before, after = iterations(a), iterations(b)
    assert len(before) == len(after)
    first_delta = next((i for i,(u,v) in enumerate(zip(before,after),1) if u != v), None)
    row["firstIterationDifference"] = first_delta
    for i, side in enumerate(NAMES):
        left, right = (positions(jobs, r, i) for r in (a,b))
        dist = np.linalg.norm(left.astype(float)-right, axis=2)*1000.
        frame, point = np.unravel_index(dist.argmax(), dist.shape)
        maxima = dist.max(axis=1)
        row[side] = dict(mm=float(dist.max()), frame=int(frame), vertex=int(point),
                         frameMax=maxima.tolist(), frameP95=np.percentile(dist,95,axis=1).tolist(),
                         firstAboveMm={str(d):next((f for f,m in enumerate(maxima) if m>d), None)
                                       for d in (.01,.1,1.,5.,10.)},
                         phases=[float(max(maxima[x:y])) for x,y in ((0,21),(21,61),(61,81),(81,86),(86,121))])
    return row


def timed_samples(folder, sub, count, doc, meta, contacts):
    rows = read_rows(folder/"substeps.csv")
    assert [int(r["step"]) for r in rows] == list(range(count+1))
    minimum = min(rows, key=lambda r: float(r["gap_m"]))
    assert float(minimum["gap_m"]) >= .000999
    span = [1000.*float(row["gap_m"]) for row in rows]
    arm, = [i for i,c in enumerate(doc["physics"]["colliders"]) if meta["colliders"][c["id"]] == "Forearm"]
    lines = contacts[arm::3]
    assert len(lines) in (count,count+1)
    series = dict(layers=span)
    for key, field in (("target","target_margin_m"), ("proxy","proxy_margin_m"), ("tracking","tracking_m")):
        series[key] = [None] + [1000.*float(r[field]) for r in lines]
    for key in ("iterations", "seconds"):
        series[key] = [None]+[float(r[key]) for r in read_rows(folder/"simulation"/"steps.csv")]
    held = [r for r in read_rows(folder/"simulation"/"drives.csv") if r["kind"] == "grab" and int(r["active"])
            and 60*sub <= int(r["step"]) <= 80*sub]
    i = int(minimum["step"])
    return dict(gapMm=span[i], frame=i/sub, step=i, faces=[int(minimum[k]) for k in ("first_face","second_face")],
                hold=extreme(held,"weighted_rms_m",sub,True), series=series)


def read_trial(jobs, root, meta, proof, item, reference, probe, review):
    key = item["name"]
    assert re.fullmatch(r"(Drape|Free[0-9]{2}|Lift[0-9]{2})", key)
    assert re.fullmatch("[0-9a-f]{32}",item["job"])
    folder = jobs/item["job"]
    check_evidence(folder,item["evidence"])
    raw = folder/"simulation"
    check_evidence(raw,item["combined"])
    doc = load(raw/"job.json")
    layout = mapping(meta, folder, doc, item)
    control = match(folder, jobs/reference["job"], meta)
    sub = meta["settings"]["substeps"]
    goal = expected(item, meta)
    sample, _, error = arrays(meta,raw,doc,goal)
    issue = None
    good = item["phase"] == "complete"
    assert (folder/"complete.json").exists() == good
    if not good:
        assert proof["failures"][key] == item["message"] and item["fallbackRestored"]
        details = root/item["job"]
        details.mkdir()
        if (raw/"contact-failure.bin").exists():
            _, issue = verify_failure(raw,item,meta,layout,doc,sample,review,probe,details)
        else:
            assert not ("insufficient clearance" in item["message"] or "tracking error" in item["message"])
            issue = dict(reason="other", detail=item["message"].split("Stack trace")[0])
            failed = re.search(r"Invalid CUDA world at step ([0-9]+)", item["message"])
            if failed:
                index = int(failed.group(1))
                issue.update(step=index, frame=index/sub)
            if "Newton Iteration Exits with Max Iteration" in item["message"]:
                assert failed
                issue["limit"] = "newton"
    row, contacts = summary(meta,raw,doc,item,issue,status_root=folder)
    row.update(job=folder.name, captureS=item["capture_seconds"])
    if issue and issue.get("step"):
        assert issue["step"] == row["steps"] + 1
    stats = timed_samples(folder, sub, row["steps"], doc, meta, contacts)
    for contact in row["contacts"].values():
        for entry in contact.values():
            if isinstance(entry,dict) and "cloth_face" in entry:
                entry["address"] = address(layout,entry["cloth_face"])
    if good:
        done = proof["versions"][key]
        assert done["scene"] == item["scene"] and not done["minGap"]["violations"]
        assert abs(done["combined"]["minimum"]["gapMm"]-stats["gapMm"]) < 1.e-9
        assert not (raw/"contact-failure.bin").exists()
        for m, check, j in zip(meta["members"],item["verification"],item["jobs"]):
            assert check["samples"] == 121*m["vertices"] and check["componentMm"] < .001
            check_evidence(jobs/j,check["evidence"])
        row.update(grabStats=done["grab"],scene=item["scene"],
                   hem={side:{k:v for k,v in m["hem"].items() if not isinstance(v,list)}
                        for side,m in done["members"].items()})
    return dict(**row, layer=stats, match=control, source=meta["id"], substeps=sub,
                strength=meta["settings"]["strength"], placementErrorMm=error,
                inputHash=doc["inputHash"],worker=meta["workerSha256"])


def run(data, refs, trials, probe, review):
    assert __debug__ and data.name == "data" and (data.parent/"workspace.mel").is_file()
    jobs = data.parent/"cache/pyrrha"
    root = data/("pair-trials-"+uuid4().hex[:10])
    root.mkdir()
    report = dict(version=1,references=refs,trials=trials,probe=stamp(probe),review=stamp(review),
                  rows=[], comparisons=[])
    controls = {}
    original, _ = bundle(data,refs[0])
    bound = original["bound"]["sceneSha256"]
    for ref in refs:
        meta, proof = bundle(data,ref)
        assert meta["workerSha256"] == original["workerSha256"]
        assert meta["bound"]["sceneSha256"] == bound or meta["fromBound"] == bound
        for r in meta["versions"]:
            assert label(r) not in controls
            controls[label(r)] = (meta, proof, r)
    selected = []
    wanted = set()
    for ref in trials:
        meta, proof = bundle(data,ref)
        assert meta["fromBound"] == bound and meta["referenceWorkerSha256"] == original["workerSha256"]
        assert meta["settings"]["workers"] == [meta["referenceWorkerSha256"],meta["workerSha256"]]
        assert meta["settings"]["bound"] == refs[0][:2]
        for k in ("colliders","members","grip","drape","axis","originCm","armXCm"):
            assert meta[k] == original[k]
        for item in meta["versions"]:
            wanted.add(label(item))
            selected.append((meta,proof,item))
    assert len({m["workerSha256"] for m,_,_ in selected}) == 1
    seen = set()
    groups = {}
    for meta,proof,item in [controls[k] for k in sorted(wanted)] + selected:
        assert item["job"] not in seen
        seen.add(item["job"])
        assert report["probe"] == proof["probe"] or meta["workerSha256"] == original["workerSha256"]
        name = label(item)
        ref = controls[name][2]
        row = read_trial(jobs,root,meta,proof,item,ref,probe,review)
        report["rows"].append(row)
        if item["phase"] == "complete":
            groups.setdefault((name,row["strength"],row["substeps"]),[]).append(item)
        print(meta["id"], item["name"], name[1], row["phase"], row["contacts"]["Forearm"]["visible"]["mm"],
              flush=True)
    for group in groups.values():
        for a,b in combinations(group,2):
            report["comparisons"].append(difference(jobs,a,b))
    assert stamp(probe) == report["probe"] and stamp(review) == report["review"]
    print(root.name,save(root/"data.json",report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("probe", type=Path)
    parser.add_argument("review", type=Path)
    for flag in ("reference","trial"):
        parser.add_argument("--"+flag,nargs=4,action="append",required=True,
                            metavar=("SHOT","SHA256","AUDIT","AUDIT_SHA256"))
    args = parser.parse_args()
    run(args.data.resolve(),args.reference,args.trial,args.probe.resolve(),args.review.resolve())
