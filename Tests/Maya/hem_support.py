"""Local support after a physical lift and an independent display edit on the held hem."""
import math
import struct
from statistics import median

from maya import cmds
from maya.api import OpenMaya as om

from fixture import run
import hem_rig
from hem_metrics import Shot, xyz
from single_run import capture, mount


def distance(rig, point):
    return min(math.sqrt(sum((x-y)**2 for x,y in zip(point,rig["points"][i]))) for i in rig["hem"])


def bind_support(rig):
    cmds.currentTime(80)
    area = [i for i,p in enumerate(rig["points"]) if 2.25 <= distance(rig, p) <= 6.5]
    cmds.select([rig["shape"]+".vtx[{}]".format(i) for i in area])
    node = cmds.pyrCreateConstraint(kind="attach", cloth=rig["cloth"])
    cmds.pyrPickTarget(constraint=node, target="Pelvis")
    hem_rig.animate(node, "strength", [(0,0),(80,0),(84,1),(120,1)], True)
    assert cmds.getAttr(node+".bindFrame") == 80
    return node, area


def move():
    for key, value in [("translateY",3), ("rotateY",10)]:
        initial = cmds.getAttr("Pelvis."+key, time=80)
        hem_rig.animate("Pelvis", key, [(0,initial),(85,initial),(110,initial+value),(120,initial+value)])


def local(shot, t, v, inverse):
    return om.MPoint(*(100*x for x in shot.point(t,v)))*inverse


def measure(base, held, area, node):
    uid, = cmds.ls(node, uuid=True)
    inv = [om.MMatrix(cmds.getAttr("Pelvis.worldMatrix[0]",time=t)).inverse() for t in range(121)]
    start = {v:local(base,80,v,inv[80]) for v in area}
    drops, errors = [], []
    for t in range(80,121):
        dy = []
        for v in area:
            index = t*held.substeps*len(held.ids)+held.offsets[uid,v]
            target = om.MPoint(*(x*100 for x in xyz(held.targets,index)))*inv[t]
            errors.append(10*(target-start[v]).length())
            dy.append(10*(start[v].y-local(held,t,v,inv[t]).y))
        if t >= 90:
            drops.append(median(dy))
    print("Support vertices, maximum median slip and target error in mm", len(area), max(drops), max(errors))
    assert max(errors) < .01 and max(map(abs,drops)) < 5


def fingerprint(cloth):
    cmds.pyrCapture(physics=True, compare=True, cloth=cloth)
    try:
        while cmds.pyrCapture(sample=True) < 121:
            pass
        return cmds.pyrCapture(finish=True)
    except Exception:
        cmds.pyrCapture(abort=True)
        raise


def preview(rig, held):
    from pyrrha_physics import shape_hold, sequence
    from pyrrha_sequence import Sequence
    cmds.currentTime(110)
    shape = rig["shape"]
    before = fingerprint(rig["cloth"])
    guide = shape_hold.sculpt(shape, "Pelvis")
    cmds.move(0, 0, .08, guide+".vtx[{}]".format(rig["hem"][0]), relative=True)
    mask = [float(distance(rig,p)<3.) for p in rig["points"]]
    node = shape_hold.create(shape,guide,"Pelvis",110,90,102,mask,"delta")
    assert before == fingerprint(rig["cloth"]) == held.doc["inputHash"]
    report = shape_hold.review(node,0,120,["Body","Palm"],1.)
    failures = list(shape_hold.problems(report))
    print("Pose review", failures[:5], report["seconds"], "s", flush=True)
    assert not failures
    assert shape_hold.approve(node,report) == 121
    sample = Sequence(sequence.export(node,start=88,end=120,include_bind_pose=True))
    assert sample.info["source"]["inputHash"] == before
    for t in sample.frames:
        original = [coord for v in range(held.n) for coord in held.point(t,v)]
        current = sample.frame(t).world()
        delta = [1000*math.sqrt(sum((original[i+j]-current[i+j])**2 for j in range(3)))
                 for i in range(0,len(current),3)]
        assert max(d for d,w in zip(delta,mask) if not w) < .01
        if t <= 90:
            assert max(delta) < .01
        if t >= 102:
            assert abs(delta[rig["hem"][0]]-.8)<.01
    return sample


def indentation(shot, t, center, ring):
    # Fit a plane to the neighboring vertices. Inverse-free power iteration
    # on trace(C) I - C gives the smallest covariance axis. This fixture's
    # outward normal stays in the positive Z hemisphere.
    def mean(vertices):
        return sum((om.MVector(shot.point(t,i)) for i in vertices), om.MVector())/len(vertices)
    origin = mean(ring)
    distances = [om.MVector(shot.point(t,i))-origin for i in ring]
    trace = sum(d*d for d in distances)
    normal = om.MVector(0,0,1)
    for _ in range(64):
        projected = sum((d*(d*normal) for d in distances), om.MVector())
        normal = (normal*trace-projected).normal()
    assert normal.z > 0 and abs(normal.length()-1.) < 1.e-6
    return 1000*((mean(center)-origin)*normal)


