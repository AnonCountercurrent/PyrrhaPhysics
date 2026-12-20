"""Independent measurements of the four hem-lift jobs. No Maya dependency."""
import csv
import hashlib
import json
import math
from pathlib import Path
import struct


def csv_rows(path):
    with path.open(newline="") as src:
        return list(csv.DictReader(src))


def xyz(data, i):
    return struct.unpack_from("<fff", data, 12*i)


def separation_mm(a, b):
    return 1000*math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))


def minimum(samples, column, substeps):
    v, t = min((float(r[column]), int(r["step"])) for r in samples)
    return dict(mm=v*1000, frame=t/substeps)


class Shot:
    def __init__(self, path):
        self.path = Path(path)
        self.doc = json.loads((self.path/"result.json").read_text())
        self.n = self.doc["vertexCount"]
        self.p = self.doc["physics"]
        self.substeps = self.p["substeps"]
        self.steps = self.substeps*120
        assert (self.doc["startFrame"], self.doc["endFrame"], self.doc["fps"]) == (0,120,30)
        self.positions = (self.path/self.doc["positions"]["path"]).read_bytes()
        assert len(self.positions) == 12*self.n*121
        assert all(math.isfinite(v) for v, in struct.iter_unpack("<f", self.positions))
        for t in range(121):
            assert hashlib.sha256(self.positions[12*self.n*t:12*self.n*(t+1)]).hexdigest() == (
                self.doc["frameHashes"][t].lower())
        self.contacts = csv_rows(self.path/"contact.csv")
        self.drives = csv_rows(self.path/"drives.csv")
        self.ids = list(v for v, in struct.iter_unpack("<I", self.read("driveVertices")))
        self.weights = list(v for v, in struct.iter_unpack("<f", self.read("driveWeights")))
        self.targets = self.read("targets")
        self.offsets = {}
        for channel in self.p["drives"]:
            start = len(self.offsets)
            for i in range(start,start + channel["pointCount"]):
                self.offsets[channel["id"], self.ids[i]] = i
        assert len(self.ids) == len(self.offsets) == len(self.weights)
        assert len(self.targets) == 12*(self.steps+1)*len(self.ids)

    def read(self, key):
        return (self.path/"input"/(key+".bin")).read_bytes()

    def point(self, frame, v):
        return xyz(self.positions, frame*self.n+v)

    def delta(self, other, t):
        return max((separation_mm(self.point(t,v),other.point(t,v)),v) for v in range(self.n))

    def drift(self, channel, t, v):
        i = self.offsets[channel, v]
        return separation_mm(self.point(t,v), xyz(self.targets, t*self.substeps*len(self.ids)+i))

    def summarize(self, grip, other, v, names):
        rows = csv_rows(self.path/"steps.csv")
        assert [int(r["step"]) for r in rows] == list(range(1,self.steps+1))
        holds = [r for r in self.drives if r["id"] == "follow" and 60 <= float(r["frame"]) <= 80]
        report = dict(job=self.path.name, steps=self.steps, max_iterations=max(int(r["iterations"]) for r in rows),
                      engine_seconds=sum(float(r["seconds"]) for r in rows),
                      follow_hold_rms_max_mm=max(float(r["weighted_rms_m"])*1000 for r in holds),
                      hem_y_cm=[100*self.point(t,v)[1] for t in range(121)], contacts={})
        for i, coll in enumerate(self.p["colliders"]):
            samples = [r for r in self.contacts if int(r["collider"]) == i]
            assert [int(r["step"]) for r in samples] == list(range(1,self.steps+1))
            track = max(1000*float(r["tracking_m"]) for r in samples)
            visible = minimum(samples, "target_margin_m", self.substeps)
            proxy = minimum(samples, "proxy_margin_m", self.substeps)
            assert track <= 0.5 and min(visible["mm"],proxy["mm"]) >= -0.001
            report["contacts"][names[coll["id"]]] = dict(max_tracking_mm=track,
                min_visible_margin=visible, min_proxy_margin=proxy,
                min_hold_margin=minimum([r for r in samples if 60 <= int(r["step"])/self.substeps <= 80],
                                        "target_margin_m", self.substeps))
        if grip:
            hand = [r for r in self.drives if r["id"] == grip]
            second = [r for r in self.drives if r["id"] == other]
            assert len(hand) == len(second) == self.steps
            assert all(int(r["active"]) == 0 for r in second)
            assert all(int(r["active"]) == 0 for r in hand if float(r["frame"]) <= 20)
            hold = [r for r in hand if 60 <= float(r["frame"]) <= 80]
            assert all(float(r["strength"]) == 1 for r in hold)
            release = min(float(r["frame"]) for r in hand if float(r["frame"]) > 80 and not int(r["active"]))
            assert all(int(r["active"]) == 0 for r in hand if float(r["frame"]) >= release)
            report.update(points=int(hold[0]["active"]), influence=float(hold[0]["influence"]),
                          hold_rms_max_mm=max(float(r["weighted_rms_m"])*1000 for r in hold),
                          hold_max_mm=max(float(r["max_error_m"])*1000 for r in hold),
                          hem_hold_error_mm=max(self.drift(grip, t, v) for t in range(60,81)), release=release)
        return report


