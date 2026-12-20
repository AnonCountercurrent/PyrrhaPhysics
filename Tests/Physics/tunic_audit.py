"""Verify separate cloth streams, the shared receipt and whole-frame triangle gaps."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from pressure_study import import_bytes, load, read_rows, records, save, stamp, extreme
from pressure_geometry import actual, cast, pair

NAMES = ("outer", "inner")


def check_evidence(directory, evidence):
    for key, digest in evidence.items():
        assert Path(key).name == key and stamp(directory/key) == digest, (directory, key)


def shapes(meta, job, verification, simulation=None):
    check_evidence(job, verification["evidence"])
    doc = load(job/"result.json")
    original = load(job/"job.json")
    assert doc["physics"] == original["physics"] and doc["jobId"] == job.name
    assert doc["inputHash"] == verification["inputHash"] == original["inputHash"]
    assert doc["outputHash"] == verification["outputHash"]
    assert (doc["startFrame"], doc["fps"]) == (0,30)
    geo = import_bytes(job, doc["positions"])
    assert geo.shape == (doc["endFrame"]+1, doc["vertexCount"], 3)
    assert np.isfinite(geo).all()
    assert stamp(job/doc["positions"]["path"]) == doc["outputHash"]
    assert [sha256(x.tobytes()).hexdigest() for x in geo] == doc["frameHashes"]
    faces = import_bytes(job, original["triangles"])
    assert np.array_equal(geo[0], import_bytes(job, original["samples"])[0])
    assert records(job, simulation) == verification["collisionBytes"]
    p = original["physics"]
    assert p["selfContact"] and p["material"]["thickness"] == .001 and p["gravityY"] == -9.81
    sub = p["substeps"]
    surface = import_bytes(job, original["colliderTriangles"])
    samples = import_bytes(job, original["motion"])
    assert len(samples) == (len(geo)-1)*sub+1
    targets = {}
    loc = {}
    v = f = 0
    for c in p["colliders"]:
        ident = c["id"]
        assert c["radius"] == .0005
        nv, nf = c["vertexCount"], c["faceCount"]
        loc[ident] = surface[f:f+nf]
        targets[ident] = samples[:,v:v+nv]
        v += nv
        f += nf
    assert f == len(surface) and v == samples.shape[1]
    proxy = actual(job/doc["contactSurfaces"]["path"], p["colliders"], targets, sub, len(geo))
    targets = {meta["colliders"][i]:(x[::sub], loc[i]) for i,x in targets.items()}
    proxies = {meta["colliders"][i]:(x, loc[i]) for i,x in proxy.items()}
    return (geo, faces), targets, proxies, doc


def min_at(values, required=1.):
    below = np.flatnonzero(values < required-.001)
    touch = np.flatnonzero(values < 1e-7)
    return dict(mm=float(min(values)), frame=int(values.argmin()), violations=len(below),
                firstBelow=int(below[0]) if len(below) else None, intersections=len(touch),
                firstIntersection=int(touch[0]) if len(touch) else None)


def check_series(group, item, docs, gaps):
    check_evidence(group, item["evidence"])
    check_evidence(group/"simulation", item["combined"])
    finished = load(group/"complete.json")
    data = load(group/"mapping.json")
    assert finished["mappingHash"] == stamp(group/"mapping.json")
    assert data["groupId"] == finished["groupId"] == group.name
    assert stamp(group/"substeps.csv") == data["stepHash"]
    assert stamp(group/"layers.csv") == data["gapHash"]
    sub = data["substeps"]
    for doc in docs:
        i = doc["layers"]["index"]
        assert doc["layers"]["groupId"] == group.name
        assert finished["results"][i] == stamp(group.parent/doc["jobId"]/"result.json")
        m = data["members"][i]
        for key in ("jobId", "clothId", "inputHash", "topologyHash", "vertexCount"):
            assert m[key] == doc[key]
    steps = read_rows(group/"substeps.csv")
    frames = read_rows(group/"layers.csv")
    assert len(steps) == data["stepSamples"] == sub*(len(frames)-1)+1
    assert [int(r["step"]) for r in steps] == list(range(len(steps)))
    assert [int(r["frame"]) for r in frames] == list(range(len(gaps)))
    values = np.asarray([float(r["gap_m"]) for r in steps])*1000
    assert np.isfinite(values).all() and min(values) >= .999
    for t,row in enumerate(steps):
        for j,k in enumerate(("first_face","second_face")):
            assert 0 <= int(row[k]) < data["members"][j]["faceCount"]
        if t%sub == 0:
            for k in ("gap_m", "first_face", "second_face"):
                assert row[k] == frames[t//sub][k]
    error = float(abs(gaps-values[::sub]).max())
    assert error < 1.e-7, error
    step = int(values.argmin())
    low = item["closest"]
    assert step == low["step"] and abs(values[step]-low["gapMm"]) < 1e-10
    faces = [int(steps[step][k]) for k in ("first_face","second_face")]
    assert low["faces"] == [faces[d["layers"]["index"]] for d in docs]
    return dict(minimum=low, disagreementMm=error, steps=len(steps), within1p1=int((values<=1.1).sum()))


def event_diagnostics(meta, root, doc, mapping=None):
    p = doc["physics"]
    sub = p["substeps"]
    steps = read_rows(root/"steps.csv")
    count = doc["endFrame"]*sub
    assert [int(r["step"]) for r in steps] == list(range(1, count+1))
    result = dict(advanceSeconds=sum(float(r["seconds"]) for r in steps),
                  maxIterations=max(int(r["iterations"]) for r in steps), contacts={})
    contacts = read_rows(root/"contact.csv")
    assert len(contacts) == count*len(p["colliders"])
    for i,c in enumerate(p["colliders"]):
        rows = [r for r in contacts if int(r["collider"]) == i]
        assert [int(r["step"]) for r in rows] == list(range(1, count+1))
        name = meta["colliders"][c["id"]]
        tracking = extreme(rows,"tracking_m",sub,True)
        target = extreme(rows,"target_margin_m",sub)
        proxy = extreme(rows,"proxy_margin_m",sub)
        assert tracking["mm"] <= .5000001 and min(proxy["mm"],target["mm"]) >= -.001001
        if mapping:
            for record in (target,proxy,tracking):
                m, = (m for m in mapping["members"]
                      if m["faceBase"] <= record["cloth_face"] < m["faceBase"]+m["faceCount"])
                record["clothId"] = m["clothId"]
                record["local"] = record["cloth_face"]-m["faceBase"]
        result["contacts"][name] = dict(tracking=tracking, targetMargin=target, proxyMargin=proxy)
    return result


def grip_stats(meta, root, item, mesh, doc, joint):
    original = load(root/"job.json")
    channels = original["physics"]["drives"]
    sub = original["physics"]["substeps"]
    if not any(d["kind"] == "grab" for d in channels):
        return None
    channel, = (i for i,d in enumerate(channels) if d["kind"] == "grab")
    grip = channels[channel]
    first = sum(c["pointCount"] for c in channels[:channel])
    assert grip["id"] == meta["grip"] and grip["bindFrame"] == 20
    for d in channels:
        assert d["kind"] in ("grab","follow")
    count = grip["pointCount"]
    raw = {k:import_bytes(root,v) for k,v in original["driveStreams"].items()}
    ids = raw["indices"][first:first+count]
    weights = raw["weights"][first:first+count].astype(float)
    goals = raw["targets"][::sub,first:first+count]
    aims = raw["strengths"][:,channel]
    times = np.arange(len(aims))/sub
    shape = np.interp(times, [0,20,25,60,80,85,120], [0,0,1,1,1,0,0]) * item["grab"]
    assert abs(aims-shape).max() < 1e-5
    drift = np.linalg.norm(mesh[0][:,ids].astype(float)-goals,axis=-1)*1000.
    index = meta["members"][0]["hem"][0]
    i, = np.flatnonzero(ids==index)
    assert weights[i] == 1.
    hold = slice(60,81)
    rows = [row for row in read_rows((joint/"simulation" if joint else root)/"drives.csv")
            if row["kind"] == "grab"]
    assert len(rows) == len(aims)-1
    assert all(int(row["step"]) == t and abs(float(row["strength"])-aims[t])<1e-6
               for t,row in enumerate(rows,1))
    data = dict(points=count, focus=int(index), weights=float(weights.sum()),
                bindErrorMm=float(drift[20].max()), enabled=bool(item["grab"]))
    if item["grab"]:
        release = next(t for t,row in enumerate(rows,1) if t>80*sub and not int(row["active"]))
        assert release == 85*sub and not any(int(row["active"]) for row in rows[release-1:])
        held = [r for r in rows if 60*sub <= int(r["step"]) <= 80*sub]
        data.update(holdFocusMaxMm=float(drift[hold,i].max()), holdAllMaxMm=float(drift[hold].max()),
                    holdSubMax=extreme(held,"max_error_m",sub,True),
                    holdRms=extreme(held,"weighted_rms_m",sub,True), release=release/sub)
    else:
        assert not any(int(row["active"]) for row in rows)
    return data


def rise(mesh, index):
    p = mesh[0][:,index].astype(float)*1000.
    speed = np.linalg.norm(np.diff(p,axis=0),axis=1)*30.
    return dict(index=index, yMm=list(p[:,1]), liftMm=p[60,1]-p[20,1], dropMm=p[80,1]-p[120,1],
                speedMmPerSec=list(speed), atReleaseMmPerSec=speed[85],
                releasePeakMmPerSec=max(speed[85:120]), tailPeakMmPerSec=max(speed[-12:]))


def front(meshes, body):
    # Fixed world rays are a sparse order test. Record folds and open ends.
    axis = np.asarray((0.,0.,1.))
    counters = dict(tested=0, both=0, missing=0, reversed=0, folded=0, firstReversal=None)
    rays = []
    for t in range(len(body[0])):
        for y in (900., 990., 1120.):
            for x in (-70.,0.,65.,100.):
                def hits(layer):
                    return [p for p in cast(layer[0][t],layer[1],(0.,y,0.),axis,x) if p["mm"]>0.]
                rear = hits(body)
                if not rear:
                    continue
                back = rear[-1]["mm"]
                inside = [[p["mm"] for p in hits(m) if p["mm"]>=back] for m in meshes]
                outer,inner = inside
                counters["tested"] += 1
                if not (outer and inner):
                    counters["missing"] += 1
                    continue
                counters["both"] += 1
                counters["folded"] += int(max(map(len,inside))>1)
                witness = dict(frame=t, xMm=x, yMm=y, bodyMm=back, outerMm=outer, innerMm=inner)
                if min(outer) < max(inner)-1e-5:
                    counters["reversed"] += 1
                    if not counters["firstReversal"]:
                        counters["firstReversal"] = witness
                if t in (0,20,60,65,80,85,95,120):
                    rays.append(witness)
    return dict(**counters, witnesses=rays)


def measure(folder, probe, jobs, meta, item, solo):
    variant = item["independent"] if solo else item
    name = item["name"]+("Separate" if solo else "")
    group = None if solo else jobs/item["job"]
    paths = [jobs/i for i in variant["jobs"]]
    members = [shapes(meta, job, report, group/"simulation" if group else None)
               for job,report in zip(paths, variant["verification"])]
    meshes, targets, proxies, docs = zip(*members)
    for i, (m,d) in enumerate(zip(meta["members"],docs)):
        assert m["clothId"] == d["clothId"] and m["topologyHash"] == d["topologyHash"]
        assert m["vertices"] == d["vertexCount"] and len(meshes[i][1]) == m["triangles"]
        assert d["inputHash"] == item["verification"][i]["inputHash"]
        assert d["physics"]["colliders"] == docs[0]["physics"]["colliders"]
    for tag in targets[0]:
        assert np.array_equal(targets[0][tag][0], targets[1][tag][0])
        if group:
            assert np.array_equal(proxies[0][tag][0], proxies[1][tag][0])
    measured, digest = pair(folder,name,probe,*meshes)
    gaps = measured["gap_mm"]
    report = dict(table=digest, scene=variant["scene"], minGap=min_at(gaps), gapsMm=gaps.tolist(),
                  grab=grip_stats(meta,paths[0],item,meshes[0],docs[0],group),
                  order=front(meshes,targets[0]["Body"]), members={})
    if group:
        report["combined"] = check_series(group,item,docs,gaps)
        assert not report["minGap"]["violations"]
        simulation = group/"simulation"
        report["solver"] = event_diagnostics(meta,simulation,load(simulation/"job.json"),load(group/"mapping.json"))
        report["seconds"] = item["capture_and_solve_seconds"]
    else:
        report["seconds"] = sum(p["capture_and_solve_seconds"] for p in variant["parts"])
    for i, side in enumerate(NAMES):
        member = dict(hem=rise(meshes[i],meta["members"][i]["hem"][0]),
                      selfGap=min_at(measured["garment_mm" if i == 0 else "body_mm"]), contacts={})
        report["members"][side] = member
        if not group:
            member["solver"] = event_diagnostics(meta,paths[i],docs[i])
        for tag in targets[i]:
            distances = {}
            for kind, surface in (("target", targets[i][tag]), ("proxy", proxies[i][tag])):
                field, sha = pair(folder,name+"-"+side+"-"+tag+"-"+kind,probe,meshes[i],surface)
                values = field["gap_mm"]
                distances[kind] = dict(**min_at(values), sha256=sha)
                assert distances[kind]["violations"] == 0
            member["contacts"][tag] = distances
    return name, report, meshes


def compare(first, second):
    result = {}
    for side,a,b in zip(NAMES, first, second):
        assert np.array_equal(a[1],b[1])
        distances = np.linalg.norm(a[0].astype(float)-b[0],axis=-1)*1000.
        top, vertex = np.unravel_index(distances.argmax(), distances.shape)
        result[side] = dict(valueMm=float(distances.max()), frame=int(top), vertex=int(vertex),
                            beforeMm=float(distances[:21].max()), heldMm=float(distances[60:81].max()),
                            endMm=float(distances[-1].max()), maxFrameMm=distances.max(axis=1).tolist(),
                            p95FrameMm=np.percentile(distances,95,axis=1).tolist())
    return result


def run(path, digest, probe):
    assert stamp(path) == digest
    meta = load(path)
    assert meta["complete"] and path.parent.name == meta["id"] and path.name == "shot.json"
    project = path.resolve().parents[2]
    root = project/"data"/("tunic-audit-"+uuid4().hex[:10])
    root.mkdir()
    jobs = project/"cache"/"pyrrha"
    scenes = project/"scenes"/meta["id"]
    assert stamp(scenes/meta["bound"]["scene"]) == meta["bound"]["sceneSha256"]
    report = dict(source=meta["id"], sha256=digest, probe=stamp(probe), versions={}, comparisons={}, failures={})
    saved = {}
    for item in meta["versions"]:
        assert re.fullmatch("[A-Za-z0-9]+",item["name"]) and re.fullmatch("[a-f0-9]{32}",item["job"])
        assert stamp(scenes/item["source"]["scene"]) == item["source"]["sceneSha256"]
        group = jobs/item["job"]
        check_evidence(group,item["evidence"])
        if item["phase"] == "failed":
            assert not (group/"complete.json").exists()
            report["failures"][item["name"]] = item["message"]
            continue
        for solo in ([False, True] if "independent" in item else [False]):
            variant = item["independent"] if solo else item
            assert stamp(scenes/variant["scene"]) == variant["sceneSha256"]
            name, metrics, geometry = measure(root,probe,jobs,meta,item,solo)
            report["versions"][name] = metrics
            saved[name] = geometry
            print(name, metrics["minGap"], flush=True)
    for a,b in (("Free","Drape"),("Lift","Free"),("Free","FreeSeparate"),
                ("Lift","LiftSeparate"),("LiftSeparate","FreeSeparate")):
        if a in saved and b in saved:
            report["comparisons"][a+"-"+b] = compare(saved[a],saved[b])
    assert stamp(path) == digest and stamp(probe) == report["probe"]
    print(root.name,save(root/"audit.json",report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("shot", type=Path)
    parser.add_argument("digest")
    parser.add_argument("probe", type=Path)
    args = parser.parse_args()
    run(args.shot,args.digest,args.probe)
