"""One-sided samples on a UV cut. Only change exterior colors next to coverage."""
from collections import defaultdict

import numpy as np
from scipy.ndimage import distance_transform_edt

from pose_decode import unit
from sleeve_catalog import require
from sleeve_decode import child
from sleeve_seam_field import charts, donors


def boundaries(s):
    edges = defaultdict(list)
    for f, face in enumerate(s.lf):
        for i in range(3):
            a, b = (i+1)%3, (i+2)%3
            if face[a] > face[b]:
                a, b = b, a
            edges[face[a], face[b]].append((f, a, b))
    for shared in edges.values():
        require(1 <= len(shared) <= 2, "Nonmanifold fixture")
        if len(shared) == 2:
            (f, a, b), (g, c, d) = shared
            if np.array_equal(s.uv_ids[f, [a,b]], s.uv_ids[g, [c,d]]):
                continue
        for f, a, b in shared:
            yield f, a, b, len(shared) == 2


def cross(a, b):
    return a[..., 0]*b[..., 1]-a[..., 1]*b[..., 0]


def trace(s, lookup, y, x, yy, xx):
    # Intersect the donor-to-outside segment with every chart boundary.
    # Ambiguities at corners, thin gaps, non-cut edges and other charts keep
    # the original padding. No extrapolation of barycentric coordinates.
    grid, uvs, _ = lookup
    islands = charts(s)
    width = len(grid)
    p = np.column_stack([xx, yy])
    v = np.column_stack([x, y])-p
    incoming = grid[yy, xx]
    require((incoming >= 0).all() and (grid[y, x] < 0).all(), "Inverted trace")
    face = np.full(len(p), -1)
    beta = np.zeros((len(p), 3))
    distance = np.zeros(len(p))
    count = np.zeros(len(p), int)
    layout = uvs*[width, -width]+[-.5, width-.5]
    for f, a, b, cut in boundaries(s):
        start, end = layout[f, [a,b]]
        near = np.flatnonzero(((p >= np.minimum(start,end)-1.01) &
                               (p <= np.maximum(start,end)+1.01)).all(axis=1))
        edge = end-start
        den = cross(v[near], edge)
        stable = np.abs(den) > 1.e-10
        near, den = near[stable], den[stable]
        d = start-p[near]
        t = cross(d, edge)/den
        q = cross(d, v[near])/den
        hit = (t >= -1.e-9) & (t <= 1.+1.e-9) & (q >= -1.e-9) & (q <= 1.+1.e-9)
        count[near[hit]] += 1
        if not cut:
            continue
        use = (hit & (q > 1.e-8) & (q < 1.-1.e-8) & (t > 1.e-8) &
               (islands[incoming[near]] == islands[f]))
        i = near[use]
        face[i] = f
        beta[i] = 0.
        distance[i] = np.minimum(t[use], 1.)
        beta[i,a], beta[i,b] = 1.-q[use], q[use]
    good = (count == 1) & (face >= 0)
    delta = np.einsum("ni,nij->nj", beta[good], layout[face[good]])-p[good]
    require(np.abs(delta-v[good]*distance[good,None]).max() < 1.e-7, "Edge mismatch")
    return good, face[good], beta[good], distance[good], count


def solve(hn, axes, lo, b, hi, a):
    source = unit(np.einsum("ni,nij->nj", a, hn[hi]))
    basis = np.einsum("ni,nijk->njk", b, axes[lo])
    require(np.all(np.abs(np.linalg.det(basis)) > 1.e-7), "Bad frame on UV cut")
    # Row vectors store T,B,N. This system also covers a left-handed basis.
    return unit(np.linalg.solve(basis.transpose(0, 2, 1), source[..., None])[..., 0])


def codes(d):
    return np.floor(np.clip(d*.5+.5, 0., 1.)*65535.+.5).astype(np.uint16)


class Collar:
    def __init__(self, shot):
        lookup = shot.lookups[1024]
        valid = lookup[0] >= 0
        dist = distance_transform_edt(~valid)
        y, x = np.nonzero((dist > 0.) & (dist <= np.sqrt(2.)))
        yy, xx = donors(lookup[0], y, x)
        use, self.lo, self.b, self.t, count = trace(shot.s, lookup, y, x, yy, xx)
        self.hi, self.a = child(self.lo, self.b, shot.s.n)
        self.y, self.x = y[use], x[use]
        self.yy, self.xx = yy[use], xx[use]
        self.active = np.zeros_like(valid)
        self.active[self.y, self.x] = True
        require(not np.any(self.active & valid), "Touched the interior")
        self.metadata = dict(ring=len(x), used=int(use.sum()), repeated=int((count>1).sum()),
                             diagonal=int((dist[self.active]>1).sum()), minimum=float(self.t.min()),
                             maximum=float(self.t.max()), otherLow=int((lookup[0][self.yy,self.xx]!=self.lo).sum()))

    def options(self, image, hn, axes):
        edge = solve(hn, axes, self.lo, self.b, self.hi, self.a)
        raw = image[self.yy, self.xx]
        require(np.array_equal(raw, image[self.y, self.x]), "Original color mismatch")
        inside = unit(raw*(2./65535.)-1.)
        # t is the fractional distance from the donor center to the cut.
        alpha = (1.-self.t)/self.t
        safe = ((inside*edge).sum(axis=1) > .95)[:, None]
        result = dict(nearest=raw, edge=codes(edge))
        for limit, key in ((1., "linear"), (4., "bounded")):
            gradient = (edge-inside)*np.minimum(alpha, limit)[:, None]
            value = unit(edge+np.where(safe, gradient, 0.))
            result[key] = codes(value)
        return result


class WideCollar(Collar):
    """Continue the corrected color where two cardinal steps share a donor."""
    def __init__(self, shot):
        super().__init__(shot)
        grid = shot.lookups[1024][0]
        dist = distance_transform_edt(grid < 0)
        y, x = np.nonzero(dist == 2.)
        yy, xx = donors(grid, y, x)
        require(np.all((yy==y) | (xx==x)), "Unexpected two-pixel offset")
        near = np.full(grid.shape,-1)
        near[self.y,self.x] = np.arange(len(self.x))
        k = near[(yy+y)//2, (xx+x)//2]
        use = (k>=0) & (self.yy[k]==yy) & (self.xx[k]==xx)
        self.i = k[use]
        self.y, self.x = np.r_[self.y,y[use]], np.r_[self.x,x[use]]
        self.active[self.y,self.x] = True
        require(not np.any(grid[self.active]>=0), "Changed the interior")
        self.metadata.update(second=int(use.sum()), total=len(self.y))

    def options(self, image, hn, axes):
        raw = image[self.yy,self.xx]
        require(np.array_equal(image[self.y,self.x], np.vstack([raw,raw[self.i]])), "Donor mismatch")
        edge = solve(hn,axes,self.lo,self.b,self.hi,self.a)
        inside = unit(raw*(2./65535)-1.)
        alpha = (1.-self.t)/self.t
        delta = edge-inside
        safe = (inside*edge).sum(axis=1) > .95
        result = {"nearest":image[self.y,self.x]}
        for limit, key in ((1.,"linear"),(2.,"double"),(4.,"bounded")):
            # Limit the additional vector length too. Never project a large
            # color discontinuity outwards, fall back to nearest in that case.
            scale = np.minimum(np.minimum(alpha,limit), .16/np.maximum(1.e-15,np.linalg.norm(delta,axis=1)))
            value = unit(edge+delta*scale[:,None])
            first = np.where(safe[:,None],codes(value),raw)
            result[key] = np.vstack([first,first[self.i]])
        return result
