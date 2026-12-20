"""Create a portable synchronized section view from the audited two-layer controls."""
import argparse
import json
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from layer_audit import split
from pressure_study import load, stamp


def section(surface):
    # Slice the triangle edges with Z=0. Store all bends of this polyline.
    # This test fixture has exactly one continuous graph over X per layer.
    xyz,triangles = surface
    edges = np.unique(np.sort(np.concatenate((triangles[:,[0,1]],triangles[:,[1,2]],triangles[:,[2,0]])),axis=1),axis=0)
    output = []
    for p in xyz.astype(float)*1000:
        a,b = np.moveaxis(p[edges],1,0)
        hits = (a[:,2]>=0)!=(b[:,2]>=0)
        a,b = a[hits],b[hits]
        pts = (a-(b-a)*(a[:,2]/(b[:,2]-a[:,2]))[:,None])[:,:2]
        pts = pts[pts[:,0].argsort()]
        assert len(pts)>=6 and pts[0,0]<-20 and pts[-1,0]>20
        output.append(np.round(pts,6).tolist())
    return output


def run(file,digest):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert file.name=="audit.json" and stamp(file)==digest
    report = load(file)
    assert re.fullmatch("layer-test-[a-f0-9]{8}",report["source"])
    parent = file.resolve().parents[1]
    archive = parent/report["source"]
    assert stamp(archive/"layers.json")==report["sha256"]
    info = load(archive/"layers.json")
    data = {}
    for name in ("press","up","pass","passUp"):
        folder = archive/"cache"/"pyrrha"/name
        record,results = info["cases"][name],report["cases"][name]
        assert stamp(folder/"job.json")==record["sha256"]["job.json"]
        assert stamp(folder/"output"/"positions.bin")==record["outputHash"]
        assert stamp(file.parent/(name+".json"))==results["samplesSha256"]
        rows = load(file.parent/(name+".json"))
        meshes = split(folder,load(folder/"job.json"),record["blocks"])
        sections = {part:section(mesh) for part,mesh in meshes.items()}
        assert len(rows)==217
        for t,row in enumerate(rows):
            assert row["step"]==t
            for layer,samples in sections.items():
                x,y = np.array(samples[t]).T
                assert abs(np.interp(0,x,y)-row[layer+"Mm"])<.00001
        data[name] = dict(outer=sections["outer"],inner=sections["inner"],
                          gap=[row["gapMm"] for row in rows],signed=[row["signedMm"] for row in rows],
                          first=results["firstTouch"],lower=results["boundMm"])
    out = parent/("layer-view-"+uuid4().hex[:8])
    out.mkdir()
    html = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    assert html.count("__DATA__")==1
    text = html.replace("__DATA__",json.dumps(data,separators=(",",":"),allow_nan=False))
    text = text.replace("__AUDIT__",file.parent.name).replace("__SHA__",digest)
    with (out/"index.html").open("xb") as target:
        target.write(text.encode("utf-8"))
    print(out.name,stamp(out/"index.html"))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("digest")
    run(**vars(parser.parse_args()))
