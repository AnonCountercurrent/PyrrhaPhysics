"""Pair UV cuts, trace all four bilinear taps and derive their donors geometrically."""
from copy import copy
from hashlib import sha256
import json

import numpy as np

from pose_decode import unit
from pose_rgb import rgb
from sleeve_catalog import require
from sleeve_decode import child, grid
from sleeve_kinematics import checked
from sleeve_motion_field import EXTRA, TIMES, seams


KEYS = sorted(set(EXTRA).union(range(30, 37)))


def at_centers(lookup, y, x):
    face, uv, inv = lookup
    f = face[y, x]
    size = len(face)
    require(np.all(f >= 0), "Expected a valid donor")
    delta = np.stack([(x+.5)/size, (size-y-.5)/size], axis=1)-uv[f, 0]
    q = np.einsum("ni,nij->nj", delta, inv[f])
    b = np.column_stack([1.-q.sum(axis=1), q])
    require(b.min() >= -1.e-9, "Invalid donor barycentrics")
    hi, a = child(f, b, 7)
    return f, b, hi, a


def taps(coords, size):
    xy = (coords*[1, -1]+[0, 1])*size-.5
    p = np.floor(xy).astype(int)
    u, v = (xy-p).T
    weights = np.stack([(1-u)*(1-v), (1-u)*v, u*(1-v), u*v], axis=1)
    index = p[:, None]+np.array([[0, 0], [0, 1], [1, 0], [1, 1]])
    require(index.min() >= 0 and index.max() < size, "Image clamp necessary")
    return index[:, :, 1], index[:, :, 0], weights


def donors(face, y, x):
    # Enumerate only a UV edge's local footprint, preferring top / left on ties.
    h, w = face.shape
    require(y.min() >= 3 and y.max() < h-3 and x.min() >= 3 and x.max() < w-3, "Unexpected border")
    missing = face[y, x] < 0
    yy, xx = y.copy(), x.copy()
    offsets = sorted((i*i+j*j, i, j) for i in range(-3, 4) for j in range(-3, 4) if i or j)
    for _, dy, dx in offsets:
        keep = missing & (face[y+dy, x+dx] >= 0)
        yy[keep] += dy
        xx[keep] += dx
        missing[keep] = False
        if not np.any(missing):
            break
    require(not np.any(missing), "UV cut without a nearby covered texel")
    return yy, xx


def charts(s):
    parent = list(range(len(s.lf)))
    def root(i):
        while i != parent[i]:
            i = parent[i]
        return i

    seen = {}
    for i, ids in enumerate(s.uv_ids):
        for k in range(3):
            edge = tuple(sorted((ids[k], ids[k-1])))
            if edge in seen:
                parent[root(i)] = root(seen[edge])
            seen[edge] = i
    labels = np.array([root(i) for i in range(len(parent))])
    require(len(np.unique(labels)) == 3, "Unexpected UV islands")
    return labels


class Samples:
    def __init__(self, shot):
        s = shot.s
        faces, weights = seams(s, shot.cuts)
        self.count = len(faces)
        require(self.count == 106*28*2, "Missing UV cuts")
        # Add each endpoint from both sides. Keep these 212 pairs separate.
        outer = np.arange(len(faces)).reshape(-1, 28, 2)[:, [0, -1]].ravel()
        self.lo = np.r_[faces, faces[outer]]
        self.b = np.vstack([weights, np.eye(3)[weights[outer].argmax(axis=1)]])
        self.hi, self.a = child(self.lo, self.b, s.n)
        self.uv = np.einsum("ni,nij->nj", self.b, s.uv[s.uv_ids[self.lo]].astype(float))
        self.charts = charts(s)
        self.cut_edges = np.sort(s.lf[faces][weights > 0].reshape(-1, 2), axis=1)
        require(np.array_equal(self.cut_edges[::2], self.cut_edges[1::2]), "Wrong cut pairing")

    def surface(self, xyz, hn, axes):
        position = np.einsum("ni,nij->nj", self.a, xyz[self.hi])
        error = np.linalg.norm(position[::2]-position[1::2], axis=1).max()
        require(error < 1.e-9, "Unpaired physical positions")
        high = unit(np.einsum("ni,nij->nj", self.a, hn[self.hi]))
        basis = np.einsum("ni,nijk->njk", self.b, axes[self.lo])
        require(np.abs(np.linalg.det(basis)).min() > 1.e-6, "Singular basis")
        return position, high, basis


