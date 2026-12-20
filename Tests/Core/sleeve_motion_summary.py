"""Summarize pinned reports, preserving frame numbers and a paired seam witness."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from filter_study import bilinear
from pose_decode import angle, recover, unit
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_motion_field import EXTRA, TIMES, Shot, image
from sleeve_motion_maps import basis
from sleeve_selection import write


def peak(series):
    frame, value = max(series, key=lambda item:item[1])
    return dict(frame=frame, value=value)


def summary(items, variable):
    total = sum(x["count"] for t,x in items)
    hits = sum(x["above"] for t,x in items)
    require(total>0 and (variable or len({x["count"] for t,x in items})==1), "Variable sample count")
    return dict(frames=len(items), samples=total, above=hits, fraction=hits/total,
                framesAbove=sum(x["above"]>0 for t,x in items),
                **{k:peak((t,x[k]) for t,x in items) for k in ("p95","p99","max")})


def grouped(rows):
    groups = {}
    for frame, methods in rows:
        for name, fields in methods.items():
            for key, dist in fields.items():
                if isinstance(dist,dict) and "count" in dist:
                    groups.setdefault(name,{}).setdefault(key,[]).append((frame,dist))
    return {m:{k:summary(v, k=="reversedPositiveZ") for k,v in regions.items()} for m,regions in groups.items()}


def seam_witness(shot, event):
    t = event["frame"]
    xyz, hn, fitted, _, _ = shot.samples_at(t)
    lo,b,hi,a,uv,masks = shot.samples
    lo,b,hi,a,uv = (v[masks["seam"]] for v in (lo,b,hi,a,uv))
    _, axes = basis(fitted,shot.s,lo,b)
    target = unit(np.einsum("ni,nij->nj", a, hn[hi]))
    pos = np.einsum("ni,nij->nj", a, xyz[hi])
    read = image(shot.base,shot.rows[t-24],"direct",shot.lookups[1024][0]>=0)[0]
    world = recover(bilinear(read,uv)*(2./65535)-1.,axes)
    jumps = angle(world[::2],world[1::2])
    i = int(jumps.argmax())
    require(abs(jumps[i]-event["value"])<1.e-6, "Changed paired seam")
    s = slice(i*2,i*2+2)
    return dict(frame=t, index=i, degrees=float(jumps[i]), faces=lo[s].tolist(),
                high=hi[s].tolist(), uv=uv[s].tolist(), xyz=pos[s].tolist(),
                world=world[s].tolist(), differences=angle(world[s],target[s]).tolist(),
                trueDegrees=float(angle(target[s][:1],target[s][1:])[0]))


def run(metrics, metrics_hash, extra, extra_hash, trial, trial_hash):
    report = json.loads(checked(metrics, metrics_hash))
    off = json.loads(checked(extra, extra_hash))
    test = json.loads(checked(trial, trial_hash))
    data = metrics.resolve().parents[1]
    require(data == extra.resolve().parents[1] == trial.resolve().parents[1] and
            data.name=="data" and report["version"]==off["version"]==test["version"]==1
            and not report["trial"] and test["trial"] and off["seed"]==1461
            and off["barycentric"]==[.08,.29,.63] and off["textures"]==report["textures"]
            and off["sha256"]==report["sha256"] and test["axesSha256"]==report["axesSha256"],
            "Mismatched reports")
    shot = Shot(data.parent/report["textures"],report["sha256"])
    rows = report["frames"]
    other = off["frames"]
    require(shot.info["axesSha256"]==report["axesSha256"] and shot.recheck()==report["seek"]
            and [r["frame"] for r in rows]==[r["frame"] for r in other]==TIMES
            and [rows[i-24] for i in (45,55)]==test["frames"], "Inconsistent samples")
    for row, alt in zip(rows,other):
        t = row["frame"]
        names = {"direct","original"}
        if t in EXTRA:
            names.update(("byte","large"))
        require(set(row["centers"])==names and set(alt["errors"])==names|{"bare"}
                and ("changeErrors" in alt)==(t!=24)
                and json.loads((metrics.parent/("score-%04d.json"%t)).read_bytes())==row,
                "Wrong frame or incomplete study")
    result = dict(version=1, metrics=metrics_hash, asymmetric=extra_hash, trial=trial_hash,
                  textures=report["sha256"], clip=shot.info["clip"],
                  angles=grouped((r["frame"],r["filtered"]["methods"]) for r in rows),
                  mm=grouped((r["frame"],r["filtered"]["mm"]) for r in rows),
                  texels=grouped((r["frame"],r["centers"]) for r in rows),
                  offset=grouped((r["frame"],r["errors"]) for r in other),
                  changes=grouped((r["frame"],dict(r["changeErrors"],truth=r["worldChange"]))
                                  for r in other[1:]))
    result["witness"] = seam_witness(shot,result["angles"]["direct"]["seamJump"]["max"])
    for family in ("angles","offset","changes"):
        for method, regions in result[family].items():
            expected = len(EXTRA) if method in ("large","byte") else 120-(family=="changes")
            require(regions["whole"]["frames"]==expected, "Frame count differs")
            print(family,method,"p95 / max / >10", *[(k,round(v["p95"]["value"],4),
                  round(v["max"]["value"],4),v["above"]) for k,v in regions.items()])
    print(result["witness"])
    root = data/("sleeve-motion-summary-"+uuid4().hex[:8])
    root.mkdir()
    print(root.name,write(root/"result.json",result))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    for key in ("metrics","extra","trial"):
        p.add_argument(key,type=Path)
        p.add_argument(key+"_hash")
    run(**vars(p.parse_args()))
