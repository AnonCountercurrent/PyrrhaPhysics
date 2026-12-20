"""Compare GUI preflight to serialized initial samples from a previous Maya capture."""
import argparse
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from pressure_study import import_bytes, load, pair, read_rows, save, stamp


def surfaces(job, identity):
    doc = load(job/"job.json")
    assert identity == {k:doc[k] for k in identity}
    mesh = import_bytes(job, doc["samples"])[:1], import_bytes(job, doc["triangles"])
    triangles = import_bytes(job, doc["colliderTriangles"])
    samples = import_bytes(job, doc["motion"])[:1]
    bodies = {}
    v = f = 0
    for entry in doc["physics"]["colliders"]:
        count, size = entry["vertexCount"], entry["faceCount"]
        bodies[entry["id"]] = samples[:,v:v+count], triangles[f:f+size]
        f += size
        v += count
    assert v == samples.shape[1] and f == len(triangles)
    return mesh, bodies


def witness(first, second, faces):
    # Independent check of the two reported triangles. Enumerate all pairs
    # of simplices and minimize on their affine hulls. Boundary solutions
    # are supplied by lower-dimensional simplices.
    from itertools import combinations
    def features(mesh, face):
        indices = mesh[1][face].tolist()
        for count in (1,2,3):
            for ids in combinations(indices, count):
                yield mesh[0][0, list(ids)].astype(float)*1000, ids

    best = dict(mm=float("inf"))
    for a, left in features(first, faces[0]):
        for b, right in features(second, faces[1]):
            mat = np.vstack((a[1:]-a[0], b[0]-b[1:])).T
            coeff, _, rank, _ = np.linalg.lstsq(mat, b[0]-a[0], rcond=None)
            if rank != len(coeff) or min(coeff, default=0.) < 0:
                continue
            u, v = np.split(coeff, [len(a)-1])
            if sum(u) > 1 or sum(v) > 1:
                continue
            p = a[0] + u@(a[1:]-a[0])
            q = b[0] + v@(b[1:]-b[0])
            distance = np.linalg.norm(p-q)
            if distance < best["mm"]:
                best = dict(mm=distance, left=left, right=right, points=[p.tolist(),q.tolist()])
    return best


def run(path, expected, probe):
    project = path.parents[2]
    report = load(path)
    source = report["source"]
    assert re.fullmatch("(Tunic|PressPair)_[a-f0-9]{12}", source)
    shot = project / "data" / source / "shot.json"
    assert stamp(shot) == expected
    data = load(shot)
    version, = [v for v in data["versions"] if report["scene"] in (v["source"]["scene"], v.get("scene"))]
    reference = version if version.get("scene") == report["scene"] else version["source"]
    assert Path(report["scene"]).name == report["scene"]
    assert stamp(project/"scenes"/source/report["scene"]) == reference["sceneSha256"]
    cache = project/"cache/pyrrha"
    request = cache/version["job"]/"pair.json"
    assert stamp(request) == version["evidence"]["pair.json"]
    ids = load(request)["members"]
    result = report["report"]
    assert [m["clothId"] for m in result["members"]] == [m["clothId"] for m in ids]
    a, b = [surfaces(cache/item["jobId"], item) for item in ids]
    assert set(a[1]) == set(b[1]) == set(data["colliders"])
    for uid, body in a[1].items():
        assert all(np.array_equal(x, y) for x,y in zip(body,b[1][uid]))
    output = project/"data"/("initial-gap-"+uuid4().hex[:10])
    output.mkdir()
    trace = dict(source=source, scene=report["scene"], job=version["job"], gui=stamp(path),
                 shot=expected, probe=stamp(probe), rows=[])

    def measure(first, second, gap, faces):
        label = "gap"+str(len(trace["rows"]))
        fields, checksum = pair(output, label, probe, first, second, threads=1)
        row, = read_rows(output/(label+".csv"))
        actual = fields["gap_mm"][0]
        measured = [int(row[k]) for k in ("face_a", "face_b")]
        assert abs(gap-actual) < 1.e-8, (gap, actual)
        selected = witness(first, second, faces)
        check = witness(first, second, measured)
        assert max(abs(x["mm"]-actual) for x in (selected, check)) < 1.e-8, (selected, check, actual)
        if faces != measured:
            assert np.max(np.abs(np.array(selected["points"])-check["points"])) < 1.e-8
            print("Shared closest feature", faces, measured, selected["left"], selected["right"])
        trace["rows"].append(dict(label=label, faces=faces, preflightMm=gap, captureMm=actual,
                                  probeFaces=measured, selected=selected, check=check, csvSha256=checksum))

    measure(a[0], b[0], result["gapMm"], [result["firstFace"], result["secondFace"]])
    assert len(result["contacts"]) == 2*len(a[1])
    for row in result["contacts"]:
        member = (a,b)[row["member"]]
        cloth, body = member[0], member[1][row["colliderId"]]
        assert row["clothCorners"] == cloth[1][row["clothFace"]].tolist()
        assert row["colliderCorners"] == body[1][row["colliderFace"]].tolist()
        measure(cloth, body, row["gapMm"], [row["clothFace"], row["colliderFace"]])
    print(output.name, save(output/"compare.json", trace))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gui", type=Path)
    parser.add_argument("shot_digest")
    parser.add_argument("probe", type=Path)
    args = parser.parse_args()
    run(args.gui.resolve(), args.shot_digest, args.probe.resolve())
