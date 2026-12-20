"""Build the checked, offline VP2 motion viewer from three completed measurements."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_motion_view import label, stats, validate
from sleeve_selection import write


def check_run(project, path, stamp, suite):
    score = json.loads(checked(path, stamp))
    name = score["source"]
    require(path.resolve().parents[1] == project/"data" and re.fullmatch(r"gui-[0-9a-f]{32}", name)
            and score["suite"] == suite and score["version"] == 1, "Unexpected capture")
    folder = project/"data"/name
    doc = json.loads(checked(folder/"measure.json", score["sha256"]))
    validate(doc, project)
    require(doc["suite"] == suite and score["count"] == len(doc["files"]) and
            json.loads((folder/"result.json").read_bytes())["ok"], "Incomplete scene")
    expected = [(t, *pose) for t in doc["times"] for pose in doc["poses"]]
    rows = score["rows"]
    require(expected == [(r["time"], r["camera"], r["light"]) for r in rows]
            and stats(rows) == {k:v for k, v in score["results"].items() if k != "redraws"},
            "Mismatched time, camera or measurement")
    images = project/"images"/name
    for key, digest in doc["files"].items():
        require(re.fullmatch(r"[A-Za-z0-9-]+", key), "Bad image name")
        checked(images/(key+".png"), digest)
    require(set(doc["settling"]) == set(doc["files"])-{"empty", "cold", "shown", "still", "last"},
            "Missing redraw proof")
    for key, series in doc["settling"].items():
        require(len(series) >= 2 and series[-1] == series[-2] == doc["files"][key], "Unstable image")
        for j, expected_sha in enumerate(series):
            checked(images/"passes"/(key+"-%d.png" % j), expected_sha)
    table = {}
    detail = suite == "MotionShade"
    for row in rows:
        base = "-".join((label(row["time"]), row["camera"], row["light"]))
        require(all(base+"-"+k in doc["files"] for k in doc["modes"]), "Missing screen")
        require(not any(v["maskDiff"] for v in row["vsSequence"].values()), "Changed receiver outline")
        values = row["vsHigh"] if detail else row["vsSequence"]
        table[base] = dict(outline=row.get("outline"),
                           scores={k:[values[k]["mean"], values[k]["p95"]] for k in doc["modes"] if k in values})
    summary = dict(root="../../images/"+name+"/", source="../"+name+"/measure.json",
                   record="../"+path.parent.name+"/screen.json", sha=stamp, times=doc["times"], table=table)
    return doc, summary


def prepare(pairs):
    project = Path(pairs[0]).resolve().parents[2]
    table = {}
    source = None
    for k, (tag, suite) in enumerate((("pose", "MotionShade"), ("node", "MotionNode"),
                                      ("number", "MotionNumber"))):
        doc, table[tag] = check_run(project, Path(pairs[k*2]), pairs[2*k+1], suite)
        shared = {key:doc[key] for key in ("receipt", "stamp", "motion", "width", "height", "cameras",
                                           "lights", "view", "source", "sceneSha256", "clip")}
        require(source is None or shared == source, "Incompatible scene, camera or view transform")
        source = shared
    require(source["width"] == 1585 and source["height"] == 700, "Unexpected original viewport")
    root = project/"data"/"pyrrha"/"clipMaps"/source["motion"]
    motion = json.loads(checked(root/"motion.json", source["stamp"]))
    risk = {}
    for k, row in enumerate(motion["frames"], 24):
        require(row["frame"] == k and row["fileFrame"] == k-23, "Unexpected sequence")
        checked(root/row["normal"]["path"], row["normal"]["sha256"])
        risk[str(k)] = {key:row["stats"][key] for key in ("nonPositiveZ", "beyondThreshold", "maxDistanceMm")}
    require(len(risk) == 120 and motion["review"]["texture"]["deviationMm"] == 5, "Invalid coverage")
    return project, dict(version=1, cases=table, risk=risk, source=source)


def run(pairs):
    project, data = prepare(pairs)
    template = Path(__file__).with_name("sleeve_motion_gallery.html").read_text(encoding="utf8")
    require(template.count("/*MOTION*/") == 1, "Missing template hook")
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    raw = template.replace("/*MOTION*/", payload).encode("utf8")
    dest = project/"data"/("motion-gallery-"+uuid4().hex[:8])
    dest.mkdir()
    stamp = write(dest/"motion.json", data)
    with (dest/"index.html").open("xb") as stream:
        stream.write(raw)
    print(dest.name, stamp, sha256(raw).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pairs", nargs=6)
    run(**vars(parser.parse_args()))