def matched_drape(cloth, held, constraints):
    # Keep the final rig, including the animated pelvis. The initial drape
    # used to bind the grabs has different motion after frame 85.
    plugs = {node+".muteStrength":cmds.getAttr(node+".muteStrength") for node in constraints}
    try:
        for plug in plugs:
            cmds.setAttr(plug, True)
        directory, _ = capture(cloth)
    finally:
        for plug, value in plugs.items():
            cmds.setAttr(plug, value)
    assert fingerprint(cloth) == held.doc["inputHash"]
    natural = Shot(directory)
    assert natural.p == held.p
    files = {p.name for p in (held.path/"input").iterdir()}
    assert files == {p.name for p in (natural.path/"input").iterdir()}
    for name in files - {"strengths.bin"}:
        assert (held.path/"input"/name).read_bytes() == (natural.path/"input"/name).read_bytes(), name
    channels = natural.p["drives"]
    expected = [float(c["kind"] == "follow") for c in channels]
    assert sum(expected) == 1 and len(channels) == len(constraints)+1
    values = [x for x, in struct.iter_unpack("<f", natural.read("strengths"))]
    assert values == expected*(natural.steps+1)
    assert held.read("strengths") != natural.read("strengths")
    return natural


def composite(rig, grabs, source):
    from pyrrha_physics import grip, display_scan
    cloth = rig["cloth"]
    node, area = bind_support(rig)
    ring = [i for i in area if distance(rig, rig["points"][i]) <= 3.6]
    assert not set(area).intersection(rig["hem"]) and len(ring)==11
    move()
    grip.change_curve(node, [80,84,120,120], .1, through_end=True, replace=True)
    cmds.select([rig["shape"]+".vtx[{}]".format(i) for i in area])
    support = cmds.pyrCreateConstraint(kind="hold", cloth=cloth)
    cmds.pyrPickTarget(constraint=support, target="Pelvis")
    grip.change_curve(support, [80,84,120,120], 1., through_end=True)
    matrix = lambda t: om.MMatrix(cmds.getAttr("Pelvis.worldMatrix[0]", time=t)).inverse()
    start = {v:local(source,80,v,matrix(80)) for v in area}
    def offsets(shot):
        peak, sides = [], []
        for t in range(90,121):
            inverse = matrix(t)
            delta = [start[v]-local(shot,t,v,inverse) for v in area]
            peak.append(median(10*d.y for d in delta))
            sides.extend(10*math.hypot(d.x,d.z) for d in delta)
        return max(peak), median(sides)
    cmds.setAttr(support+".muteStrength", True)
    weak, _ = capture(cloth)
    cmds.setAttr(support+".muteStrength", False)
    strong, _ = capture(cloth)
    held = Shot(strong)
    before, _ = offsets(Shot(weak))
    after, lateral = offsets(held)
    print("Weak Attach, with Hold and median lateral drift in mm", before, after, lateral)
    assert before > 5 and abs(after) < 2 and 4 < lateral < 15
    measure(source, held, area, support)
    natural = matched_drape(cloth, held, (*grabs, node, support))

    def dent(t):
        return indentation(held,t,rig["hem"],ring)-indentation(natural,t,rig["hem"],ring)

    initial = abs(dent(80))
    remaining, frame = max((abs(dent(t)),t) for t in range(90,121))
    print("Center dent in mm at 80 and worst after release, peak frame", initial, remaining, frame)
    assert initial > 2 and remaining < .5*initial
    mount(strong,cloth)
    report = display_scan.scan(rig["shape"],0,120,["Body","Palm"],self_check=True,gap_mm=1.)
    assert len(report["rows"]) == 121
    for row in report["rows"]:
        state = row["stages"]["final"]
        assert state["selfPairs"] == state["nearest"]["near"] == state["nearest"]["touching"] == 0


def test(project):
    rig = hem_rig.build(segments=2)
    cloth = rig["cloth"]
    natural, _ = capture(cloth)
    mount(natural,cloth)
    grabs = hem_rig.bind(rig)
    lift, _ = capture(cloth)
    mount(lift,cloth)
    source = Shot(lift)
    branch = (project/"beforeSupport.mb").as_posix()
    cmds.file(rename=branch)
    cmds.file(save=True, type="mayaBinary", force=True)
    assert all(100*(source.point(80,v)[1]-source.point(120,v)[1])>12 for v in rig["hem"])
    node, area = bind_support(rig)
    for moving in (False,True):
        if moving:
            move()
        path, _ = capture(cloth)
        held = Shot(path)
        measure(source,held,area,node)
    mount(path,cloth)
    sample = preview(rig,held)
    print("Held hem with reviewed local offset", sample.root)
    cmds.file(branch, open=True, force=True, executeScriptNodes=False)
    cmds.playbackOptions(min=0,max=120)
    composite(rig, grabs, source)


if __name__ == "__main__":
    run(test)
