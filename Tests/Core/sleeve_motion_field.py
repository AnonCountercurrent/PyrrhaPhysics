"""Pinned geometry, face-varying bases and charts for the real motion comparison."""
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np

from filter_study import check_padding
from pose_decode import angle, stats, unit
from pose_rgb import rgb
from sleeve_catalog import require
from sleeve_decode import blocks, child, grid, zones
from sleeve_kinematics import checked, distances
from sleeve_normals import Pattern, Snapshot, stencil


TIMES = list(range(24, 144))
EXTRA = (24, 37, 45, 54, 55, 56, 72, 100, 143)


def read_pair(folder, row):
    path = row["file"]
    require(path in ("%s-%04d.bin" % (mode, row["frame"]) for mode in ("basis", "seek")),
            "Unexpected axis file")
    data = checked(folder/path, row["sha256"])
    size = 1702*24+3280*108
    require(len(data) == row["bytes"] == 2*size, "Incomplete Maya axes")
    result = []
    for offset in (0, size):
        p = np.frombuffer(data, "<f8", 1702*3, offset=offset).reshape(-1, 3)
        raw = np.frombuffer(data, "<f4", 3280*27, offset=offset+1702*24)
        n, t, b = raw.reshape(3, -1, 3, 3).astype(float)
        axes = np.stack([unit(a) for a in (t, b, n)], axis=2)
        det = np.linalg.det(axes)
        require(np.isfinite(p).all() and np.all(np.abs(det) > .5), "Invalid Maya basis")
        result.append((p, axes))
    return result


def difference(a, b):
    labels = ["tangent", "bitangent", "normal"]
    return dict(maxMm=float(distances(a[0], b[0]).max()),
                **{k:float(angle(a[1][:,:,i].reshape(-1,3), b[1][:,:,i].reshape(-1,3)).max())
                   for i,k in enumerate(labels)})


def seams(mesh, flags):
    # Pair both UV chart sides in the same physical orientation.
    edges = {}
    for f, opposite in zip(*np.where(flags)):
        a, b = (opposite+1)%3, (opposite+2)%3
        if mesh.lf[f,a] > mesh.lf[f,b]:
            a, b = b, a
        edges.setdefault(tuple(mesh.lf[f,[a,b]]), []).append((f,a,b))
    require(all(len(pair)==2 for pair in edges.values()), "Unpaired UV cut")
    faces, weights = [], []
    for pair in edges.values():
        for j in range(28):
            t = (j+.5)/28
            for f,a,b in pair:
                bary = [0.,0.,0.]
                bary[a], bary[b] = 1.-t, t
                faces.append(f)
                weights.append(bary)
    return np.array(faces), np.array(weights)


def surface(s, groups, cuts, uv):
    # One point per material child face, plus 28 pairs per cut edge.
    hi = np.arange(len(s.hf))
    a = np.full((len(hi),3), 1./3.)
    lo = hi//49
    b = np.tile(stencil(7).mean(axis=1), (len(s.lf),1))
    faces, bary = seams(s, cuts)
    indices, weights = child(faces, bary, 7)
    lo = np.hstack([lo, faces])
    b = np.vstack([b, bary])
    hi = np.hstack([hi, indices])
    a = np.vstack([a, weights])
    coords = np.einsum("ni,nij->nj", b, uv[lo])
    i = len(s.hf)
    ff = np.arange(len(hi)) < i
    elbow = np.einsum("ni,ni->n",b,groups["elbow"][lo]) >= .5
    masks = dict(whole=ff, elbow=ff & elbow, seam=~ff, elbowSeam=~ff & elbow)
    require(all(mask.any() for mask in masks.values()), "Empty region")
    return (lo, b, hi, a, coords, masks)


