"""Admit only measured, stable takes with unchanged physical settings and approved paths."""
import json
import re

import numpy as np

from sleeve_catalog import HOLDOUT, SAMPLES, describe, require
from sleeve_fit import data
from sleeve_kinematics import checked, distances
from sleeve_normals import Snapshot
from sleeve_target import sha
from sleeve_training import asset
from sleeve_world import basis_errors


def read_catalog(path, stamp, bank, partial):
    library = json.loads(checked(path, stamp))
    source = json.loads(checked(asset(bank.project, bank.file), bank.key))
    training = json.loads(checked(asset(bank.project, source["catalog"]), source["catalogSha256"]))
    poses = library["poses"]
    present = set(poses) - set(SAMPLES)
    require(path.resolve().parents[2] == bank.project and path.name == "catalog.json"
            and library["version"] == training["version"] == 1 and
            library["samples"] == list(SAMPLES) and library["holdouts"] == list(HOLDOUT) and
            library["common"] == training["common"] and
            all(poses[n] == training["poses"][n] for n in SAMPLES) and
            0 < len(present) and present <= set(HOLDOUT) and
            (partial or (present == set(HOLDOUT) and library["ready"])),
            "Different physical settings, training poses or holdouts")
    for name in present:
        entry = poses[name]
        require(entry["approved"] and entry["role"] == "holdout" and
                entry["angles"] == list(HOLDOUT[name]) and entry["name"] == name,
                "Unapproved take "+name)
    if "Return90" in poses:
        for key in ("cloth", "goals", "body"):
            require(poses["Return90"]["velocities"][key]["last"] ==
                    poses["Flex90"]["velocities"][key]["last"], "Mismatched final state")
    return library


def match_take(name, ref, sample):
    require(name in HOLDOUT and sample["pose"] == ref["name"] == name and
            ref["angles"] == list(HOLDOUT[name]) and ref["role"] == "holdout" and ref["approved"] and
            sample["take"] == ref["take"] and sample["cache"] == ref["job"] and
            sample["frames"] == [ref["frame"]] and sample["segments"] == 7 and
            re.fullmatch("[0-9a-f]{32}", sample["snapshot"]) and
            all(ref["summary"][k] for k in ("allZonesAtEnd", "consecutiveWindows", "finalPass")),
            "Wrong frame, take or stability for "+name)


def admit(name, path, library, bank, samples):
    ref = library["poses"][name]
    sample = json.loads(path.read_bytes())
    match_take(name, ref, sample)
    require(path.parent == bank.project/"data"/ref["take"]/name and
            re.fullmatch(r"sample-[a-f0-9]{8}\.json", path.name), "Different take path")
    settings, original = describe(asset(bank.project, ref["windows"]))
    require(settings == library["common"] and json.loads(json.dumps(original)) == ref,
            "Changed solve, geometry checks or stability")
    entry = bank.common
    pattern, _, cached, rest, body, faces, _, _ = data(path.parents[1], name)
    actual = Snapshot(path, pattern)
    meta = actual.meta
    source, low = meta["source"], meta["receiver"]
    require(meta["frames"] == sample["frames"] and meta["id"] == sample["snapshot"] and
            meta["layoutSha256"] == entry["layout"] and meta["fps"] == entry["fps"] and
            meta["units"] == "m" and meta["space"] == "world" and meta["byteOrder"] == "little" and
            meta["texture"] == entry["texture"] and actual.n == 7 and
            source["topologyHash"] == entry["sourceTopology"] and
            source["jobId"] == ref["job"] and source["inputHash"] == ref["inputHash"] and
            source["outputHash"] == ref["outputHash"] and low["topologyHash"] == entry["receiverTopology"]
            and low["kind"] == "mesh" and low["uvSet"] == entry["uv"], "Changed snapshot identity")
    high, _, skin, *_ = actual.at(ref["frame"])
    expected, _, target = bank.rig.at(HOLDOUT[name])
    deviations = dict(cache=float(distances(high, cached).max()),
                      rest=float(distances(rest, actual.high).max()),
                      low=float(distances(skin, expected).max()),
                      body=float(distances(body, target).max()))
    require(max(deviations.values()) < .001 and np.array_equal(faces, bank.rig.body.faces),
            "Different source or visible body")
    audit = dict(sample=path.relative_to(bank.project).as_posix(), sampleSha256=sha(path.read_bytes()),
                 snapshot=sample["snapshot"], snapshotSha256=sample["sha256"],
                 job=ref["job"], frame=ref["frame"], windows=ref["windows"], errorMm=deviations,
                 basis=basis_errors(actual, samples[1]))
    return actual, audit
