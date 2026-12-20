"""Replay the complete sequence with four padding policies on the same 1K image."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np

from filter_study import bilinear
from pose_decode import angle, recover, unit
from sleeve_catalog import require
from sleeve_collar import Collar, WideCollar, boundaries
from sleeve_decode import child
from sleeve_kinematics import checked
from sleeve_motion_field import Shot, TIMES
from sleeve_motion_maps import distribution
from sleeve_seam_field import Footprint, Maps, Samples
from sleeve_selection import write


def openings(s):
    rows = [(f,a,b) for f,a,b,cut in boundaries(s) if not cut]
    require(len(rows) == 128, "Unexpected boundary")
    f, a, b = np.repeat(rows, 14, axis=0).T
    w = np.zeros((len(f), 3))
    step = np.tile((np.arange(14)+.5)/14, len(rows))
    w[np.arange(len(f)), a] = 1.-step
    w[np.arange(len(f)), b] = step
    return f, w


class Checks:
    def __init__(self, shot, samples):
        uv = shot.lookups[1024][1]
        n = self.n = samples.count
        faces, beta = samples.lo[:n], samples.b[:n]
        opposite = np.argmax(beta == 0., axis=1)
        other = (opposite+1)%3
        a = uv[faces, other]
        ab = uv[faces, (opposite+2)%3]-a
        ac = uv[faces, opposite]-a
        h = np.abs(ab[:, 0]*ac[:, 1]-ab[:, 1]*ac[:, 0])/np.linalg.norm(ab,axis=1)*1024.
        require(h.min() > .75, "Insufficient local UV resolution")
        self.offsets = [.125, .4, .75]
        lo, b = [samples.lo], [samples.b]
        self.slices = dict(side=slice(0,n), vertexSide=slice(n,len(samples.lo)))
        cursor = len(samples.lo)
        for d in self.offsets:
            b.append(beta+(np.eye(3)[opposite]-beta)*(d/h)[:, None])
            lo.append(faces)
            self.slices["in"+str(d)] = slice(cursor,cursor+n)
            cursor += n
        f, w = openings(shot.s)
        self.slices["open"] = slice(cursor,cursor+len(f))
        lo.append(f)
        b.append(w)
        self.lo = np.concatenate(lo)
        self.b = np.vstack(b)
        self.hi, self.a = child(self.lo, self.b, shot.s.n)
        self.uv = np.einsum("ni,nij->nj", self.b, uv[self.lo])
        self.jump = slice(0,n)
        self.vertex = slice(n,len(samples.lo))

    def surface(self, hn, axes):
        return (unit(np.einsum("ni,nij->nj", self.a, hn[self.hi])),
                np.einsum("ni,nijk->njk", self.b, axes[self.lo]))

    def score(self, image, high, basis):
        decoded = recover(bilinear(image,self.uv)*(2./65535)-1.,basis)
        side = angle(decoded, high)
        result = {k:side[part] for k,part in self.slices.items()}
        def gap(v):
            return angle(v[::2],v[1::2])
        result["jump"] = gap(decoded[self.jump])
        result["endpoints"] = gap(decoded[self.vertex])
        # Explicit 2 by 2 box followed by bilinear filtering. Only compute
        # the seam samples, cross-checked against full downsampling below.
        pos = self.uv[self.jump]
        reduced = np.zeros((self.n, 3))
        for dx in (0, 1):
            for dy in (0, 1):
                # Compute the four taps of the coarse level using pixel indices.
                reduced += coarse_sample(image, pos, dx, dy)*.25
        down = recover(reduced*(2./65535)-1., basis[self.jump])
        result["mipJump"] = gap(down)
        result["mipSide"] = angle(down,high[self.jump])
        return result


def coarse_sample(image, uv, dx, dy):
    xy = (uv*[1,-1]+[0,1])*512-.5
    p = np.floor(xy).astype(int)
    a = xy-p
    result = np.zeros((len(p),3))
    for i in range(2):
        for j in range(2):
            w = (a[:,0] if i else 1.-a[:,0])*(a[:,1] if j else 1.-a[:,1])
            x,y = (2*(p+[i,j])+[dx,dy]).T
            result += image[y,x]*w[:,None]
    return result


def verify(folder, label, image, uv, basis, jump):
    file = folder/(label+"-35.npy")
    with file.open("xb") as stream:
        np.save(stream, image, allow_pickle=False)
    copy = np.load(file, allow_pickle=False)
    require(np.array_equal(copy, image), "Array changed")
    small = copy.reshape(512,2,512,2,3).mean(axis=(1,3))
    n = recover(bilinear(small,uv)*(2./65535)-1.,basis)
    require(abs(angle(n[::2], n[1::2])-jump).max() < 1.e-9, "Level 1 filtering mismatch")
    return dict(file=file.name, sha256=sha256(file.read_bytes()).hexdigest())


def collect(measures, baseline):
    stats = {}
    for key, rows in measures.items():
        values = np.stack(rows)
        index, point = np.unravel_index(values.argmax(), values.shape)
        delta = values-np.stack(baseline[key])
        stats[key] = dict(**distribution(values.ravel()), frame=TIMES[index], index=int(point),
                          addedOver10=int(((values>10)&(values-delta<=10)).sum()),
                          increasedOver1=int((delta>1.).sum()), decreasedOver1=int((delta < -1.).sum()),
                          largestIncrease=float(delta.max()), worstP95=float(np.percentile(values,95,axis=1).max()))
    return stats

def run(path, digest, review, sha, wide=False):
    start = perf_counter()
    shot = Shot(path, digest)
    ref = json.loads(checked(review, sha))
    require(ref["inputs"]["baseline"]["sha256"] == digest and
            ref["maps"]["1024"]["full"]["jump"]["above"] == 135, "Wrong data")
    maps = Maps(shot,path,digest)
    samples = Samples(shot)
    foot = Footprint(shot, samples, 1024)
    tests = Checks(shot,samples)
    collar = WideCollar(shot) if wide else Collar(shot)
    folder = shot.base.parent/("sleeve-collar-"+uuid4().hex[:8])
    folder.mkdir()
    compared = defaultdict(lambda:defaultdict(list))
    witness, frames = {}, []
    for t in TIMES:
        _, hn, preview, _, _ = shot.samples_at(t)
        original = maps.image(t, foot)
        high, basis = tests.surface(hn, preview[1])
        rows = {}
        colors = collar.options(original, hn, preview[1])
        for label, codes in colors.items():
            image = original.copy()
            image[collar.y, collar.x] = codes
            changed = np.any(codes != colors["nearest"], axis=1)
            require(np.count_nonzero(np.any(image!=original,axis=2)) == int(changed.sum()),
                    "Stray color change")
            measures = tests.score(image, high, basis)
            for name, values in measures.items():
                compared[label][name].append(values)
            reference = ref["maps"]["1024"]["rows"][t-24]
            if label=="nearest":
                for name in ("jump", "endpoints", "side"):
                    d = distribution(measures[name])
                    require(all(abs(v-reference["metrics"][name][k])<1.e-8 for k,v in d.items()),
                            "Baseline drift")
            if t == 35:
                witness[label] = verify(folder, label, image, tests.uv[:tests.n], basis[:tests.n],
                                        measures["mipJump"])
            swing = angle(codes*(2./65535)-1., colors["nearest"]*(2./65535)-1.)
            rows[label] = dict(changed=int(changed.sum()), maxChange=float(swing.max()),
                               fixed=float(measures["jump"][1289]),
                               metrics={k:distribution(v) for k,v in measures.items()})
        frames.append(dict(frame=t, methods=rows))
        if t%10 == 5:
            print(t, [round(m["metrics"]["jump"]["max"],4) for m in rows.values()], flush=True)
    out = dict(version=1, wide=wide, baseline=digest, reference=sha, mapping=collar.metadata,
               offsets=tests.offsets, images=witness, frames=frames, seconds=perf_counter()-start,
               methods={key:collect(values,compared["nearest"]) for key,values in compared.items()})
    print(folder.name,write(folder/"trial.json",out))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("digest")
    p.add_argument("review",type=Path)
    p.add_argument("sha")
    p.add_argument("--wide",action="store_true")
    run(**vars(p.parse_args()))
