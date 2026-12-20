"""Independent measurements of grip timing, slip and velocity on paired contact shots."""
import json
import subprocess
from hashlib import sha256
import struct

import numpy as np

from pressure_study import extreme, import_bytes, load, read_rows, stamp


def f32_error(a, b):
    return np.linalg.norm(np.asarray(a, float)-b, axis=-1)*1000


def motion(review, job, doc):
    path = job/"result.json"
    options = dict(schemaVersion=1, manifestSha256=stamp(path), clothId=doc["clothId"],
                   outputHash=load(path)["outputHash"], startFrame=0, endFrame=120,
                   intervals=12, stepP95Mm=.2, peakMm=1., driftP95Mm=1.)
    p = subprocess.run([str(review), "motion", "--input", str(path)], input=json.dumps(options).encode(),
                       capture_output=True, timeout=60)
    assert p.returncode == 0, p.stdout[-400:]
    event = json.loads(p.stdout.splitlines()[-1])
    assert event["jobId"] == job.name and event["phase"] == "complete"
    assert all(event[k] == v for k, v in options.items())
    a = event["whole"]
    return dict(tail=a["tail"], twoWindows=a["twoWindows"], firstPass=a["firstPass"])


def tracking(meta, item, job, doc, xyz, steps, review):
    sub = doc["physics"]["substeps"]
    channels = doc["physics"]["drives"]
    assert len(channels) == 3 and not doc["physics"]["fixedWorldVertices"]
    streams = {k:import_bytes(job, ref) for k, ref in doc["driveStreams"].items()}
    ids, weights = streams["indices"], streams["weights"].astype(float)
    targets, strengths = streams["targets"], streams["strengths"]
    rows = read_rows(job/"drives.csv")
    assert len(rows) == 3*steps
    data = {}
    start = 0
    header = []
    for i, channel in enumerate(channels):
        uid = channel["id"]
        end = start + channel["pointCount"]
        verts, w = ids[start:end], weights[start:end]
        assert len(set(verts)) == len(verts) and np.all(w > 0) and np.all(w <= 1)
        strength = strengths[:, i]
        if uid == "follow":
            label = "follow"
            assert np.all(strength == 1)
        elif uid == meta["grip"]:
            label = "grip"
            t = np.arange(120*sub+1)/sub
            wanted = np.interp(t, [0,20,25,80,85,120], [0,0,1,1,0,0]) * int(item["grab"])
            assert np.max(abs(strength - wanted)) < .00001
            assert set(meta["hem"]).issubset(verts)
        else:
            label = "other"
            assert uid == meta["other"] and np.all(strength == 0)
        header.append(label)
        selected = rows[i::3]
        for step,row in enumerate(selected,1):
            assert (int(row["step"]),row["id"],row["kind"]) == (step,uid,channel["kind"])
            assert abs(float(row["strength"])-float(strength[step])) < 1.e-9
            assert int(row["active"]) == (len(verts) if strength[step] else 0)
        error = f32_error(xyz[:,verts,:], targets[::sub, start:end, :][:len(xyz)])
        average = np.sqrt((error**2 @ w) / w.sum())
        for frame in range(1,len(xyz)):
            step = frame*sub
            if strength[step]:
                r = selected[step-1]
                assert abs(float(r["weighted_rms_m"])*1000-average[frame]) < 1.e-5
                assert abs(float(r["max_error_m"])*1000-error[frame].max()) < 1.e-5
        active = [r for r in selected if int(r["active"])]
        hold = [r for r in active if 60 <= float(r["frame"]) <= 80]
        part = dict(points=len(verts), peakRms=extreme(active,"weighted_rms_m",sub,True),
                    holdRms=extreme(hold,"weighted_rms_m",sub,True),
                    holdPeak=extreme(hold,"max_error_m",sub,True))
        if label == "grip":
            full = np.flatnonzero(w >= .99999)
            assert len(full)
            part["fullPoints"] = len(full)
            if item["grab"]:
                part["firstActive"] = int(active[0]["step"])/sub if active else None
                part["release"] = next((int(r["step"])/sub for r in selected
                                        if int(r["step"])>80*sub and not int(r["active"])), None)
                if hold:
                    times = range(60,min(81,len(xyz)))
                    part["holdCoreMm"] = float(error[times][:,full].max())
                    r = max(hold,key=lambda r:float(r["max_error_m"]))
                    part["worstVertex"] = int(r["vertex"])
                    part["worstWeight"] = float(w[list(verts).index(part["worstVertex"])])
            part["holdPoints"] = [dict(vertex=int(verts[j]), weight=float(w[j]),
                                      errorMm=float(error[80,j])) for j in range(len(w))] if len(xyz)>80 else []
        data[label] = part
        start = end
    assert set(header) == {"grip","other","follow"} and start == len(ids)
    hem = np.array(meta["hem"])
    points = xyz[:,hem,:].astype(float)*1000
    center = points.mean(axis=1)
    dy = center[:,1]-center[20,1]
    velocity = np.diff(center,axis=0)*30
    data["hem"] = dict(centerMm=center.tolist(), heightChangeMm=dy.tolist(),
                       peakMm=float(dy.max()), peakFrame=int(dy.argmax()),
                       velocityMmS={str(i):velocity[i-1].tolist() for i in (81,84,85,86,87,90,100,120)
                                    if i < len(center)})
    if item["phase"] == "complete":
        data["settle"] = motion(review,job,doc)
        if item["grab"]:
            assert data["grip"]["release"] == 85
    return data


def failure(meta, item, job, doc, review):
    path = job/"contact-failure.bin"
    if item["phase"] == "complete":
        assert not path.exists()
        return None
    if not path.is_file():
        assert "insufficient clearance" not in item["message"] and "tracking error" not in item["message"]
        return dict(reason="other", detail=item["message"])

    def ask(mode, options=None):
        p = subprocess.run([str(review), mode, "--input", str(job/"job.json")], capture_output=True,
                           input=json.dumps(options).encode(), timeout=60)
        assert p.returncode == 0, p.stdout[-500:]
        event = json.loads(p.stdout.splitlines()[-1])
        assert event["phase"] == "complete"
        return event

    event = ask("contact-failure")
    raw = path.read_bytes()
    magic, step, size = struct.unpack_from("<8sII",raw)
    evidence = event["failure"]
    assert magic==b"PYRFAIL1" and step==evidence["step"] and json.loads(raw[16:16+size]) == evidence
    assert sha256(raw[:-64]).hexdigest() == event["recordSha256"] == raw[-64:].decode()
    assert evidence["inputHash"] == doc["inputHash"] and evidence["message"] == item["message"]
    body = evidence["colliders"][evidence["failedIndex"]]
    points = {}
    for mode in ("target","proxy","tracking"):
        query = dict(schemaVersion=1,jobId=job.name,inputHash=evidence["inputHash"],colliderId=body["id"],
                     recordSha256=event["recordSha256"],mode=mode,angleDegrees=0,radiusMm=10.)
        result = ask("contact-section",query)
        assert result["failure"] == evidence and result["section"]["options"] == query
        section = result["section"]
        points[mode] = {k:section[k] for k in ("firstM","secondM","distanceMm")}
    return dict(step=step, frame=evidence["frame"], reason=evidence["reason"], record=event["recordSha256"],
                collider=meta["colliders"][body["id"]], witnesses=points, measurements=evidence["colliders"])
