"""Validate friction evidence and object-pair mappings without changing any job.

Usage: python friction_records.py template EMPTY_DIR
       python friction_records.py check DIR [--allow-synthetic]
All CSV headers encode the required units. A source of simulation values
can document overrides, but cannot supply physical measurements.
"""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import statistics


SOURCES = "id kind reference permission originalUnits".split()
IDENTITY = "material swatch opponent face opposingFace direction opposingDirection condition".split()
READINGS = (["id", "source"] + IDENTITY +
            "split role method repeat normalN speedMmS angleDeg grooveDeg dragN lowN highN criterion missing".split())
BINDINGS = ("id source scene clothId colliderId operation value readings model frictionMmS newtonMmS "
            "stepS fitAction error errorUnit scope").split()
TABLES = {"sources": SOURCES, "readings": READINGS, "bindings": BINDINGS}
DIRECTIONS = {"warp", "weft", "bias+", "bias-", "isotropic", "unknown"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def template(folder):
    folder.mkdir(parents=True)
    for name, keys in TABLES.items():
        with (folder/(name+".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerow(keys)


def read(folder, name):
    with (folder/(name+".csv")).open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        require(rows.fieldnames == TABLES[name], name+" has missing, reordered or unrecognized columns")
        result = {}
        for r in rows:
            require(None not in r and None not in r.values(), "Wrong column count in "+name)
            item = {k:v.strip() for k,v in r.items()}
            key = item["id"]
            require(key and "|" not in key and key not in result, "Missing or duplicate "+name+" ID "+key)
            result[key] = item
    return result


def number(r, k, positive=False):
    try:
        x = float(r[k])
    except (TypeError, ValueError) as e:
        raise ValueError(r["id"]+" invalid "+k) from e
    require(math.isfinite(x) and (x > 0 if positive else x >= 0), r["id"]+" out of range "+k)
    return x


def filled(r, keys):
    for k in keys:
        require(r[k], r["id"]+" missing "+k)


def empty(r, keys):
    for k in keys:
        require(not r[k], r["id"]+" unexpected "+k)


def coefficient(r):
    """One repeat. Never combine two directions, regimes, loads or source records."""
    key = r["id"]
    method = r["method"]
    require(method in ("flat-onset", "groove-onset", "steady-drag"), key+" unrecognized protocol")
    require(r["repeat"].isdecimal() and int(r["repeat"])>0, key+" bad repeat index")
    for field in ("direction", "opposingDirection"):
        require(r[field] in DIRECTIONS, key+" bad direction")
    if r["missing"]:
        empty(r, ("angleDeg", "dragN", "lowN", "highN"))
        for k in ("normalN", "speedMmS"):
            if r[k]:
                number(r,k,True)
        if method != "steady-drag":
            empty(r, ("speedMmS",))
        if method != "groove-onset":
            empty(r, ("grooveDeg",))
        elif r["grooveDeg"]:
            require(number(r,"grooveDeg",True) < 90, key+" invalid groove angle")
        return None
    normal = number(r, "normalN", True)
    if method == "steady-drag":
        empty(r, ("angleDeg", "grooveDeg"))
        number(r, "speedMmS", True)
        force = number(r, "dragN")
        require(number(r,"lowN") <= force <= number(r,"highN"), key+" drag outside steady range")
        value = force/normal
    else:
        empty(r, ("speedMmS","dragN","lowN","highN"))
        angle = number(r, "angleDeg")
        require(angle < 90, key+" invalid onset angle")
        value = math.tan(math.radians(angle))
        if method == "groove-onset":
            groove = number(r,"grooveDeg",True)
            require(groove < 90, key+" invalid groove angle")
            value *= math.cos(math.radians(groove))
        else:
            empty(r, ("grooveDeg",))
    require(math.isfinite(value), key+" invalid coefficient")
    return value


def series(readings, sources):
    splits, swatches, groups, seen, roles = {}, {}, defaultdict(list), set(), {}
    for key, r in readings.items():
        filled(r, IDENTITY+["source","criterion"])
        require(r["source"] in sources and sources[r["source"]]["kind"] in ("physical","synthetic"),
                key+" requires a measurement source")
        require(r["split"] in ("train","holdout") and r["role"] in ("reference","proxy","target"),
                key+" bad split or purpose")
        require((r["split"]=="train") == (r["role"]=="reference"), key+" purpose incompatible with split")
        require(splits.setdefault(r["material"],r["split"]) == r["split"], key+" material crosses split")
        require(swatches.setdefault(r["swatch"],r["material"]) == r["material"], key+" relabeled swatch")
        v = coefficient(r)
        # A pair used as a proxy input must not also be a holdout target.
        block = tuple(r[s] for s in ["material","opponent"])
        group = tuple(r[s] for s in ["source"]+IDENTITY+["method","normalN","speedMmS","grooveDeg","criterion"])
        index = group+(int(r["repeat"]),)
        require(index not in seen, key+" duplicate repeat")
        seen.add(index)
        groups[group].append((r,v))
        require(roles.setdefault(block,r["role"]) == r["role"], key+" target reused as input")
    result = []
    for group in groups.values():
        first = group[0][0]
        values = [v for _,v in group if v is not None]
        resolved = "unknown" not in (first["face"],first["opposingFace"],first["direction"],first["opposingDirection"])
        result.append(dict(readings=[r["id"] for r,v in group], method=first["method"], split=first["split"],
                           role=first["role"], count=len(values), missing=len(group)-len(values),
                           resolved=resolved, mean=statistics.mean(values) if values and resolved else None,
                           sd=statistics.stdev(values) if len(values)>1 and resolved else None,
                           minimum=min(values,default=None), maximum=max(values,default=None)))
    return result


def operation(r):
    mode = r["operation"]
    require(mode in ("inherit","clear","override","unknown"), r["id"]+" invalid operation")
    if mode == "override":
        return number(r, "value")
    empty(r, ["value"])
    return None


def resolve(mapping, cloth, collider, inherited):
    """Read-only mapping for an explicitly identified object pair in one scene."""
    key = (cloth,collider)
    if key not in mapping:
        return "unknown", None
    item = mapping[key]
    mode, value = item["operation"], operation(item)
    if mode in ("inherit","clear"):
        require(math.isfinite(inherited) and inherited >= 0., "Invalid collider fallback")
        value = inherited
    return mode, value


def validate_bindings(bindings, sources, readings):
    pairs = set()
    rows = []
    for key, r in bindings.items():
        filled(r, ["source","scene","clothId","colliderId","scope"])
        require(r["source"] in sources, key+" unknown source")
        pair = (r["scene"],r["clothId"],r["colliderId"])
        require(pair not in pairs, key+" duplicate scene pair")
        pairs.add(pair)
        value = operation(r)
        require(sources[r["source"]]["kind"] != "method", key+" a protocol cannot supply a binding")
        ids = r["readings"].split("|") if r["readings"] else []
        if ids:
            require(len(ids) == len(set(ids)) and all(a in readings for a in ids), key+" unknown or duplicate reading")
            require(r["operation"]=="override", key+" only explicit fits can cite readings")
            filled(r, ["model","fitAction","errorUnit"])
            number(r,"error")
            common = None
            repeats = defaultdict(int)
            for a in ids:
                x = readings[a]
                require(x["split"]=="train" and not x["missing"], key+" unavailable fit reading")
                require("unknown" not in (x["direction"],x["opposingDirection"],x["face"],x["opposingFace"]),
                        key+" unresolved face or direction")
                require(sources[x["source"]]["kind"] == sources[r["source"]]["kind"],
                        key+" cannot relabel synthetic readings")
                group = tuple(x[t] for t in IDENTITY)
                if common is None:
                    common = group
                require(common==group, key+" mixed pairs, directions or conditions")
                repeats[tuple(x[t] for t in ("source","method","normalN","speedMmS","grooveDeg","criterion"))] += 1
            require(min(repeats.values()) >= 2, key+" need repeated readings for each fit condition")
        else:
            require(value is None or sources[r["source"]]["kind"]=="simulation",
                    key+" an unmeasured override must be identified as simulation")
            empty(r, ["fitAction","error","errorUnit"])
        if value is not None:
            filled(r, ["model"])
            for k in ("frictionMmS","newtonMmS","stepS"):
                number(r,k,True)
        else:
            empty(r, ["model","frictionMmS","newtonMmS","stepS"])
        rows.append(dict(id=key, operation=r["operation"], value=value, fitInputs=len(ids)))
    return rows


def check(folder, allow_synthetic=False):
    tables = {name:read(folder,name) for name in TABLES}
    sources = tables["sources"]
    for r in sources.values():
        filled(r, SOURCES)
        require(r["kind"] in ("physical","simulation","method","synthetic"), r["id"]+" invalid source")
        require(r["kind"]!="synthetic" or allow_synthetic, "Synthetic records require explicit test mode")
    results = series(tables["readings"], sources)
    pairs = validate_bindings(tables["bindings"], sources, tables["readings"])
    return dict(sources=len(sources), series=results, bindings=pairs,
                physicalReadings=sum(sources[r["source"]]["kind"]=="physical" and not r["missing"]
                                     for r in tables["readings"].values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("template","check"))
    cli.add_argument("folder", type=Path)
    cli.add_argument("--allow-synthetic", action="store_true")
    options = cli.parse_args()
    if options.action == "template":
        template(options.folder)
    else:
        print(json.dumps(check(options.folder,options.allow_synthetic), indent=2, allow_nan=False))
