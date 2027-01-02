"""Serial Maya build and binding costs. Use a fresh private test project."""
import csv
import hashlib
import json
from time import perf_counter

from maya import cmds, standalone
import liner_density as ld


def measure(base, round_id, position, kind, reference):
    cmds.file(new=True, force=True)
    t0 = perf_counter()
    selected, info = ld.regions(base, record=False)
    t1 = perf_counter()
    assert selected == reference
    start = perf_counter()
    rig = ld.build(segments=4, minimum_mm=1.15, selected_faces=selected[kind])
    built = perf_counter()
    summary = ld.gd.check_mesh(rig, base, info["boundary"])
    if kind in ("A", "B", "C"):
        assert summary["splits"]["split"] == info["budget"] and not summary["splits"]["removed"]
    cloth = rig["cloth"]
    rest, event = ld.gd.capture(cloth)
    td = perf_counter()
    ld.gd.mount(rest, cloth)
    mounted = perf_counter()
    left, right = ld.bind_brush(rig, 85)
    ready = perf_counter()
    counts = []
    signature = hashlib.sha256()
    for node in (left,right):
        w = cmds.getAttr(node+".weights")
        assert len(w) == summary["vertices"] and all(0. <= v <= 1. for v in w)
        counts.append(sum(v > 0. for v in w))
        signature.update(json.dumps(w, allow_nan=False).encode("ascii"))
    result = json.loads((rest/"result.json").read_bytes())
    assert result["vertexCount"] == summary["vertices"]
    return dict(round=round_id, position=position, case=kind, vertices=summary["vertices"],
                minimumMm=summary["minimumMm"], added=summary["splits"]["split"],
                leftPoints=counts[0], rightPoints=counts[1], brushHash=signature.hexdigest(),
                topologyHash=result["topologyHash"], restJob=rest.name, restInputHash=result["inputHash"],
                selectionMs=(t1-t0)*1000, buildMs=(built-start)*1000,
                captureMs=event["captureSeconds"]*1000, restWorkerProcessS=event["workerSeconds"],
                mountMs=(mounted-td)*1000, bindMs=(ready-mounted)*1000)


def study():
    import pyrrha_physics as pp
    pp.load_plugin()
    ld.fixture.maya_directory(ld.ROOT)
    base = ld.build(segments=2)
    selected, _ = ld.regions(base)
    assert not (ld.OUT/"brush.json").exists()
    seen = {}
    writer = None
    with (ld.OUT/"timing.csv").open("x", newline="", encoding="utf-8-sig") as f:
        for r in range(7):
            for pos, j in enumerate([0,1,5,2,4,3] if r else range(6)):
                kind = ld.BASE_ORDER[(j+max(0,r-1)) % 6]
                item = measure(base, r, pos, kind, selected)
                check = (item["vertices"],item["brushHash"],item["topologyHash"])
                assert seen.setdefault(kind,check) == check
                if writer is None:
                    writer = csv.DictWriter(f,list(item))
                    writer.writeheader()
                writer.writerow(item)
                f.flush()
                print("Measured",r,kind,item["buildMs"],item["bindMs"],flush=True)


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        study()
    finally:
        standalone.uninitialize()
