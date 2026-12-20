"""Confirm line-scan evidence and separate measured clearance from fixed-coverage forecasts."""
import argparse
from collections import Counter
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

from pressure_study import expected, load, save, stamp


def location(summary):
    if not summary or summary["state"]!="measured":
        return None
    hits = summary["cloth"]
    selected = summary["selected"]
    occupied = set()
    for i in selected:
        assert not occupied.intersection(hits[i]["vertices"])
        occupied.update(hits[i]["vertices"])
    assert abs(sum(summary["intervalsMm"])-summary["spanMm"])<1.e-7
    assert abs(summary["spanMm"]-summary["requiredMm"]-summary["slackMm"])<1.e-7
    return dict(crossings=len(hits),independent=len(selected),separations=summary["intervalsMm"],
                faces=[p["face"] for p in hits],winding=[p["normalSign"] for p in hits],
                spanMm=summary["spanMm"],requiredMm=summary["requiredMm"],slackMm=summary["slackMm"])


def inspect(root, path, digest):
    assert path.name=="lines.json" and path.resolve().parents[1]==root
    assert stamp(path)==digest
    index = load(path)
    assert re.fullmatch("lift-view-[a-f0-9]{8}",index["source"])
    source = root/index["source"]/"cases.json"
    assert stamp(source)==index["digest"]
    batches = {}
    for b in load(source)["columns"]:
        assert re.fullmatch("PressureLift_[a-f0-9]{12}",b["source"])
        meta = root/b["source"]/"lift.json"
        assert stamp(meta)==b["sourceSha256"]
        doc = load(meta)
        for item in doc["versions"]:
            batches[item["job"]] = (doc,item)
    measures = []
    counts,classes,tests = Counter(),Counter(),Counter()
    for row in index["rows"]:
        assert re.fullmatch("[a-f0-9]{32}",row["job"])
        file = path.parent/(row["job"]+".json")
        assert stamp(file)==row["sha256"]
        trace = load(file)
        assert all(row[k]==v for k,v in trace.items() if k not in ("views","record"))
        doc,item = batches.pop(row["job"])
        arm = expected(item,doc)
        sub = doc["settings"]["substeps"]
        first = trace["record"]
        for label,shot in trace["views"].items():
            for side in ("target","proxy"):
                r = shot[side]
                assert sum(r["states"].values())==index["rays"]
                assert sum(r["hitsAndDisjoint"].values())==r["states"].get("measured",0)
                counts.update(r["states"])
                classes.update(r["hitsAndDisjoint"])
                tests["grids"]+=1
                tests["reference"]+=r["independentlyChecked"]
                tests["shortRays"]+=r["shortOfSpace"]
                for h in list(r["focus"].values())+list(r["byLayers"].values()):
                    loc = location(h)
                    if loc and loc["slackMm"] < -index["epsMm"]:
                        tests["shortRepresentatives"]+=1
                assert abs(shot["scheduledMm"]-arm[shot["step"]])<1.e-8
        init = trace["views"]["frame0"]["target"]["focus"]["center"]
        assert init["state"]=="measured" and abs(init["spanMm"]-arm[0])<.001
        chosen = trace["views"]["rejected" if first else "frame66"]
        target,proxy = chosen["target"],chosen["proxy"]
        center = location(target["focus"]["center"])
        # The target rig translates along its center normal. This deliberately
        # keeps the measured occupancy fixed, allowing no lateral escape.
        margin = arm[chosen["step"]:]-center["requiredMm"]
        short = np.flatnonzero(margin<-.001)
        forecast = dict(minMm=float(margin.min()),firstShortFrame=(
            (chosen["step"]+int(short[0]))/sub if len(short) else None))
        report = dict(name=row["name"],job=row["job"],strength=row["strength"],gapMm=row["gapMm"],
                      frame=chosen["frame"],phase=row["phase"],center=center,ifCoveragePersists=forecast,
                      tightest=location(target["tightest"]),proxy=location(proxy["tightest"]))
        if first:
            assert first["step"]==chosen["step"] and first["collider"]=="Forearm"
            report["nearCloth"] = location(target["focus"]["targetfirstM"])
            report["nearBody"] = location(target["focus"]["targetsecondM"])
            report["targetMm"] = first["witnesses"]["target"]["distanceMm"]
            report["proxyMm"] = first["witnesses"]["proxy"]["distanceMm"]
        measures.append(report)
    assert not batches
    return dict(source=path.parent.name,sha256=digest,index=index["digest"],step=index["stepMm"],
                states=dict(counts),groups=dict(classes),allTests=dict(tests),rows=measures)


def run(scans):
    if not __debug__:
        raise RuntimeError("Assertions required")
    folder = Path(scans[0][0]).resolve().parents[1]
    assert folder.name=="data"
    studies = [inspect(folder,Path(f),h) for f,h in scans]
    assert len(set(s["index"] for s in studies))==1
    assert len(set(s["step"] for s in studies))==len(studies)
    for doc in studies:
        for a,b in zip(doc["rows"],studies[0]["rows"]):
            assert all(a[k]==v for k,v in b.items() if k not in ("tightest","proxy"))
        print(doc["states"],doc["groups"],doc["allTests"])
    out = folder/("fold-report-"+uuid4().hex[:8])
    out.mkdir()
    print(out.name,save(out/"report.json",dict(version=1,studies=studies)))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan",dest="scans",nargs=2,action="append",required=True)
    run(**vars(parser.parse_args()))
