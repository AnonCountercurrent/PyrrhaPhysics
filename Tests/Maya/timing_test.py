"""Check performance evidence independently from saved positions and frame indices."""
import csv
import json
import math

from pyrrha_physics import scene, timing


def verify(path, doc, joint=None, host=False):
    data, maya = timing.read(path, doc, joint)
    if host:
        assert maya["process"] > 0 and maya["capture"] > 0 and maya["total"] > maya["process"]
        assert ("verify" in maya) == bool(joint)
    else:
        assert maya is None
    folder = joint.group if joint else path.parent
    stats = folder/"simulation" if joint else folder
    with (stats/"steps.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    start = doc["startFrame"]
    sub = data["substeps"]
    assert len(rows) == (data["frames"]-1)*sub
    assert all(int(row["step"]) == i for i, row in enumerate(rows, 1))
    assert sum(int(row["linear_iterations"]) for row in rows) == data["linearIterations"]
    counts = [int(row["iterations"]) for row in rows]
    assert sum(counts) == data["newton"]
    assert max(counts) == data["peakNewtonIterations"]
    assert counts.index(max(counts))+1 == data["peakNewtonStep"]
    solver = doc["physics"]["solver"]
    assert data["velocityTolerance"] == solver["velocityTolerance"]
    limit = 320 if solver["velocityTolerance"] == .00025 or "newtonLimit" in solver else 100
    assert limit == data["maximumIterations"]
    assert sum(int(row["line_search_trials"]) for row in rows) == data["lineSearchTrials"]
    assert max(int(row["active_channels"]) for row in rows) == data["peakActiveChannels"]
    values = [float(row["seconds"]) for row in rows]
    frame = [sum(values[i:i+sub]) for i in range(0, len(values), sub)]
    rank = .95 * (len(frame)-1)
    lo, hi = math.floor(rank), math.ceil(rank)
    line = sorted(frame)
    p95 = line[lo]+(line[hi]-line[lo])*(rank-lo)
    for name, value in [("advance", sum(values)), ("stepPeak", max(values)), ("framePeak", max(frame)),
                        ("frameP95", p95), ("framePeak", frame[data["slowestFrame"]-start-1]),
                        ("stepPeak", values[data["slowestStep"]-1])]:
        assert math.isclose(data["seconds"][name], value, rel_tol=1.e-8, abs_tol=1.e-9)
    for field, column in [("contact","contacts_s"), ("pin","pins_s"), ("drive","drives_s"),
                          ("readback","readback_s"), ("submit","advance_s"), ("sync","sync_s"),
                          ("retrieve","retrieve_s")]:
        measured = sum(float(row[column]) for row in rows)
        assert math.isclose(data["seconds"][field], measured, rel_tol=1.e-8, abs_tol=1.e-9)
    if joint:
        assert data["seconds"]["layerDistance"] > 0 and data["layerSamples"] == len(values)+1
        assert data["overlapSteps"] == len(values)-len(frame)
    log = folder/"worker.log"
    original = log.read_bytes()
    try:
        legacy = data.copy()
        for key in ("maximumIterations","peakNewtonIterations","peakNewtonStep"):
            legacy.pop(key)
        log.write_bytes(b"timing "+json.dumps(legacy).encode()+b"\n")
        assert timing.read(path,doc,joint)[0] == legacy
        for broken in (dict(data, inputHash="f"*64), dict(data, slowestFrame=start),
                       dict(legacy,peakNewtonStep=1), dict(data,maximumIterations=0),
                       dict(data,maximumIterations=100 if limit==320 else 320),
                       dict(data,velocityTolerance=.005 if data["velocityTolerance"]==.00025 else .00025),
                       dict(data,peakNewtonIterations=limit+1),dict(data,peakNewtonStep=len(rows)+1),
                       dict(data, slowestStep=len(values)+1),
                       dict(data, seconds=dict(data["seconds"], worker=-1))):
            log.write_bytes(b"timing "+json.dumps(broken).encode()+b"\n")
            try:
                timing.read(path, doc, joint)
            except ValueError:
                continue
            raise AssertionError("Inconsistent timings accepted")
        log.write_bytes(b"old worker\n")
        assert scene.result_summary(path, doc["clothId"]) == doc
    finally:
        log.write_bytes(original)
    return data
