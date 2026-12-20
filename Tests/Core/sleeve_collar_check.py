"""Independent whole-image and filter audit of native seam padding."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from pose_decode import angle
from sleeve_catalog import require
from sleeve_collar import WideCollar
from sleeve_collar_study import Checks, collect
from sleeve_kinematics import checked
from sleeve_motion_field import Shot, TIMES
from sleeve_motion_maps import distribution
from sleeve_seam_field import Footprint, Maps, Samples
from sleeve_selection import write


class Comparison:
    def __init__(self, shot):
        targets = Samples(shot)
        self.checks = Checks(shot,targets)
        self.foot = Footprint(shot,targets,1024)
        self.collar = WideCollar(shot)
        self.frames = []
        self.control = defaultdict(list)
        self.native = defaultdict(list)

    def add(self, t, baseline, image, hn, axes):
        c = self.collar
        expected = c.options(baseline, hn, axes)["linear"]
        actual = image[c.y, c.x]
        changes = (image!=baseline).any(axis=2)
        require(not np.any(changes & ~c.active), "Changed non-candidate color")
        distance = abs(actual.astype(int)-expected)
        direction = angle(actual*(2./65535)-1., expected*(2./65535)-1.)
        require(distance.max()<=2 and direction.max()<.005, "Trial and native differ")
        high, basis = self.checks.surface(hn, axes)
        old = self.checks.score(baseline, high, basis)
        current = self.checks.score(image, high, basis)
        for key, v in current.items():
            self.native[key].append(v)
            self.control[key].append(old[key])
        self.frames.append(dict(frame=t, changed=int(changes.sum()), maxCode=int(distance.max()),
                                changedChannels=int((distance!=0).sum()), maxDegrees=float(direction.max()),
                                fixed=float(current["jump"][1289]),
                                stats={k:distribution(v) for k,v in current.items()}))

    def finish(self):
        require([r["frame"] for r in self.frames]==TIMES, "Missing frames")
        metrics = collect(self.native,self.control)
        baseline = collect(self.control,self.control)
        require(baseline["jump"]["above"]==135 and baseline["endpoints"]["above"]==10 and
                all(v["above"]==0 and v["largestIncrease"]<1. for v in metrics.values()),
                "Unexpected filter regression")
        return dict(frames=self.frames, mapping=self.collar.metadata, native=metrics, baseline=baseline)


def auxiliary(maps, t):
    desc = maps.rows[t]["direct"]
    folder = maps.folder/desc["directory"]
    meta = json.loads(checked(folder/"pose.json",desc["sha256"]))
    for name, file in (("risk","risk.png"),("deviation","deviation.f32")):
        checked(folder/file, meta[name]["sha256"])
    return meta["stats"], meta["risk"], meta["deviation"], meta["normal"]["bytes"]


def run(reference, digest, path, stamp, report, trial):
    start = perf_counter()
    shot = Shot(reference,digest)
    base = Maps(shot,reference,digest)
    new = Maps(shot,path,stamp)
    prior = json.loads(checked(report,trial))
    check = Comparison(shot)
    require(prior["wide"] and prior["baseline"]==digest and new.size==1024 and
            new.doc["method"]=="seamLinear" and new.doc["seamSamples"]==check.collar.metadata["total"],
            "Not the expected seam experiment")
    folder = shot.base.parent/("sleeve-native-"+uuid4().hex[:8])
    folder.mkdir()
    old_bytes, new_bytes = 0, 0
    for t in TIMES:
        baseline = base.image(t,check.foot)
        image = new.image(t,check.foot)
        a, b = auxiliary(base,t), auxiliary(new,t)
        require(a[:3]==b[:3],"Changed risk, geometry or coverage")
        old_bytes += a[3]
        new_bytes += b[3]
        _,hn,preview,_,_ = shot.samples_at(t)
        check.add(t,baseline,image,hn,preview[1])
        if t%10==5:
            print(t,check.frames[-1]["maxCode"],check.frames[-1]["maxDegrees"], flush=True)
    result = check.finish()
    for key, metrics in result["native"].items():
        for s in ("max","p95"):
            require(abs(metrics[s]-prior["methods"]["linear"][key][s])<.005,"Filter output changed")
    result.update(version=1, baseline=digest, nativeSha256=stamp, trial=trial,
                  oldBytes=old_bytes, newBytes=new_bytes, seconds=perf_counter()-start)
    print(folder.name, write(folder/"comparison.json",result))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    for k in ("reference","path","report"):
        p.add_argument(k,type=Path)
        p.add_argument(dict(reference="digest",path="stamp",report="trial")[k])
    run(**vars(p.parse_args()))
