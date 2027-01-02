"""Equal-vertex hem refinements on a separate lining, in a fresh Maya project."""
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from time import perf_counter

from maya import cmds, standalone

import fixture
import graded
import grip_density as gd
import hem_rig as hem
import tunic_rig

ROOT = Path(os.environ["PYRRHA_TEST_PROJECT"]).resolve()
OUT = ROOT.parent
BASE_ORDER = ("coarse", "A", "B", "full", "C", "core")


def save(name, value):
    dest = OUT / (name+".json")
    text = json.dumps(value, indent=2, allow_nan=False, sort_keys=True)
    if dest.exists():
        assert json.loads(dest.read_bytes()) == json.loads(text), name
    else:
        with dest.open("x", encoding="utf8") as f:
            f.write(text)


def build(**kwargs):
    rig = hem.build(count=40, spacing=3.3, profile=tunic_rig.LINER, **kwargs)
    # Shift the entire wrist path by the change in the front hem seed at rest.
    # The wrist lift and the release curve stay unchanged.
    theta = math.pi/6
    old = (20.6*math.sin(theta), 83+.75*math.cos(2*theta)+.19*math.sin(5*theta), 14.4*math.cos(theta))
    for k, axis in enumerate("XYZ"):
        offset = rig["points"][rig["hem"][0]][k]-old[k]
        cmds.keyframe("Left_Wrist.translate"+axis, edit=True, relative=True, valueChange=offset)
    cmds.currentTime(0)
    cmds.setAttr(rig["solver"]+".extendNewtonLimit", True)
    return rig


def regions(base, record=True):
    faces = base["faces"]
    edges = [set(graded.edges(f)) for f in faces]
    links = Counter(e for group in edges for e in group)
    boundary = {e for e,n in links.items() if n == 1}
    bottom = {base["hem"][0]}
    while True:
        more = bottom.union(*(set(e) for e in boundary if not bottom.isdisjoint(e)))
        if bottom == more:
            break
        bottom = more
    assert len(bottom) == 80
    distance = [gd.radial(base, p) for p in base["points"]]
    core = gd.region(base, 6.5)
    eight = gd.region(base, 8)

    def split(selected):
        return set().union(*(edges[i] for i in selected))

    budget = len(split(eight))

    def grow(rings):
        band = bottom.copy()
        for _ in range(rings):
            band = band.union(*(set(e) for e in links if not band.isdisjoint(e)))
        selected = core.copy()
        marked = split(selected)
        candidates = [i for i,f in enumerate(faces) if not band.isdisjoint(f) and i not in selected]
        for i in sorted(candidates, key=lambda i: (sum(distance[v] for v in faces[i]), i)):
            added = marked | edges[i]
            if len(added) <= budget:
                marked = added
                selected.add(i)
            if len(marked) == budget:
                break
        assert len(marked) == budget
        return selected

    sets = dict(A=eight, B=grow(0), C=grow(2), core=core, full=None, coarse=set())
    assert len(set(tuple(sorted(sets[k])) for k in "ABC")) == 3
    if record:
        save("faces", {k: sorted(s) if s is not None else None for k,s in sets.items()})
    # check_map works in the pre-subdivision domain, before the factor of two.
    assert len(boundary)%2 == 0
    info = dict(bottom=sorted(bottom), boundary=len(boundary)//2, hem=base["hem"], budget=budget,
                opposite=base["opposite"], basePoints=base["points"], baseFaces=faces,
                coreEdges=len(split(core)), delta={k: len(split(sets[k])-split(eight)) for k in "BC"})
    if record:
        save("selection", info)
        print("Selection", info["boundary"], info["hem"], info["budget"], info["delta"], flush=True)
    return sets, info


def uid(node):
    return cmds.ls(node, uuid=True)[0]


def bind_brush(rig, release):
    edges = rig["refinement"].midpoints
    left, right = hem.bind(rig)
    original = OUT/"brush.json"
    if not original.exists():
        assert not edges
        save("brush", [cmds.getAttr(node+".weights") for node in (left,right)])
    for n,values in zip((left,right), json.loads(original.read_bytes())):
        weights = gd.expand(values,edges)
        cmds.setAttr(n+".weights", weights, type="doubleArray")
        assert cmds.getAttr(n+".weights") == weights
    if release == 90:
        cmds.keyframe(left+".strength", edit=True, relative=True, time=(80,85), timeChange=5)
    return left, right


