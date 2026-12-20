"""Compare material anchors and axial paths across two independent sleeve takes."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import numpy as np

from sleeve_drape import distances, import_bytes, load, Pattern


def summary(values):
    return dict(zip(("p50","p95","max"),np.percentile(values,[50,95,100]).tolist()))


class Take:
    def __init__(self,base,pose):
        self.source = base.name
        self.meta = load(base/"solve.json")
        self.pattern = p = Pattern(True)
        info = self.meta["versions"][pose]
        assert info["verified"]
        self.job = job = base.parents[1]/"cache"/"pyrrha"/info["job"]
        spec = load(job/"job.json")
        result = load(job/"result.json")
        assert info["outputHash"]==result["outputHash"]
        self.positions = import_bytes(job,result["positions"])
        self.driver = import_bytes(job,spec["samples"])
        self.faces = import_bytes(job,spec["triangles"])
        self.size = len(p.points)
        self.zones = dict(everywhere=np.arange(self.size),
                          elbow=np.array(p.rings[1][6:13]).ravel(),
                          sleeve=np.array(p.rings[1]).ravel(),hem=p.hem,
                          cuff=p.rings[1][-1])
        self.rays = {key:np.array([ring[k] for ring in p.rings[1]]) for k,key in
                     ((0,"under"),(6,"outer"),(12,"top"),(18,"inner"))}
        self.bind = self.positions[0].astype(float)

    def analyze(self,t):
        def paths(points):
            return {k:float(distances(points[idx[1:]],points[idx[:-1]]).sum()) for k,idx in self.rays.items()}
        def ratios(points):
            tri = points[self.faces]
            return np.linalg.norm(tri-np.roll(tri,1,axis=1),axis=2)
        x = self.positions[t].astype(float)
        r = self.driver[t].astype(float)
        stretch = ratios(x)/ratios(self.bind)
        return dict(frame=t,bindPathMm=paths(self.bind),driverPathMm=paths(r),resultPathMm=paths(x),
                    edgeLengthRatio=summary(stretch),minEdgeRatio=float(stretch.min()),
                    goalDistanceMm={k:summary(distances(x[idx],r[idx])) for k,idx in self.zones.items()})


def compare(a,b,pose):
    first,second = Take(a,pose),Take(b,pose)
    n = first.size
    assert second.size==n and np.array_equal(first.bind[:n],second.bind[:n])
    stop = min(first.meta["end"],second.meta["end"])
    same = sorted(set([0,first.meta["settings"]["start"],first.meta["settings"]["arrival"],
                       min(stop,120),stop]))
    pairs = {}
    def at(t,u):
        x,y = first.positions[t],second.positions[u]
        assert distances(first.driver[t,:n],second.driver[u,:n]).max()<.0005
        return {key:summary(distances(x[idx],y[idx])) for key,idx in first.zones.items()}
    for t in same:
        pairs[str(t)] = at(t,t)
    last = at(first.meta["end"],second.meta["end"])
    print("Material anchor distances in mm",pairs[str(stop)],"last",last)
    detail = {item.source:item.analyze(item.meta["end"]) for item in (first,second)}
    report = dict(pose=pose,first=a.name,second=b.name,matchedFramesMm=pairs,
                  heldEndpointMm=last,metrics=detail)
    path = b/pose/("match-"+uuid4().hex[:8]+".json")
    with path.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2)
    print(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("a",type=Path)
    p.add_argument("b",type=Path)
    p.add_argument("pose",default="Flex120",nargs="?")
    compare(**vars(p.parse_args()))
