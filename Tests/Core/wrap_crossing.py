"""Independently verify WrapProbe's zero-clearance witnesses with NumPy."""
import argparse
import json
from pathlib import Path

import numpy as np


def intersections(a, b):
    # Strict interior hits only. A resting touch or a shared edge is insufficient.
    for i in range(3):
        m = np.column_stack((a[i]-a[(i+1)%3], b[1]-b[0], b[2]-b[0]))
        if abs(np.linalg.det(m)) < 1e-18:
            continue
        t, u, v = np.linalg.solve(m, a[i]-b[0])
        if min(t,1-t,u,v,1-u-v) > 1e-8:
            yield (1-t)*a[i] + t*a[(i+1)%3]


def check(report, cache):
    doc = json.loads(report.read_text(encoding="utf-8"))
    low, high = (cache/job for job in doc["source_jobs"])
    meta = json.loads((high/"job.json").read_text(encoding="utf-8"))
    bodies = meta["physics"]["colliders"]
    count = meta["vertexCount"]
    motion = np.memmap(high/"input/motion.bin", "<f4", "r").reshape(meta["motion"]["shape"])
    poses = np.memmap(high/"output/positions.bin", "<f4", "r").reshape(-1,count,3)
    topology = np.fromfile(low/"input/triangles.bin", "<u4").reshape(-1,3)
    faces = np.fromfile(high/"input/colliderTriangles.bin", "<u4").reshape(-1,3)
    worst = (0,None)
    hits = strict = 0
    for frame in doc["frames"]:
        t = frame["frame"]
        step = t*meta["physics"]["substeps"]
        base = offset = 0
        for body, pair in zip(bodies,frame["clearance"]):
            if pair["target_m"] == 0:
                hits += 1
                # Reversing both indices and positions leaves face ids intact.
                a = poses[t,topology[pair["target_face"]]].astype(float)
                b = motion[step,base+faces[offset+pair["body_face"]]].astype(float)
                points = list(intersections(a,b)) + list(intersections(b,a))
                if points:
                    strict += 1
                    for p in points:
                        for q in points:
                            span = np.linalg.norm(p-q)*1000
                            if span > worst[0]:
                                worst = (span,(t,pair["target_face"],pair["body_face"]))
            base += body["vertexCount"]
            offset += body["faceCount"]
    print("Witnesses {} with strict edge hits {}/{}; longest chord {:.5f} mm at {}"
          .format(report.name,strict,hits,*worst))
    if strict != hits:
        raise AssertionError("Inspect touching or parallel faces separately")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("cache",type=Path,help="Root containing the two job directories")
    args = parser.parse_args()
    check(args.report,args.cache)