def image(base, row, name, valid):
    frame = row["frame"]
    key = row[name]
    require(key["directory"] == name+"-"+str(frame), "Unexpected map path")
    folder = base/key["directory"]
    side = (folder/"pose.sha256").read_bytes()
    require(side == (key["sha256"]+"\n").encode(), "Changed checksum")
    meta = json.loads(checked(folder/"pose.json", key["sha256"]))
    bits = 8 if name=="byte" else 16
    require(meta["frame"] == frame and (meta["height"],meta["width"]) == valid.shape and
            meta["format"]=="pyrrha.pose" and meta["version"]==1 and meta["colorSpace"]=="linear"
            and meta["origin"]=="upperLeft" and meta["normal"]["bitsPerChannel"]==bits
            and meta["normal"]["channels"]==["tangent","bitangent","normal"]
            and meta["thresholdMm"]==5 and meta["stats"]["paddingRadius"]==8 and
            not meta["stats"]["contestedPadding"], "Unexpected encoding")
    colors, flags = rgb(folder), rgb(folder,"risk")
    require(np.array_equal(valid,flags[:,:,0]>0) and not flags[~valid].any() and
            int(valid.sum())==meta["stats"]["covered"], "Incorrect coverage")
    mm = checked(folder/"deviation.f32",meta["deviation"]["sha256"])
    deviation = np.frombuffer(mm, "<f4").reshape(valid.shape)
    clean = colors.copy()
    clean[~valid] = [1<<(bits-1),1<<(bits-1),(1<<bits)-1]
    n = check_padding(clean, colors, valid, 8)
    require(n==meta["stats"]["padded"], "Padding changed")
    return colors, flags, deviation, meta


class Shot:
    def __init__(self, path, stamp):
        require(__debug__, "Use the checked interpreter")
        self.base = path.resolve().parent
        self.project = project = self.base.parents[1]
        self.info = t = json.loads(checked(path, stamp))
        require(self.base.parent == project/"data" and t["version"] == 1 and
                re.fullmatch("sleeve-corners-[a-f0-9]{8}", t["axes"]), "Unexpected study")
        self.folder = self.base.parent/t["axes"]
        self.axes = d = json.loads(checked(self.folder/"axes.json", t["axesSha256"]))
        task = json.loads(checked(project/d["source"], d["sourceSha256"]))
        require(task["proof"]["verified"] and task["proof"]["accepted"] and
                task["proof"]["id"]==t["clip"] and task["compared"]==953 and
                [r["frame"] for r in d["records"]]==TIMES and d["stack"]==["preview","skin"] and
                d["order"]==["points-f64","normal-f32","tangent-f32","bitangent-f32"] and
                d["space"]=="world-m" and d["spec"]["preview"]==d["spec"]["skin"],
                "Wrong motion evidence")
        ref = project/d["capture"]
        capture = json.loads(checked(ref,d["captureSha256"]))
        require(capture["sha256"]==task["proof"]["snapshotSha256"]==t["snapshotSha256"]
                and capture["frames"]==TIMES, "Wrong source capture")
        pattern = Pattern(True)
        self.s = s = Snapshot(ref,pattern)
        layout = s.lf.tobytes()+s.uv_ids.tobytes()+s.uv.tobytes()
        require(sha256(layout).hexdigest()==d["layout"] and s.n==7 and s.meta["frames"]==TIMES
                and s.meta["source"]==task["summary"]["source"] and
                s.meta["receiver"]==task["summary"]["receiver"], "Wrong layout or source")
        self.rows = t["rows"]
        require([r["frame"] for r in self.rows]==([45,55] if t["trial"] else TIMES),
                "Wrong list of maps")
        self.groups, self.cuts = zones(s,pattern)
        self.lookups = {}
        for width in (1024,2048):
            mesh=copy(s)
            mesh.meta = dict(s.meta, texture=dict(s.meta["texture"],width=width,height=width))
            self.lookups[width] = grid(mesh)
        self.samples = surface(s, self.groups, self.cuts, self.lookups[1024][1])
        self.ref = task
        self.stamp = stamp

    def pair(self, t):
        return read_pair(self.folder, self.axes["records"][t-24])

    def recheck(self):
        rows=[]
        for r in self.axes["repeated"]:
            t = r["frame"]
            pair = self.pair(t)
            again = pair if r["identical"] else read_pair(self.folder, r)
            diffs = [difference(a,b) for a,b in zip(pair,again)]
            require(max(max(v.values()) for v in diffs)<.001, "Unstable Maya basis")
            rows.append(dict(frame=t, preview=diffs[0], skin=diffs[1], identical=r["identical"]))
        return rows

    def samples_at(self, frame):
        preview, skin = self.pair(frame)
        x, normals, y, n, t, b = self.s.at(frame)
        baseline = (y, np.stack([unit(a.astype(float)) for a in (t,b,n)],axis=2))
        drift = difference(skin,baseline)
        require(max(drift.values())<.01 and drift["maxMm"]<=.001, "Maya skin differs from capture")
        return x[self.s.hf], unit(normals.astype(float)), preview, skin, drift
