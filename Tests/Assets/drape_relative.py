"""Track material points in the initial nearest body triangles' moving frames.

The frames are measured from Maya's displayed target body. They are a
kinematic comparison, not friction constraints or tracked IPC contacts.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess

import numpy as np

from drape_metrics import csv_rows, length, regions


def unit(v):
    size = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(size < 1.e-9):
        raise ValueError("Degenerate axis on body")
    return v / size


def basis(xyz, faces):
    a, b, c = xyz[faces.T]
    u = unit(b - a)
    n = unit(np.cross(u, c - a))
    return (a + b + c) / 3, np.stack([u, np.cross(n, u), n], axis=1)


def local_coords(body, triangles, garment, ids):
    center, axes = basis(body, triangles)
    return np.einsum("ijk,ik->ij", axes[ids], garment - center[ids]), axes


class Reference:
    def __init__(self, body, triangles, garment, ids):
        self.face = ids
        self.triangles = triangles
        self.local, self.rest_axes = local_coords(body, triangles, garment, ids)

    def displacement(self, body, garment):
        p, _ = local_coords(body, self.triangles, garment, self.face)
        # Express the local change in bind-pose world axes. This removes
        # rigid movement and lets the original forearm define "towards wrist".
        return np.einsum("ijk,ij->ik", self.rest_axes[self.face], p - self.local)


def cuff_edges(garment, triangles):
    edges = np.stack([triangles.ravel(), triangles[:, [1, 2, 0]].ravel()], axis=-1)
    index, count = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    if count.max() > 2:
        raise ValueError("Non-manifold garment")
    boundary = index[count == 1]
    for side, sign in (("L", 1), ("R", -1)):
        use = np.all(garment[boundary, 0] * sign > 165., axis=1)
        rim = boundary[use]
        ids, degree = np.unique(rim.ravel(), return_counts=True)
        if len(ids) < 3 or not (degree == 2).all() or garment[ids, 1].max() > 1140.:
            raise ValueError("Cannot identify cuff rim")
        # Use bind-pose arc length so differently sampled edges do not
        # change the average. The axis joins the elbow and wrist pivots.
        a, b = garment[rim.T]
        weights = np.bincount(rim.ravel(), np.repeat(length(b - a), 2))[ids]
        axis = unit(np.array([17 * sign + .9, -308., 60 + sign * 7.9]))
        yield side, ids, weights / weights.sum(), axis


def closest(tool, folder, count, n_faces):
    raw = subprocess.check_output([str(tool), "--vertices", str(folder / "Jersey"),
                                   str(folder / "UpperBody")])
    hits = np.loadtxt(io.BytesIO(raw), dtype=float, delimiter=",", skiprows=1)
    if (hits.shape != (count, 3) or not np.array_equal(hits[:, 0], np.arange(count))
            or not np.isfinite(hits).all() or hits[:, 1].min() <= 0):
        raise ValueError("Invalid nearest point report")
    face = hits[:, 2].astype(int)
    if face.min() < 0 or face.max() >= n_faces or not np.array_equal(face, hits[:, 2]):
        raise ValueError("Invalid face index")
    return face


def verify_rigid(ref, body, garment):
    rotation = np.array([[0., -1., 0.], [0., 0., 1.], [-1., 0., 0.]])
    shift = np.array([3.7, -81.2, 407.])
    bias = np.array([1.7, -2.1, .5])
    for offset in (np.zeros(3), bias):
        local = ref.displacement(body @ rotation + shift, (garment + offset) @ rotation + shift)
        if np.max(np.abs(local - offset)) > 1.e-7:
            raise ValueError("Moving frame verification failed")


def snapshot(folder, name, topology, sha=None):
    if (folder / (name + ".tri")).read_bytes() != topology:
        raise ValueError("Topology changed on " + name)
    xyz = np.fromfile(folder / (name + ".xyz"), "<f4")
    if not np.isfinite(xyz).all() or (sha and hashlib.sha256(xyz).hexdigest() != sha):
        raise ValueError("Invalid sample on " + name)
    return xyz.reshape(-1, 3).astype(float) * 1000


def analyze(tool, source, target):
    frames = json.loads((source / "frames.json").read_bytes())["frames"]
    if not frames or frames[0]["frame"] != 0:
        raise ValueError("A bind frame at 0 is required")
    start = source / "0"
    t = (start / "UpperBody.tri").read_bytes()
    g = (start / "Jersey.tri").read_bytes()
    faces = np.frombuffer(t, "<u4").reshape(-1, 3)
    body = snapshot(start, "UpperBody", t)
    garment = snapshot(start, "Jersey", g, frames[0]["positionsHash"])
    ids = closest(tool, start, len(garment), len(faces))
    ref = Reference(body, faces, garment, ids)
    verify_rigid(ref, body, garment)
    masks = regions(garment)
    cuffs = list(cuff_edges(garment, np.frombuffer(g, "<u4").reshape(-1, 3)))
    rows = []
    for sample in frames:
        frame = sample["frame"]
        folder = source / str(frame)
        body_pose = snapshot(folder, "UpperBody", t)
        cloth_pose = snapshot(folder, "Jersey", g, sample["positionsHash"])
        if body_pose.shape != body.shape or cloth_pose.shape != garment.shape:
            raise ValueError("Inconsistent vertex count")
        delta = ref.displacement(body_pose, cloth_pose)
        d = length(delta)
        i = int(np.argmax(d))
        row = dict(frame=frame, p95=np.percentile(d, 95), peak=d[i], vertex=i, surfaceFace=ids[i])
        for name, mask in masks.items():
            row[name] = np.percentile(d[mask], 95)
        for side, points, weights, axis in cuffs:
            travel = delta[points] @ axis
            row[side + "_meanAxial"] = weights @ travel
            row[side + "_maxAxial"] = np.abs(travel).max()
            row[side + "_rimCount"] = len(points)
        rows.append(row)
        if frame % 30 == 0:
            print(frame, row["p95"], row["L_meanAxial"], flush=True)
    csv_rows(target, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    options = parser.parse_args()
    analyze(options.tool.resolve(), options.source, options.target)
