"""Probe away from triangle centers and separate temporal error from real motion."""
import argparse
from itertools import permutations
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from filter_study import bilinear
from pose_decode import angle, recover, unit
from pose_rgb import rgb
from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_motion_field import Shot, EXTRA, stencil
from sleeve_motion_maps import basis, distribution
from sleeve_selection import write


def material(shot):
    s = shot.s
    face = np.arange(len(s.hf))
    rng = np.random.Generator(np.random.PCG64(1461))
    order = rng.permutation(len(face))%6
    # Fixed per material point across all 120 frames.
    high = np.array(list(permutations((.08,.29,.63))))[order]
    lo = face//49
    b = np.einsum("ni,nij->nj",high,stencil(7)[face%49])
    uv = np.einsum("ni,nij->nj", b, shot.lookups[1024][1][lo])
    elbow = np.einsum("ni,ni->n", b, shot.groups["elbow"][lo])>=.5
    return high,lo,b,uv,elbow


def read(shot, row, name, uv):
    entry = row[name]
    require(entry["directory"] == name+"-"+str(row["frame"]), "Unexpected map")
    path = shot.base/entry["directory"]
    meta = json.loads(checked(path/"pose.json",entry["sha256"]))
    require(meta["frame"]==row["frame"] and not meta["stats"]["contestedPadding"], "Unexpected pose")
    return bilinear(rgb(path),uv)*(2./(255 if name=="byte" else 65535))-1.


def measure(values, elbow, uv):
    i = int(values.argmax())
    return dict(whole=distribution(values),elbow=distribution(values[elbow]),
                highFace=i,lowFace=i//49,uv=uv[i].tolist())


def run(path,digest):
    begin = perf_counter()
    shot = Shot(path,digest)
    high,lo,b,uv,elbow = material(shot)
    previous = None
    rows = []
    for row in shot.rows:
        t = row["frame"]
        _,normals,preview,_,_ = shot.samples_at(t)
        _, axes = basis(preview, shot.s, lo, b)
        world = unit(np.einsum("ni,nij->nj",high,normals))
        methods = {"bare":unit(axes[:,2])}
        for name in (["direct","original","byte","large"] if t in EXTRA else ["direct","original"]):
            methods[name] = recover(read(shot,row,name,uv),axes)
        results = {name:measure(angle(world,v),elbow,uv) for name,v in methods.items()}
        item = dict(frame=t, errors=results)
        if previous and t==previous[0]+1:
            real = angle(previous[1],world)
            jumps = {name:measure(np.abs(angle(previous[2][name],methods[name])-real),elbow,uv)
                     for name in ("bare","direct","original")}
            item.update(worldChange=measure(real,elbow,uv),changeErrors=jumps)
        previous = (t,world,methods)
        rows.append(item)
        print(t,round(results["direct"]["whole"]["p95"],4),flush=True)
    root = shot.base.parent/("sleeve-asymmetric-"+uuid4().hex[:8])
    root.mkdir()
    report = dict(version=1,textures=path.resolve().relative_to(shot.project).as_posix(), sha256=digest,
                  frames=rows, seconds=perf_counter()-begin,seed=1461,barycentric=[.08,.29,.63])
    print(root.name,write(root/"extra.json",report))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("digest")
    run(**vars(p.parse_args()))
