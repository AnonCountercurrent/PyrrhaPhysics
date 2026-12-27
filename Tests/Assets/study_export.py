"""Make an offline, independent playback sample from two verified static jobs."""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re

import numpy as np


def encode(payload):
    return base64.b64encode(gzip.compress(payload,compresslevel=9,mtime=0)).decode("ascii")


def measures(stream):
    rest = stream[0].astype(float)*1000
    series = []
    for p in stream:
        d = p.astype(float)*1000-rest
        norms = np.linalg.norm(d,axis=1)
        series.append([round(float(v),6) for v in
                       (np.percentile(norms,95),norms.max(),d[:,1].min(),d[:,1].max())])
    return series


def read_job(path,*modes):
    doc = json.loads((path/"result.json").read_bytes())
    if (doc["schemaVersion"]!=8 or doc["physics"]["initialization"] not in modes
            or doc["startFrame"]!=0 or doc["endFrame"]!=90 or doc["physics"]["fixedWorldVertices"]
            or doc["physics"].get("drives") or doc["vertexCount"]>=65536):
        raise ValueError("Expected an unpinned 90-frame garment study")
    payload = (path/doc["positions"]["path"]).read_bytes()
    faces = np.fromfile(path/"input"/"triangles.bin","<u4")
    stream = np.frombuffer(payload,"<f4").reshape(91,doc["vertexCount"],3)
    if (hashlib.sha256(payload).hexdigest()!=doc["outputHash"] or not np.isfinite(stream).all()
            or faces.max()>=doc["vertexCount"]):
        raise ValueError("Invalid positions or faces")
    return stream,faces


def make_data(a,b,destination):
    x,tri = read_job(a,"contact-only")
    y,other = read_job(b,"sag-free-v1","sag-free-v2")
    if not np.array_equal(tri,other) or not np.array_equal(x[0],y[0]):
        raise ValueError("The comparison needs identical initial points and faces")
    info = json.loads((a/"job.json").read_bytes())
    collider, = info["physics"]["colliders"]
    n = collider["vertexCount"]
    body = np.fromfile(a/"input/motion.bin","<f4").reshape(-1,3*n)
    t = np.fromfile(a/"input/colliderTriangles.bin","<u4")
    if n>=65536 or not np.all(body==body[0]) or t.max()>=n:
        raise ValueError("Expected a static dress form")
    for name in ("motion.bin","colliderTriangles.bin"):
        if (a/"input"/name).read_bytes()!=(b/"input"/name).read_bytes():
            raise ValueError("The form must match across runs")
    record = dict(count=len(x[0]),indices=len(tri),frames=len(x),unit=.001,
                  form=n,formIndices=len(t),
                  measurements=[measures(x),measures(y)])
    payload = bytearray(x[0].tobytes()+body[0].tobytes()+tri.astype("<u2").tobytes()+t.astype("<u2").tobytes())
    for stream in (x,y):
        q = np.rint((stream.astype(float)-stream[0])*1e6)
        if np.abs(q).max()>=32768:
            raise ValueError("Delta out of range")
        # Delta coding is lossless after rounding each coordinate to 1 µm.
        payload.extend(np.diff(q.astype("<i2"),axis=0).tobytes())
    record["data"] = encode(payload)
    destination.write_text("const SAG_STUDY = "+json.dumps(record,separators=(",",":"))+";\n",
                           encoding="ascii")


def make_download(source,destination):
    data = source.read_bytes()
    if (not data.startswith(b"//Maya ASCII") or re.search(
            rb"(?i)[A-Z]:[/\\]|(?:file |sourceimages/|cache/|/users/)|fileInfo \"(?:osv|UUID|cutIdentifier)\"",
            data) or data.count(b"createNode script")!=1 or b"playbackOptions -min 0 -max 90" not in data):
        raise ValueError("Check the example for paths, dependencies and metadata")
    destination.write_text("const SAG_SCENE = '"+encode(data)+"';\n",encoding="ascii")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline",type=Path)
    parser.add_argument("fitted",type=Path)
    parser.add_argument("scene",type=Path)
    parser.add_argument("assets",type=Path)
    args = parser.parse_args()
    make_download(args.scene,args.assets/"sag-scene.js")
    make_data(args.baseline,args.fitted,args.assets/"sag-samples.js")
