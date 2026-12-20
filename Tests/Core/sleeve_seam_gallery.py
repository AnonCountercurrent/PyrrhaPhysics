"""Build a self-contained comparison page with relative links to unmodified VP2 images."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

from sleeve_catalog import require
from sleeve_kinematics import checked
from sleeve_seam_screen import MODES, TIMES, summary, validate


def run(file, digest):
    score = json.loads(checked(file, digest))
    project = file.resolve().parents[2]
    folder = file.parent
    require(score["version"] == 1 and score["frames"] == TIMES and
            re.fullmatch(r"sleeve-screen-[0-9a-f]{8}", folder.name) and
            folder.resolve().parent == project / "data" and
            re.fullmatch(r"gui-[0-9a-f]{32}", score["source"]), "Unknown comparison")
    source = project / "data" / score["source"]
    doc, root = validate(source / "measure.json", score["sha256"])
    require(project == root and score["count"] == len(doc["files"]) and
            all(doc[k] == score[k] for k in ("width", "height", "before", "after")),
            "Unexpected source")
    shots = project / "images" / source.name
    expected = [(t, c, d) for t in TIMES for c in doc["witnesses"] for d in doc["lights"]]
    require(len(score["rows"]) == len(expected) and summary(score["rows"]) == score["all"],
            "Inconsistent summary")
    for (t, camera, light), row in zip(expected, score["rows"]):
        name = "{}-{}-{}".format(t, camera, light)
        sample = doc["samples"][str(t)]
        require(row["key"] == name and (row["frame"], row["camera"], row["light"]) ==
                (t, camera, light) and row["pixels"] == sample["cameras"][camera]["pixels"]
                and re.fullmatch("[0-9a-f]{64}", sample["reference"]) and
                row["lowHit"] and row["highHit"] and abs(row["lowHit"]["depthMm"]) < .01 and
                row["coverage"] >= .99 and row["repeated"]["changed"] == 0, "Invalid view " + name)
        for mode in MODES:
            key = name + "-" + mode
            checked(shots / (key + ".png"), doc["files"][key])
            stats = [row["across"][mode]]
            if mode != "high":
                stats.extend((row["band"][mode], row["whole"][mode]))
            require(all(item["n"] > 0 and 0 <= item["mean"] <= item["max"] <= 255
                        for item in stats), "Invalid readings")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    require(template.count("__DATA__") == 1, "Missing slot")
    payload = json.dumps(dict(score, scores=folder.name), ensure_ascii=True, allow_nan=False)
    html = template.replace("__DATA__", payload.replace("<", "\\u003c")).encode("utf8")
    out = project / "data" / ("seam-gallery-" + uuid4().hex[:8])
    out.mkdir()
    with (out / "index.html").open("xb") as handle:
        handle.write(html)
    print(out.name, sha256(html).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("digest")
    run(**vars(parser.parse_args()))
