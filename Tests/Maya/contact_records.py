"""Independent reader for recorded collider pairs, including sidecar integrity."""
import csv
import hashlib
import json
import math
import struct


def records(job, diagnostics=None):
    doc = json.loads((job/"result.json").read_text(encoding="utf-8"))
    spec = doc["physics"]
    meta = doc["contactSurfaces"]
    assert meta["schemaVersion"]==1 and meta["path"]=="output/contact.bin"
    colliders = spec["colliders"]
    frames = doc["endFrame"]-doc["startFrame"]+1
    points = sum(c["vertexCount"] for c in colliders)
    index_bytes = sum(c["faceCount"]*12 for c in colliders)
    path = job/meta["path"]
    assert path.stat().st_size==meta["bytes"]==8+index_bytes+frames*(24*points+64)
    with ((diagnostics or job)/"contact.csv").open(newline="") as file:
        reference = {(int(r["step"]),int(r["collider"])): r for r in csv.DictReader(file)}
    assert len(reference)==(frames-1)*spec["substeps"]*len(colliders)
    with path.open("rb") as f, (job/"input"/"motion.bin").open("rb") as inputs:
        digest = hashlib.sha256()

        def field(data):
            if isinstance(data,str):
                data = data.encode("utf-8")
            digest.update(struct.pack("<Q",len(data)))
            digest.update(data)

        magic = f.read(8)
        assert magic == b"PYRCNT01"
        digest.update(magic)
        for name in ("jobId","clothId","inputHash","outputHash","topologyHash"):
            field(doc[name])
        digest.update(struct.pack("<iid",doc["startFrame"],doc["endFrame"],doc["fps"]))
        for c in colliders:
            faces = f.read(c["faceCount"]*12)
            assert hashlib.sha256(struct.pack("<I",c["vertexCount"])+faces).hexdigest()==c["topologyHash"]
            field(c["id"])
            field(c["topologyHash"])
            digest.update(struct.pack("<II",c["vertexCount"],c["faceCount"]))
        hashes = []
        for t in range(frames):
            step = spec["substeps"]*t
            inputs.seek(12*points*step)
            stamp = hashlib.sha256()
            for i,c in enumerate(colliders):
                size = c["vertexCount"]*12
                target = f.read(size)
                actual = f.read(size)
                stamp.update(target)
                stamp.update(actual)
                assert len(actual)==size and target==inputs.read(size)
                if t==0:
                    assert actual == target
                    continue
                maximum, peak = -1, -1
                for v,(a,b) in enumerate(zip(struct.iter_unpack("<fff",target),struct.iter_unpack("<fff",actual))):
                    # Match the first maximum of the reported distances.
                    # Distinct squared lengths can round to the same norm.
                    d = math.sqrt(sum((x-y)*(x-y) for x,y in zip(a,b)))
                    assert math.isfinite(d)
                    if d>maximum:
                        maximum,peak = d,v
                row = reference[step,i]
                assert abs(maximum-float(row["tracking_m"]))<1e-10
                assert peak==int(row["tracking_vertex"]), (t,i,peak,row)
            hashes.append(stamp.hexdigest().encode("ascii"))
        footer = f.read()
        assert footer==b"".join(hashes)
        field(footer)
        assert digest.hexdigest()==meta["indexHash"]
    return meta["bytes"]
