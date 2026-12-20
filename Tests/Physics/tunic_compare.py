"""Build an offline synchronized VP2 viewer with cuts from exact frame coordinates."""
import argparse
from pathlib import Path
import re
import json
import shutil
from uuid import uuid4

import numpy as np

from pressure_study import load, stamp, save, import_bytes
from tunic_audit import check_evidence

SECTIONS = (12, 77, 122)
VERSIONS = ("Lift", "LiftSeparate", "Free", "FreeSeparate")


def section(mesh, x):
    points, faces = mesh
    # Intersections of individual triangles with a world X plane.
    # Keep each segment independent to preserve folds and openings.
    result = []
    for p in points:
        triangles = p[faces].astype(np.float64)*1000
        above = triangles[:,:,0] >= x
        clipped = triangles[above.any(axis=1) & ~above.all(axis=1)]
        next_point = np.roll(clipped,-1,axis=1)
        cut = (clipped[:,:,0] >= x) != (next_point[:,:,0] >= x)
        a,b = clipped[cut],next_point[cut]
        points_on_plane = a+(b-a)*((x-a[:,0])/(b[:,0]-a[:,0]))[:,None]
        segments = points_on_plane[:,[2,1]].reshape(-1,2,2)
        # Limit file size to the front lower panel. Clip display in SVG.
        segments = segments[(segments[:,:,1].min(axis=1)<1240) &
                            (segments[:,:,1].max(axis=1)>722) &
                            (segments[:,:,0].max(axis=1)>-10)]
        result.append(np.round(segments.reshape(-1,4),3).tolist())
    return result


def geometry(jobs, variant, original):
    parts = {}
    rows = []
    for i,side in enumerate(("outer","inner")):
        path = jobs/variant["jobs"][i]
        check_evidence(path,variant["verification"][i]["evidence"])
        doc = load(path/"result.json")
        source = load(path/"job.json")
        assert stamp(path/doc["positions"]["path"]) == doc["outputHash"]
        cloth = import_bytes(path,doc["positions"])
        parts[side] = cloth,import_bytes(path,source["triangles"])
        if i:
            continue
        assert len(doc["physics"]["colliders"]) == 1
        parts["body"] = (import_bytes(path,source["motion"])[::doc["physics"]["substeps"]],
                         import_bytes(path,source["colliderTriangles"]))
        if not original["grab"]:
            continue
        channels = doc["physics"]["drives"]
        slot, = (k for k,c in enumerate(channels) if c["kind"]=="grab")
        start = sum(c["pointCount"] for c in channels[:slot])
        data = {k:import_bytes(path,f) for k,f in source["driveStreams"].items()}
        for j in range(start, start+channels[slot]["pointCount"]):
            n = int(data["indices"][j])
            p = cloth[:,n].astype(float)
            target = data["targets"][::doc["physics"]["substeps"],j]
            delta = np.linalg.norm(p-target,axis=-1)*1000.
            rows.append(dict(index=n, weight=float(data["weights"][j]),
                             hold=float(delta[60:81].max()), binding=float(delta[20])))
    return {x:{k:section(m,x) for k,m in parts.items()} for x in SECTIONS}, rows


def build(audit, expected, poses, digest):
    assert stamp(audit) == expected and stamp(poses) == digest
    report = load(audit)
    source = load(poses)
    stem = report["source"]
    assert source["id"] == stem and re.fullmatch("Tunic_[0-9a-f]{12}", stem)
    base = audit.resolve().parents[1]
    assert poses.resolve().parents[1] == base
    take = base/stem/"shot.json"
    assert stamp(take) == report["sha256"] == source["sha256"]
    data = load(take)
    assert data["settings"]["end"]==120
    manifest = {row["name"]: row for row in data["versions"]}
    payload = dict(id=stem, versions={})
    names = set()
    for name in VERSIONS:
        row = manifest[name.replace("Separate","")]
        variant = row["independent"] if name.endswith("Separate") else row
        results = report["versions"][name]
        assert results["scene"]==variant["scene"]
        cuts, rows = geometry(base.parent/"cache"/"pyrrha", variant, row)
        one = dict(sections=cuts, vertices=rows, minGap=results["gapsMm"],
                   minimum=results.get("combined",{}).get("minimum"),
                   violation=results["minGap"], motion=results["grab"], seconds=results["seconds"])
        for side in ("outer","inner"):
            record = results["members"][side]
            one[side] = record["hem"]
        payload["versions"][name] = one
        for angle in (("front","hem") if row["grab"] else ("front",)):
            for frame in range(121):
                names.add("{}-{}-{:03d}.png".format(name,angle,frame))
    assert set(source["images"]) == names
    folder = base/("tunic-view-"+uuid4().hex[:10])
    folder.mkdir()
    assets = folder/"frames"
    assets.mkdir()
    for name in sorted(names):
        target = assets/name
        with (poses.parent/"frames"/name).open("rb") as raw, target.open("xb") as sink:
            shutil.copyfileobj(raw,sink)
        assert stamp(target) == source["images"][name]
    template = Path(__file__).with_suffix(".html")
    body = json.dumps(payload, allow_nan=False, separators=(",",":"))
    html = template.read_text(encoding="utf-8").replace("__DATA__",body)
    assert "__DATA__" not in html and stamp(audit)==expected and stamp(poses)==digest
    index = folder/"index.html"
    with index.open("xb") as sink:
        sink.write(html.encode("utf8"))
    save(folder/"sources.json",dict(take=stem, shot=source["sha256"], audit=audit.parent.name,
                                    auditSha256=expected, gui=poses.parent.name, images=source["images"],
                                    posesSha256=digest, index=stamp(index), template=stamp(template)))
    print(folder.name,stamp(index))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("audit", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("poses", type=Path)
    parser.add_argument("receipt")
    args = parser.parse_args()
    build(args.audit,args.sha256,args.poses,args.receipt)
