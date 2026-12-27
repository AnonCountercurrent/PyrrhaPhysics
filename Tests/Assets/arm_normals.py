"""Smooth the skin across the overlapping Meridian forearm meshes.

The upper body's open rims sit inside the detailed arms. Sample the same
normal field on both surfaces, using weights attached to the bind pose.
Never weld or offset points. Clothing does not participate in this pass.
"""
import numpy as np
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

from surface_net import dot, length, normals, unit
from studio import ease


NAMES = ("UpperBody", "L_Forearm", "R_Forearm")
RECORD = np.dtype([("vertex", "<u4"), ("direction", "<f4", (3,))])


def kernel(points, query, source, count, sigma):
    if len(source) < count:
        raise ValueError("Missing forearm surface")
    distance, index = cKDTree(points[source]).query(query, k=count)
    weights = np.exp((distance[:, :1]**2 - distance**2) / (2 * sigma**2))
    weights /= weights.sum(axis=1)[:, None]
    offsets = np.arange(0, weights.size + 1, count)
    matrix = csr_matrix((weights.ravel(), source[index].ravel(), offsets),
                        shape=(len(query), len(points)))
    return matrix, distance[:, 0]


class ArmNormals:
    """Bind-space coordinates and search radii in mm, in Maya Y-up axes."""

    def __init__(self, archive):
        self.rest = {}
        self.faces = {}
        for name in NAMES:
            cm = np.frombuffer(archive.read(name + ".cm"), "<f4").reshape(-1, 3)
            self.rest[name] = cm.astype(float) * 10.
            self.faces[name] = np.frombuffer(archive.read(name + ".tri"), "<u4").reshape(-1, 3)
        points = np.concatenate(list(self.rest.values()))
        x, y, _ = points.T
        upper = np.arange(len(points)) < len(self.rest["UpperBody"])
        band = (np.abs(x) > 170.) & (y > 997.) & (y < 1158.)
        self.ids = np.flatnonzero(band)
        query = points[self.ids]
        # The arm has much finer triangles. Give the two surfaces equal
        # influence despite the different sample counts and edge lengths.
        self.body, d0 = kernel(points, query, np.flatnonzero(band & upper), 11, 5.75)
        self.arm, d1 = kernel(points, query, np.flatnonzero(band & ~upper), 35, 3.5)
        height = y[self.ids]
        self.blend = (ease(height, 1003., 1022.) * ease(height, 1152., 1133.)
                      * ease(np.maximum(d0, d1), 15., 6.))

    def evaluate(self, posed):
        """Use per-mesh positions in any consistent unit and the bind topology."""
        raw = []
        for name in NAMES:
            points = posed[name]
            if points.shape != self.rest[name].shape:
                raise ValueError("Unexpected vertex count on " + name)
            raw.append(normals(points, self.faces[name]))
        original = np.concatenate(raw)
        shared = unit(unit(self.body @ original) + unit(self.arm @ original))
        before = original[self.ids]
        after = unit(before + self.blend[:, None] * (shared - before))
        if (not np.isfinite(after).all() or np.min(length(after)) < .9999
                or np.any(dot(before, after) < .8)):
            raise ValueError("Check the skin at the forearm junction")
        result = {}
        start = 0
        for name in NAMES:
            end = start + len(posed[name])
            keep = (self.ids >= start) & (self.ids < end) & (self.blend > .001)
            result[name] = (self.ids[keep] - start, after[keep])
            start = end
        return result


def write_bind_normals(archive, parts):
    junction = ArmNormals(archive)
    data = junction.evaluate(junction.rest)
    for part in parts:
        name = part["name"]
        if name in data:
            ids, directions = data[name]
            rows = np.empty(len(ids), dtype=RECORD)
            rows["vertex"] = ids
            rows["direction"] = directions
            part["skinNormals"] = name + ".normals"
            archive.writestr(part["skinNormals"], rows.tobytes())
