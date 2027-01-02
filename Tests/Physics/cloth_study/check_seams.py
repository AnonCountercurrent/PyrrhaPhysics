"""End-to-end landmark checks through Stitch::links and prepareLayers."""
import argparse
import copy
import csv
import math
from pathlib import Path

import numpy as np

from seam_fixtures import check, fixture, run


def small(a, b, marks=()):
    n = len(a)
    return dict(schema="study.seam.1", pointsMm=[[x,0,0] for x in a]+[[x,20,0] for x in b],
                a=list(range(n)), b=list(range(n,n+len(b))), bOrder="forward",
                marks=[[i,n+j] for i,j in marks])


def suite(build, root):
    rows = []
    def preview(label, doc, rejection=None):
        ans = run(build, doc, root/label, False, bool(rejection))
        if rejection:
            check(rejection in ans, "Wrong rejection in "+label+" "+ans)
            rows.append(dict(test=label, verdict="rejected", threads=None, detail=ans))
        else:
            rows.append(dict(test=label, verdict="pass", threads=len(ans["links"]), detail=""))
            for link in ans["links"]:
                check(0 <= link["mix"] <= 1 and link["stiffness"] > 0, "Invalid weight")
        return ans

    base = fixture(kind="quarter", zipper=16)
    mark = base["marks"][0]
    for z, offset, last in [(16, 10, 39), (-16, 14, 39), (0,4,23)]:
        v = preview("zip"+str(z), dict(base,zipFrames=z))
        check(v["progressA"][2] == v["progressB"][2] == 375000000, "Wrong common time")
        check(v["originalA"][2] == 250000000 and v["originalB"][2] == 500000000, "Lost input arcs")
        [x] = [x for x in v["links"] if x["p"] == mark[0] and x["i"] == mark[1] == x["j"]]
        check(x["startFrame"] == offset and all(t["endFrame"] == last for t in v["links"]),
              "Incorrect zip or release")
        check(all(z*(b["startFrame"]-a["startFrame"]) >= 0 for a,b in zip(v["links"],v["links"][1:])),
              "Restarted zipper")
    v = preview("infinite", dict(base,holdFrames=0))
    check(all(t["endFrame"] == 0 for t in v["links"]), "Infinite hold acquired a release")
    raw = fixture(length=175)
    v = preview("equal", raw)
    check(v["oldLinks"] == v["links"] and len(v["links"]) == 15, "No-landmark behavior changed")
    natural = preview("natural", dict(raw, marks=[[raw["a"][6], raw["b"][3]]]))
    check(v["links"] == natural["links"], "Natural coincidence moved")
    v = preview("long", fixture())
    check(math.isclose(v["segments"][0]["ratio"], 1.2) and len(v["links"]) == 15, "Lost length ratio")
    a = preview("joint", dict(base,joint=True))
    b = preview("jointSwap", fixture(kind="quarter", zipper=16, joint=True, reverse=True, swap=True))
    check(a["jointInput"] == b["jointInput"] and a["links"] == b["links"], "Mirror mismatch")
    swapped = dict(base,a=base["b"],b=base["a"],marks=[mark[::-1]])
    s = preview("exchange",swapped)
    check(a["progressA"] == s["progressB"] and a["progressB"] == s["progressA"], "Asymmetric progress")
    check([t["startFrame"] for t in a["links"]] == [t["startFrame"] for t in s["links"]],
          "Asymmetric zip time")
    curved = small([0,1,2,3,4],[0,1,2,3,5],[(1,2),(3,3)])
    curved["pointsMm"][1][2] = .5
    c = preview("curved",curved)
    check(len(c["segments"]) == 3 and c["segments"][0]["aMm"] > 1., "Expected curved length")
    tiny = preview("near",small([0,.25,.25000005,1],[0,.5,1],[(1,1)]))
    check(len(tiny["links"]) == 4 and tiny["links"][1]["i"] == tiny["links"][1]["j"]
          and tiny["links"][2]["p"] == 2, "Lost a close neighbor")
    for name, marks, error in [
            ("twice", [mark,mark], "repeats"), ("foreignA", [[mark[1],mark[0]]],"off chain"),
            ("foreignB", [[mark[0],999999]],"off chain"), ("off", [[13,mark[1]]],"off chain"),
            ("end", [[0,mark[1]]],"endpoint"), ("missing", [[2]], "two vertex"),
            ("extra", [[2,5,6]], "two vertex"), ("cross", [mark,[3,mark[1]-1]],"crosses")]:
        preview(name,dict(base,marks=marks),error)
    preview("reversed",dict(base,marks=[mark,[3,mark[1]+1]],bOrder="reverse"),"crosses")
    preview("direction",dict(base,bOrder="auto"),"direction")
    preview("zero",small([0,1,1,4],[0,1,2]),"zero")
    preview("underflow",small([0,1.e-11,1],[0,1]),"Quantization")
    preview("mappedLoss",small([0,.4,.4000000007,1],[0,.99,1],[(1,1)]),"Quantization")
    preview("duplicate",dict(base,a=[0,1,2,1]),"repeated")
    broken = copy.deepcopy(base)
    broken["a"][3] = 12
    preview("interior",broken,"boundary")
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("build", type=Path)
    ap.add_argument("dest", type=Path)
    args = ap.parse_args()
    results = suite(args.build.resolve(),args.dest.resolve())
    with (args.dest/"checks.csv").open("x", newline="") as f:
        out = csv.DictWriter(f, list(results[0]))
        out.writeheader()
        out.writerows(results)
    print(len(results), "landmark and mirroring checks passed")
