"""Build an offline comparison index. Original VP2 PNGs stay in their test runs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_selection import write
from sleeve_target import relative


def read(path, stamp):
    return json.loads(checked(path, stamp))


def prepare(project, final, path, stamp):
    metrics = read(path, stamp)
    capture = read(path.parent/"measure.json", metrics["captureSha256"])
    name = metrics["pose"]
    item = final["results"][name]
    stage = project/"data"/capture["stage"]
    meta = json.loads((stage/"solve.json").read_bytes())
    part = meta["versions"][name]
    proof = json.loads((project/meta["proof"]).read_bytes())
    old = read(project/"data"/proof["evaluation"]/"evaluation.json", capture["receipt"])
    require(capture["receipt"] == metrics["receipt"] == proof["evaluationSha256"] and
            old["freezeSha256"] == final["freezeSha256"] and old["results"][name] == item
            and capture["prediction"] == item["prediction"] and capture["source"] == item["input"]
            and capture["frame"] == item["input"]["frame"] and part["job"] == item["input"]["job"]
            and metrics["snapshot"] == capture["snapshot"] and capture["pose"] == name,
            "Different displayed geometry or prediction")
    checked(project/part["scene"], capture["sceneSha256"])
    base = project/"data"/"pyrrha"/"bakes"/capture["snapshot"]/"textures"
    checked(base/"batch.json", capture["batch"])
    checked(base/("frame-%d" % capture["frame"])/"normal.png", capture["textures"]["direct"])
    require(len(metrics["results"]) == 6 and len(capture["files"]) == 38, "Incomplete gallery")
    for filename, checksum in capture["files"].items():
        checked(path.parent/(filename+".png"), checksum)
    for view in metrics["results"]:
        for kind in ("skin", "plain", "neutral", "mixed", "direct", "high"):
            require(view+"-"+kind in capture["files"], "Missing camera or material")
    require((capture["width"], capture["height"]) == (3505,1660), "Changed render resolution")
    source = relative(project/"data", path.parent)
    whole = item["shading"]["regions"]["whole"]
    return name, dict(root="../"+source+"/", angles=capture["angles"], frame=capture["frame"],
                      results=metrics["results"], metrics=path.name, sha256=stamp,
                      originalScore=capture["receipt"], originalComplete=capture["complete"],
                      view=capture["view"], distance=item["material"]["whole"]["projected"]["p95"],
                      angle=whole["mixed"]["p95"], nonpositive=whole["referenceBack"])


def run(evaluation, stamp, pairs):
    project = evaluation.resolve().parents[2]
    final = read(evaluation, stamp)
    require(final["complete"] and len(pairs) == 10, "Five checked runs required")
    cases = dict(prepare(project, final, Path(p), s) for p,s in zip(pairs[::2], pairs[1::2]))
    require(set(cases) == set(final["results"]), "Missing comparison")
    dest = project/"data"/("sleeve-gallery-"+uuid4().hex[:8])
    dest.mkdir()
    table = dict(evaluation=relative(project, evaluation), evaluationSha256=stamp, cases=cases)
    key = write(dest/"gallery.json", table)
    text = Path(__file__).with_name("sleeve_gallery.html").read_text(encoding="utf8")
    payload = json.dumps(table, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    require(text.count("/*GALLERY*/") == 1, "Wrong template")
    data = text.replace("/*GALLERY*/", payload).encode("utf8")
    with (dest/"index.html").open("xb") as out:
        out.write(data)
    print(dest.name, key, sha256(data).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evaluation", type=Path)
    parser.add_argument("stamp")
    parser.add_argument("pairs", nargs="+")
    run(**vars(parser.parse_args()))
