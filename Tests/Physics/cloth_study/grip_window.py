"""Relate accepted positions to the following frozen contact set."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path

import numpy as np

from force_audit import check_features, effective_resistance
from study_trace import capture, require
from surface_motion import measure, membership, tables

KINDS = ("PT", "EE", "PE", "PP")


def features_by_position(events, body, selected, first, last):
    """The force model for update k starts from accepted state k-1."""
    result = defaultdict(Counter)
    for part in events:
        mask = ((part["body"] == body) & (part["step"] > first) & (part["step"] <= last+1)
                & (part["ratio"] > 0.) & (part["load"] > 0.))
        for r in np.flatnonzero(mask):
            p = int(part["step"][r])-1
            kind = KINDS[int(part["primitive"][r])]
            ids = part["ids"][r]
            w = part["weights"][r]
            for j,vertex in enumerate(ids):
                if vertex in selected and abs(w[j]) > 1.e-10:
                    selected_point = result[p,int(vertex)]
                    selected_point[kind] += 1
                    if part["limit"][r] > 0.:
                        selected_point["limit"+kind] += 1
    return result


def export_window(job, trace, dest, body, first_frame, last_frame, grab=None):
    z = capture(job,trace)
    require(z.stride == 1, "Requires accepted substep positions")
    steps = z.job["physics"]["substeps"]
    first, last = [(x-z.job["startFrame"])*steps for x in (first_frame,last_frame)]
    require(0 < first <= last < len(z.steps)-1, "Leave one step for the frozen contact sample")
    choices = [(c["id"],ids[w>0]) for c,ids,w,g,_ in z.drives() if c["kind"]=="grab"
               and (grab is None or grab==c["id"]) and (g[first:last+1]>0).any()]
    require(len(choices)==1, "Specify exactly one active Grab")
    channel, ids = choices[0]
    points = sorted(map(int,ids))
    motion = measure(z,points,body)
    mapped = {key:i for key,i in zip(membership(z,points),points)}
    require(len(mapped)==len(points), "Duplicate point in the binding")
    feature_path = trace/"features.bin"
    kappa = effective_resistance(z,feature_path)
    events = []
    hits = check_features(z,feature_path,events)["touching"]
    counts = features_by_position(events,body,set(points),first,last)
    tables(z,points,body,motion,dest,hits,channel)
    with (dest/"points.csv").open(encoding="utf8",newline="") as f:
        rows = [r for r in csv.DictReader(f) if first<=int(r["step"])<=last]
    require(len(rows)==len(points)*(last-first+1), "Incomplete window")
    for r in rows:
        state = int(r.pop("step"))
        vertex = mapped[r["cloth"],int(r["vertex"])]
        contact = counts[state,vertex]
        require(bool(contact)==bool(int(r["normalSupport"])), "Frozen feature mismatch")
        r.update(acceptedStep=state,forceStep=state+1,globalVertex=vertex,kappa=kappa,
                 **{label:contact[label] for k in KINDS for label in (k,"limit"+k)})
    with (dest/"window.csv").open("x",newline="",encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out,list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("job","trace","output"):
        p.add_argument(k,type=Path)
    p.add_argument("--body",type=int,required=True)
    p.add_argument("--frames",nargs=2,type=int,required=True)
    p.add_argument("--grab")
    a = p.parse_args()
    window = export_window(a.job,a.trace,a.output,a.body,*a.frames,a.grab)
    print(len(window),"positions with",sum(int(r["normalSupport"]) for r in window),"positive support flags")
