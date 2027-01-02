"""Necessary reach conditions for a pinned, extruded rectangular strip.

All distances use one consistent length unit (mm in the slot study).
The strip can be unrolled exactly because it is extruded, and each
cell consists of two triangles on the same planar rectangle. No UVs
or edge-graph paths are used as estimates for a general garment.
"""
from dataclasses import dataclass
import numpy as np

from study_trace import require


def norm(v):
    return np.linalg.norm(v, axis=-1)


def rectangle(points, faces, rows):
    """Certify a regular, hole-free index grid with either diagonal per cell."""
    require(points.ndim == 2 and points.shape[1] == 3 and np.isfinite(points).all(),
            "Bad strip vertices")
    require(rows > 1 and len(points) % rows == 0 and len(points) > rows, "Bad strip size")
    require(faces.ndim == 2 and faces.shape[1] == 3 and np.issubdtype(faces.dtype, np.integer)
            and (faces >= 0).all() and (faces < len(points)).all(), "Bad strip indices")
    grid = points.reshape(-1, rows, 3).astype(float)
    along = np.diff(grid[:, 0], axis=0)
    axis = grid[0, -1]-grid[0, 0]
    require(norm(axis) > 0 and (norm(along) > 0).all(), "Collapsed strip")
    axis = axis/norm(axis)
    offsets = (grid[0]-grid[0, 0])@axis
    require((np.diff(offsets) > 0).all(), "Folded cross section")
    model = grid[:, :1]+offsets[None, :, None]*axis
    require(np.max(norm(model-grid)) <= 1.e-9 and np.max(np.abs(along@axis)) <= 1.e-9,
            "Expected a right extrusion")
    cells = {}
    for a, b, c in faces.astype(int):
        triplet = frozenset((a, b, c))
        i = min(t//rows for t in triplet)
        j = min(t % rows for t in triplet)
        require(j < rows-1 and len(triplet) == 3, "Bad cell")
        start = i*rows+j
        corners = [start, start+rows, start+rows+1, start+1]
        require(triplet.issubset(corners), "Triangle skips a cell")
        missing, = set(corners)-triplet
        cells.setdefault(start, []).append(corners.index(missing))
    require(len(cells) == (len(grid)-1)*(rows-1) and
            all(len(pair) == 2 and abs(pair[0]-pair[1]) == 2 for pair in cells.values()),
            "Gap or overlap in strip")
    u = np.r_[0., np.cumsum(norm(along))]
    uv = np.column_stack((np.repeat(u, rows), np.tile(offsets, len(u))))
    for k in range(3):
        i, j = faces[:, k], faces[:, (k+1) % 3]
        require(np.max(abs(norm(uv[i]-uv[j])-norm(points[i]-points[j]))) <= 1.e-8,
                "Unrolled lengths disagree")
    return uv


def stretches(uv, faces, accepted):
    """Maximum principal length ratio per triangle, including shear."""
    ref = uv[faces]
    a = ref[:, 1:]-ref[:, :1]
    require(np.all(np.abs(np.linalg.det(a)) > 0), "Collapsed material frame")
    p = accepted[..., faces, :]
    jac = np.linalg.inv(a)@(p[..., 1:, :]-p[..., :1, :])
    gram = jac@jac.swapaxes(-1, -2)
    x, y, z = gram[..., 0, 0], gram[..., 1, 1], gram[..., 0, 1]
    return np.sqrt(.5*(x+y+np.hypot(x-y, 2*z)))


def project_pair(q, a, b, ra, rb):
    """Closest point to q in the intersection of two balls, vectorized.

    Try each ball alone. If both constraints bind, the closest point
    lies on their common circle. Concentric and empty pairs are invalid.
    """
    d = norm(b-a)
    require(np.isfinite(q).all() and np.isfinite(a).all() and np.isfinite(b).all()
            and np.isfinite(ra).all() and np.isfinite(rb).all()
            and np.all(d > 0) and np.all(ra >= 0) and np.all(rb >= 0)
            and np.all(d <= ra+rb+1.e-10), "Invalid pair of reach balls")

    def single(c, radius):
        v = q-c
        length = norm(v)
        return c+v*np.minimum(1., radius/np.where(length == 0, 1., length))[..., None]

    qa = single(a, ra)
    qb = single(b, rb)
    ok_a = norm(qa-b) <= rb+1.e-10
    ok_b = norm(qb-a) <= ra+1.e-10
    axis = (b-a)/d[..., None]
    l = (d*d+ra*ra-rb*rb)/(2*d)
    radial = (q-a)-axis*((q-a)*axis).sum(axis=-1, keepdims=True)
    length = norm(radial)
    radius = np.sqrt(np.maximum(ra*ra-l*l, 0.))
    require(np.all(ok_a | ok_b | (length > 1.e-12) | (radius <= 1.e-10)), "Ambiguous projection")
    factor = radius/np.where(length == 0, 1., length)
    circle = a+axis*l[..., None]+radial*factor[..., None]
    result = np.where(ok_a[..., None], qa, np.where(ok_b[..., None], qb, circle))
    require(np.all(norm(result-a) <= ra+1.e-8) and np.all(norm(result-b) <= rb+1.e-8),
            "Projection outside reach balls")
    return result


def path_samples(uv, faces, vertex, pin):
    """Piecewise-linear material line, split wherever it crosses a cell edge.

    Return vertex weights at all break points. The arc length in a
    deformed strip is the sum of distances between these samples.
    """
    require(vertex != pin and 0 <= min(vertex, pin) and max(vertex, pin) < len(uv), "Bad path")
    q = uv[faces]
    endpoints = uv[[vertex, pin]]
    pair = (endpoints-q[:, :1])@np.linalg.inv(q[:, 1:]-q[:, :1])
    w = np.concatenate([1.-pair.sum(axis=2, keepdims=True), pair], axis=2)
    a, diff = w[:, 0], w[:, 1]-w[:, 0]
    crossing = -a/np.where(np.abs(diff) > 1.e-12, diff, 1.)
    lo = np.maximum(0., np.where(diff > 1.e-12, crossing, 0.).max(axis=1))
    hi = np.minimum(1., np.where(diff < -1.e-12, crossing, 1.).min(axis=1))
    use = (lo+1.e-10 < hi) & ((np.abs(diff) > 1.e-12) | (a >= -1.e-9)).all(axis=1)
    knots = np.unique(np.r_[0., np.round(lo[use], 12), np.round(hi[use], 12), 1.])
    weights = np.zeros((len(knots), len(uv)))
    for i, u in enumerate(knots):
        bary = a+u*diff
        f = bary.min(axis=1).argmax()
        require(bary[f].min() >= -1.e-8, "Material path leaves the strip")
        weights[i, faces[f]] = bary[f]
    require(np.max(abs(weights@uv-(endpoints[0]+knots[:, None]*(endpoints[1]-endpoints[0])))) < 1.e-7,
            "Invalid material interpolation")
    return weights


@dataclass
class Reach:
    ratio: np.ndarray
    pin: np.ndarray
    distance: np.ndarray
    projection: np.ndarray
    pair: np.ndarray
    exact: np.ndarray


def reach(rest, uv, rows, ids, targets, cap=1.):
    """Minimum directional stretch to hit the target and a miss bound.

    The ratio is a necessary lower bound. The miss bound uses opposing
    pairs. It is the exact distance to the intersection of ALL pin balls
    only where exact is True. Even then it need not be attainable by a
    cloth. No interactions with other targets or collisions are modeled.
    """
    require(np.isfinite(cap) and cap >= 1., "Use a length cap of at least one")
    require(ids.ndim == 1 and len(ids) > 0 and np.issubdtype(ids.dtype, np.integer)
            and (ids >= rows).all() and (ids < len(rest)-rows).all()
            and len(set(ids)) == len(ids) and targets.shape[-2:] == (len(ids), 3),
            "Bad brush")
    pins = np.r_[0:rows, len(rest)-rows:len(rest)]
    fixed = rest[pins]
    lengths = norm(uv[ids, None]-uv[pins])
    require((lengths > 0).all(), "Zero distance to a pin")
    current = targets[..., None, :]
    ratio = norm(current-fixed)/lengths
    radii = cap*lengths
    pairs = project_pair(current, fixed[:rows], fixed[rows:], radii[:, :rows], radii[:, rows:])
    gap = norm(pairs-current)
    key = gap.argmax(-1)
    best = np.take_along_axis(pairs, key[..., None, None], axis=-2)[..., 0, :]
    exact = (norm(best[..., None, :]-fixed) <= radii+1.e-8).all(axis=-1)
    return Reach(ratio.max(-1), pins[ratio.argmax(-1)], gap.max(-1), best, key, exact)
