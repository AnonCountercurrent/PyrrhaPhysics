"""Verify an integer-frame geometry benchmark against recorded substep distances."""
import argparse
import csv
import json
from pathlib import Path


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def check(folder, report, baseline=None):
    result = json.loads((folder/"result.json").read_text(encoding="utf-8"))
    contacts = {(int(r["step"]), int(r["collider"])):r for r in read(folder/"contact.csv")}
    cfg = result["physics"]
    data = read(report)
    times, peak, rows = {}, 0, {}
    for row in data:
        t,index,observed = (int(row[k]) for k in ("frame","collider","observed"))
        key = t,index,observed
        assert key not in rows and observed in (0,1)
        rows[key] = row
        times[t] = times.get(t, 0) + float(row["seconds"])
        step = (t-result["startFrame"])*cfg["substeps"]
        body = cfg["colliders"][index]
        assert 0 <= int(row["second_face"]) < body["faceCount"]
        distance = float(row["distance_m"])
        assert distance >= 0
        if step:
            column = "proxy_margin_m" if observed else "target_margin_m"
            former = float(contacts[step,index][column]) + body["radius"] + cfg["material"]["thickness"]/2
            peak = max(peak,abs(distance-former))
    assert times and len(data) == len(times)*len(cfg["colliders"])*2
    assert peak < 1e-10, peak
    print(len(data), "measurements, max difference to rounded worker CSV (m)", peak)
    if baseline:
        ref = read(baseline)
        assert len(ref)==len(data)
        different = 0
        for row in ref:
            key = tuple(int(row[k]) for k in ("frame","collider","observed"))
            current = rows.pop(key)
            assert abs(float(current["distance_m"])-float(row["distance_m"])) < 1e-12
            different += int(any(current[k]!=row[k] for k in ("first_face","second_face")))
        print(different,"tied witness changes, speed ratio",
              sum(float(row["seconds"]) for row in ref)/sum(times.values()))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("report",type=Path)
    parser.add_argument("--baseline",type=Path)
    check(**vars(parser.parse_args()))