def run_one(tag, rig, summary, release):
    cloth = rig["cloth"]
    rest, first = gd.capture(cloth, strict=False)
    if first["code"]:
        save(tag+"-rest-failure", first)
        print("Failed rest", tag, first["status"]["message"][:130], flush=True)
        return
    gd.mount(rest, cloth)
    start = perf_counter()
    left, right = bind_brush(rig, release)
    summary["bindSeconds"] = perf_counter()-start
    lifted, second = gd.capture(cloth, strict=False)
    if second["code"]:
        second["restJob"] = rest.name
        save(tag+"-lift-failure", second)
        print("Failed lift", tag, second["status"]["message"][:130], flush=True)
        return
    gd.mount(lifted, cloth)
    shot = gd.Shot(lifted)
    assert shot.substeps == 6
    for key in ("samples","triangles","colliderTriangles","motion"):
        assert (rest/"input"/(key+".bin")).read_bytes() == shot.read(key)
    names = {uid(n):name for name,n in rig["colliders"].items()}
    report = shot.summarize(uid(left), uid(right), rig["hem"][0], names)
    assert report["release"] == release
    hand = [r for r in shot.drives if r["id"] == uid(left)]
    area, = {float(r["painted_area_m2"]) for r in hand}
    hold = [r for r in hand if 60 <= float(r["frame"]) <= 80]
    h = report["hem_y_cm"]
    reach = h[60]-h[20]
    fall = h[80]-h[120]
    sample = [0, 20, 60, 80, release, 100, 120]
    worst = 0
    for t in sample:
        cmds.currentTime(t)
        visible = cmds.xform(rig["shape"]+".vtx[*]", query=True, worldSpace=True, translation=True)
        for v in rig["hem"]+rig["opposite"]:
            worst = max(worst, max(abs(q*10-p*1000) for q,p in zip(visible[3*v:3*v+3],shot.point(t,v))))
    assert worst < .001, worst
    summary.update(restJob=rest.name, restSeconds=first["workerSeconds"], liftSeconds=second["workerSeconds"],
                   grip=uid(left), motionHash=hashlib.sha256(shot.read("motion")).hexdigest(),
                   areaCm2=area*1.e4, holdRmsAreaMm=1000*max(float(r["area_rms_m"]) for r in hold),
                   riseCm=reach, fallCm=fall, visibleMm=worst, **report)
    cmds.currentTime(60)
    cmds.select(rig["shape"])
    cmds.viewFit("persp")
    cmds.currentTime(0)
    cmds.file(rename=(ROOT/"scenes"/(tag+".mb")).as_posix())
    cmds.file(save=True, type="mayaBinary", force=True)
    save(tag, summary)
    print("Verified", tag, lifted.name, reach, fall, report["hem_hold_error_mm"], area*1e4, flush=True)


def study():
    import pyrrha_physics as pp
    pp.load_plugin()
    fixture.maya_directory(ROOT)
    base = build(segments=2)
    selected, info = regions(base)
    for arg in sys.argv[1:]:
        kind, release, trial = arg.split("-")
        assert kind in BASE_ORDER and release in ("85","90") and trial in ("a","b","stiff")
        if any((OUT/(arg+ext+".json")).exists() for ext in ("", "-lift-failure", "-rest-failure")):
            continue
        start = perf_counter()
        rig = build(segments=4, minimum_mm=1.15, selected_faces=selected[kind])
        if trial == "stiff":
            cmds.setAttr(rig["material"]+".bending", 2.e-5)
        built = perf_counter()-start
        summary = gd.check_mesh(rig, base, info["boundary"])
        summary["buildSeconds"] = built
        count = summary["splits"]["split"]
        if kind in "ABC":
            assert count == info["budget"] and not summary["splits"]["removed"]
        save(kind+"-map", rig["refinement"].midpoints)
        print("Solving", arg, summary["vertices"], summary["minimumMm"], flush=True)
        run_one(arg, rig, summary, int(release))


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        study()
    finally:
        standalone.uninitialize()
