"""Measure world normals from real filtering and a separate texel-center audit."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from filter_study import bilinear
from pose_decode import angle, reconstruct, recover, stats, unit
from sleeve_catalog import require
from sleeve_decode import blocks
from sleeve_kinematics import distances
from sleeve_motion_field import Shot, EXTRA, image
from sleeve_selection import write


def distribution(errors, threshold=10.):
    hit = errors>threshold
    return dict(**stats(errors), count=len(errors), above=int(hit.sum()), fraction=float(hit.mean()))


def centers(s, lookup, xyz, hn, pair, colors, flags, mm, meta):
    points, axes = pair
    maximum = (1<<meta["normal"]["bitsPerChannel"])-1
    positive = []
    back = []
    errors = []
    seen = np.zeros(len(s.hf), bool)
    opposed = 0
    min_det = 1.
    peak = None
    unmatched = [0,0]
    max_drift = 0.
    for y,x,lo,b,hi,a in blocks(s,lookup,48):
        seen[hi] = True
        target = unit(np.einsum("ni,nij->nj", a, hn[hi]))
        axis = np.einsum("ni,nijk->njk", b, axes[lo])
        high = np.einsum("ni,nij->nj", a, xyz[hi])
        low = np.einsum("ni,nij->nj", b, points[s.lf[lo]])
        dist = np.linalg.norm(high-low, axis=1)*1000
        max_drift = max(max_drift, float(np.abs(dist-mm[y,x]).max()))
        # The signed third coordinate follows from the dual normal.
        tn = np.cross(axis[:,0], axis[:,1])
        det = np.einsum("ij,ij->i",tn,axis[:,2])
        min_det = min(min_det,float(np.abs(det).min()))
        dot = np.einsum("ij,ij->i",tn,target)
        z = dot/det
        opposed += int((np.einsum("ij,ij->i",target,axis[:,2])<=0).sum())
        reverse = flags[y,x,1]>0
        far = flags[y,x,2]>0
        for k, wrong, value, tol in ((0,reverse!=(z<=0),z,2.e-6),
                                     (1,far!=(dist>5.),dist-5.,1.e-4)):
            if wrong.any():
                require(np.abs(value[wrong]).max()<tol, "Risk mask differs away from boundary")
                unmatched[k] += int(wrong.sum())
        code = colors[y,x]*(2./maximum)-1.
        diff = angle(recover(code,axis),target)
        positive_z = angle(recover(reconstruct(code),axis),target)
        positive.append(positive_z)
        back.append(positive_z[reverse])
        errors.append(diff)
        k = int(diff.argmax())
        if not peak or peak["degrees"]<diff[k]:
            peak=dict(degrees=float(diff[k]), highFace=int(hi[k]), lowFace=int(lo[k]),
                      x=int(x[k]), y=int(y[k]), determinant=float(det[k]))
    valid = lookup[0]>=0
    require(max_drift<.0001 and min_det>1.e-6 and seen.all() and
            np.count_nonzero(flags[:,:,1])==meta["stats"]["nonPositiveZ"] and
            np.count_nonzero(flags[:,:,2])==meta["stats"]["beyondThreshold"] and
            not mm[~valid].any(), "Unexpected pose distances or coverage")
    delta = np.concatenate(errors)
    reversed_only = np.concatenate(back)
    return dict(rgb=distribution(delta), positiveZ=distribution(np.concatenate(positive)),
                reversedPositiveZ=distribution(reversed_only) if len(reversed_only) else None,
                coverage=float(valid.mean()), missedHigh=int((~seen).sum()), driftMm=max_drift,
                ambiguous=unmatched, lowestAbsDet=min_det, worst=peak, opposed=opposed,
                opposedDelta=opposed-meta["stats"]["opposedNormals"], stats=meta["stats"])


def basis(pair, s, lo,b):
    p, frame = pair
    actual = np.einsum("ni,nijk->njk", b, frame[lo])
    require(np.isfinite(actual).all() and np.abs(np.linalg.det(actual)).min()>1.e-6,
            "Singular interpolated Maya basis")
    return np.einsum("ni,nij->nj",b,p[s.lf[lo]]),actual


def compare(s, masks, samples, world, pos, fitted, skin, images):
    lo,b,hi,a,uv,_ = samples
    p, frame = basis(fitted,s,lo,b)
    old, original = basis(skin,s,lo,b)
    gap, old_gap = distances(pos,p), distances(pos,old)
    physical = masks["seam"]
    require(distances(pos[physical][::2],pos[physical][1::2]).max()<.000001,
            "Opposite edges do not share a physical point")
    methods = dict(bare=frame[:,2], skin=original[:,2], truth=world)
    magnitude = {}
    for key, image_data in images.items():
        rgb = bilinear(image_data,uv)*(2./(255 if key=="byte" else 65535))-1.
        magnitude[key] = float(np.linalg.norm(rgb,axis=1).min())
        methods[key] = recover(rgb,frame)
        if key=="original":
            methods["baseline"] = recover(rgb,original)
        if key=="direct":
            methods["positiveZ"] = recover(reconstruct(rgb),frame)
    result = {}
    for method, actual in methods.items():
        error = angle(actual, world)
        i = int(np.argmax(error))
        side = actual[physical]
        jumps = angle(side[::2],side[1::2])
        result[method] = dict(**{k:distribution(error[mask]) for k,mask in masks.items()},
                              seamJump=distribution(jumps),
                              worst=dict(highFace=int(hi[i]),lowFace=int(lo[i]),uv=uv[i].tolist(),
                                         degrees=float(error[i]),xyz=pos[i].tolist(),
                                         area="seam" if physical[i] else "center"))
    shape = {key:dict(old=distribution(old_gap[mask],5.),fitted=distribution(gap[mask],5.))
             for key,mask in masks.items()}
    return dict(methods=result, mm=shape, minimumLength=magnitude)


def score(shot, row):
    s = shot.s
    t = row["frame"]
    xyz,hn,fitted,skin,drift = shot.samples_at(t)
    lo,b,hi,a,uv,masks = shot.samples
    world = unit(np.einsum("ni,nij->nj",a,hn[hi]))
    pos = np.einsum("ni,nij->nj",a,xyz[hi])
    names = ["direct","original"]
    if t in EXTRA:
        names.extend(["byte","large"])
    center, colors = {}, {}
    for name in names:
        lookup = shot.lookups[2048 if name=="large" else 1024]
        c, flags, mm, meta = image(shot.base, row, name, lookup[0]>=0)
        colors[name] = c
        pair = skin if name=="original" else fitted
        center[name] = centers(s,lookup,xyz,hn,pair,c,flags,mm,meta)
        limit = 2. if name=="byte" else .01
        require(center[name]["rgb"]["max"]<limit, "Unexpected RGB error at frame "+str(t))
    filtered = compare(s,masks,shot.samples,world,pos,fitted,skin,colors)
    return dict(frame=t, centers=center, filtered=filtered, skinVsSnapshot=drift)


def run(path, digest, workers):
    start = perf_counter()
    shot = Shot(path,digest)
    seek = shot.recheck()
    folder = shot.base.parent/("sleeve-filter-"+uuid4().hex[:8])
    folder.mkdir()
    results = []
    with ThreadPoolExecutor(workers) as pool:
        for row in pool.map(lambda r:score(shot,r),shot.rows):
            results.append(row)
            t = row["frame"]
            write(folder/("score-%04d.json" % t),row)
            print("frame", t, [round(row["filtered"]["methods"][key]["whole"]["p95"],5)
                               for key in ("bare","original","direct")], flush=True)
    meta = dict(version=1,textures=path.resolve().relative_to(shot.project).as_posix(),sha256=digest,
                axesSha256=shot.info["axesSha256"],trial=shot.info["trial"],seek=seek,frames=results,
                workers=workers,seconds=perf_counter()-start)
    print(folder.name,write(folder/"metrics.json",meta))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("digest")
    p.add_argument("--workers", type=int, choices=(1,2,3,4), default=2)
    run(**vars(p.parse_args()))