class Footprint:
    def __init__(self, shot, targets, size):
        self.size, self.targets = size, targets
        if size in shot.lookups:
            lookup = shot.lookups[size]
        else:
            mesh = copy(shot.s)
            mesh.meta = dict(mesh.meta, texture=dict(mesh.meta["texture"], width=size, height=size))
            lookup = grid(mesh)
        face = lookup[0]
        self.covered = int((face >= 0).sum())
        self.y, self.x, self.w = taps(targets.uv, size)
        self.pad = face[self.y, self.x] < 0
        self.yy, self.xx = donors(face, self.y, self.x)
        self.lo, self.b, self.hi, self.a = at_centers(lookup, self.yy.ravel(), self.xx.ravel())
        self.foreign = targets.charts[self.lo].reshape(self.w.shape) != targets.charts[targets.lo, None]
        self.other = self.lo.reshape(self.w.shape) != targets.lo[:, None]
        q = targets.uv*[size, -size]+[-.5, size-.5]
        shifted = np.stack([self.xx, self.yy], axis=2)-q[:, None]
        self.shift = self.blend(shifted)

    def rgb(self, colors):
        samples = colors[self.y, self.x]
        require(np.array_equal(samples, colors[self.yy, self.xx]), "Mismatched padding donor")
        return samples*(2./65535)-1.

    def blend(self, values):
        return np.einsum("ni,nij->nj", self.w, values)

    def normals(self, hn):
        return unit(np.einsum("ni,nij->nj", self.a, hn[self.hi])).reshape(-1, 4, 3)

    def mapping(self):
        return dict(covered=self.covered, samples=len(self.w), taps=self.w.size,
                    padded=int(self.pad.sum()), otherFace=int(self.other.sum()),
                    foreign=int(self.foreign.sum()), maxShift=float(np.linalg.norm(self.shift, axis=1).max()))


class Maps:
    def __init__(self, shot, path, stamp):
        self.folder = path.resolve().parent
        self.doc = doc = json.loads(checked(path, stamp))
        self.size = doc.get("width", 1024)
        require(self.folder.parent == shot.base.parent and path.name == "textures.json" and
                all(doc[k] == shot.info[k] for k in ("version", "axes", "axesSha256", "clip", "snapshotSha256"))
                and not doc["trial"] and self.size in (512, 1024, 2048, 4096), "Different geometry")
        self.times = KEYS if self.size == 4096 else TIMES
        self.rows = {row["frame"]:row for row in doc["rows"]}
        require([r["frame"] for r in doc["rows"]] == self.times, "Wrong frame list")

    def image(self, t, footprint):
        desc = self.rows[t]["direct"]
        require(desc["directory"] == "direct-"+str(t), "Unexpected texture folder")
        folder = self.folder/desc["directory"]
        meta = json.loads(checked(folder/"pose.json", desc["sha256"]))
        require(meta["width"] == meta["height"] == self.size == footprint.size and meta["frame"] == t and
                meta["normal"]["bitsPerChannel"] == 16 and meta["stats"]["paddingRadius"] == 8 and
                meta["stats"]["covered"] == footprint.covered and meta["colorSpace"] == "linear" and
                meta["normal"]["channels"] == ["tangent", "bitangent", "normal"] and
                meta["origin"] == "upperLeft", "Mismatched pose")
        pixels = rgb(folder)
        require(sha256(pixels.tobytes()).hexdigest() == meta["normal"]["decodedSha256"],
                "Normal texture changed")
        return pixels
