"""Offline comparison of hem resolutions. Requires a separate Python with NumPy."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def fields(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


class Take:
    def __init__(self, project, meta, name):
        self.root = project/"cache"/"pyrrha"/meta["versions"][name]["job"]
        doc = fields(self.root/"result.json")
        self.spec = doc
        assert doc["inputHash"] == meta["versions"][name]["reopened_hash"]
        assert doc["vertexCount"] == meta["vertices"]
        n = doc["vertexCount"]
        self.poses = np.memmap(self.root/"output/positions.bin", "<f4", "r").reshape(-1,n,3)
        self.samples = np.memmap(self.root/"input/samples.bin", "<f4", "r").reshape(-1,n,3)
        self.faces = np.fromfile(self.root/"input/triangles.bin", "<u4").reshape(-1,3)
        assert self.poses.shape == self.samples.shape == (121,n,3)
        for i, points in enumerate(self.poses):
            assert hashlib.sha256(points.tobytes()).hexdigest() == doc["frameHashes"][i]


def norms(vectors):
    return np.linalg.norm(vectors, axis=1)


def normals(points, faces):
    a,b,c = points[faces].transpose(1,0,2)
    v = np.cross(b-a,c-a)
    areas = norms(v)
    assert np.all(areas > 1e-14)
    return v / areas[:,None]


def angles(a,b):
    return np.rad2deg(np.arccos(np.clip(np.sum(a*b,axis=1),-1,1)))


def stats(values):
    assert np.all(np.isfinite(values))
    return dict(median=float(np.median(values)), p95=float(np.percentile(values,95)),
                maximum=float(values.max()), rms=float(np.sqrt(np.mean(values*values))))


class Correspondence:
    def __init__(self, a, b, mapping):
        self.segments = mapping["segments"]
        self.n = a.samples.shape[1]
        parent = np.array(mapping["parent"],dtype=np.int64)
        assert parent.shape == (b.samples.shape[1], 4)
        assert parent[:,0].min()>=0 and parent[:,0].max()<len(a.faces)
        assert np.all(parent[:,1:]>=0) and np.all(parent[:,1:].sum(axis=1)==self.segments)
        self.indices = a.faces[parent[:,0]]
        self.weights = parent[:,1:]/self.segments
        self.a, self.b = a.faces, b.faces
        assert len(self.a)*self.segments**2 == len(self.b)
        self.parent_faces = np.repeat(np.arange(len(self.a)),self.segments**2)
        original, dense = a.samples[0].astype(float), b.samples[0].astype(float)
        assert np.array_equal(original,dense[:self.n])
        assert np.max(norms(dense-self.sample(original))) < 3e-7
        cosine = np.sum(normals(original,self.a)[self.parent_faces]*normals(dense,self.b),axis=1)
        assert cosine.min()>0.99999

    def sample(self, points):
        return np.einsum("vi,vij->vj",self.weights,points[self.indices])

    def compare(self, low, high):
        result = {}
        for t in range(121):
            original, dense = low.poses[t].astype(float), high.poses[t].astype(float)
            controls = dense[:self.n]
            reference = self.sample(original)
            reconstructed = self.sample(controls)
            # The same high-resolution solve, sampled only at the original indices.
            # Removing that interpolation isolates variation inside each parent triangle.
            detail = (dense-reconstructed)*1000
            animated_low, animated_high = low.samples[t].astype(float), high.samples[t].astype(float)
            assert np.array_equal(animated_low,animated_high[:self.n])
            source = (animated_high-self.sample(animated_low))*1000
            data = dict(input_mm=stats(norms(source)), shared_mm=stats(1000*norms(controls-original)),
                        versus_coarse_mm=stats(1000*norms(dense-reference)),
                        within_parent_mm=stats(norms(detail[self.n:] if len(detail)>self.n else detail)))
            if t in (0,20,25,40,60,80,85,87,90,100,120):
                normal = normals(dense,self.b)
                parent = normals(controls,self.a)[self.parent_faces]
                data["versus_coarse_deg"] = stats(angles(normal,normals(original,self.a)[self.parent_faces]))
                data["within_parent_deg"] = stats(angles(normal,parent))
                data["over_90_deg"] = int((np.sum(normal*parent,axis=1)<0).sum())
            result[t] = data
        return result


def run(project, low, high, report):
    base = fields(project/"data"/low/"demo.json")
    target = fields(project/"data"/high/"demo.json")
    assert base["verified"] and target["verified"]
    assert target["base_vertices"] == base["vertices"]
    mapping = fields(project/"data"/high/"mapping.json")
    output = {}
    for mode in ("rest","lift"):
        a,b = Take(project,base,mode), Take(project,target,mode)
        for field in ("material","gravityY","selfContact","solver"):
            assert a.spec["physics"][field] == b.spec["physics"][field], field
        mapping_to_target = Correspondence(a,b,mapping)
        result = mapping_to_target.compare(a,b)
        output[mode] = result
        print(mode, "peak input (mm)",max(r["input_mm"]["maximum"] for r in result.values()))
        for t in (0,20,60,87,120):
            values = result[t]
            print(t, {key:round(value["p95"],5) for key,value in values.items() if isinstance(value,dict)})
    with report.open("x",encoding="utf-8") as file:
        json.dump(output, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("low")
    parser.add_argument("high")
    parser.add_argument("report",type=Path)
    run(**vars(parser.parse_args()))