def compare(paths, grip, other, hem, names):
    shots = {key: Shot(path) for key,path in paths.items()}
    natural, a = shots["rest"], shots["lift"]
    report = {key: s.summarize(None if key=="rest" else grip, other, hem, names) for key,s in shots.items()}
    if set(shots)=={"rest","lift"}:
        for key in ("samples","triangles","colliderTriangles","motion"):
            assert natural.read(key) == a.read(key), key
        assert report["lift"]["release"] == 85
        h = report["lift"]["hem_y_cm"]
        before = max(natural.delta(a,t)[0] for t in range(21))
        report["comparison"] = dict(prefix_change_mm=before)
        assert before < 1.0, before
        assert h[60]-h[20]>12 and h[80]-h[120]>12 and report["lift"]["hem_hold_error_mm"]<10
        return report
    b,c = shots["later"], shots["wider"]
    for key in ("samples","triangles","colliderTriangles","motion"):
        assert natural.read(key) == a.read(key) == b.read(key) == c.read(key), key
    for key in ("driveVertices","driveWeights","targets"):
        assert a.read(key) == b.read(key), key
    assert b.read("strengths") != a.read("strengths") == c.read("strengths")
    assert a.p == b.p
    assert a.read("driveWeights") != c.read("driveWeights")
    assert report["wider"]["points"] > report["lift"]["points"]
    assert report["later"]["release"] == 90 and report["lift"]["release"] == report["wider"]["release"] == 85
    # When coverage changes, targets are laid out in a different order.
    # Compare all common (channel, vertex, substep) triples explicitly.
    assert set(a.offsets) <= set(c.offsets)
    assert all(key[0] == grip for key in set(c.offsets) - set(a.offsets))
    for key,i in a.offsets.items():
        j = c.offsets[key]
        if key[0] != grip:
            assert a.weights[i] == c.weights[j]
        for step in range(a.steps+1):
            assert xyz(a.targets,step*len(a.ids)+i) == xyz(c.targets,step*len(c.ids)+j)
    before = max(natural.delta(a,t)[0] for t in range(21))
    assert before < 1.0, before
    contrast = [abs(a.point(t,hem)[1]-b.point(t,hem)[1])*1000 for t in range(121)]
    area_mm, changed = a.delta(c,60)
    report["comparison"] = dict(prefix_change_mm=before, retime_delta_mm=contrast,
                first_retime_over_5mm=next(t for t,d in enumerate(contrast) if d>5),
                wider_delta_at_60_mm=area_mm, wider_vertex=changed,
                common_targets_checked=len(a.ids)*(a.steps+1))
    assert max(contrast[85:92])>60 and area_mm > 1.0
    for key in ("lift","later","wider"):
        h = report[key]["hem_y_cm"]
        assert h[60]-h[20] > 12 and h[80]-h[120] > 12 and report[key]["hem_hold_error_mm"]<10
    return report
