"""Two triangular sheets, a rounded probe and an independent opening target. Units in mm."""
import json
import math
from pathlib import Path
import subprocess
from time import perf_counter

from maya import cmds as c
from maya.api import OpenMaya as om


class BandProfile:
    """Symmetric height profile in millimetres, flat on the central brush."""

    def __init__(self, height_mm=4., waves=3):
        if not math.isfinite(height_mm) or height_mm < 0 or not isinstance(waves, int) or waves < 1:
            raise ValueError("Invalid band profile")
        self.height_mm = height_mm
        self.waves = waves

    def rise(self, x):
        return self.height_mm*math.sin(self.waves*math.pi*max(0, abs(x)-16)/64)**2

    def length(self):
        return sum(math.hypot(4., self.rise(x+4)-self.rise(x)) for x in range(-80, 80, 4))


def surface(name, rows, origin_mm, opening_mm=0, slack=False):
    profile = BandProfile() if slack is True else slack
    pts, indices = [], []
    for col in range(41):
        for j in range(rows):
            x, y = 4*col-80, 4*j
            weight = max(0,1-(x/28)**2)**2 * max(0,1-max(0,y-12)/30)**2
            extra = profile.rise(x) if profile else 0.
            pts.append((x/10,(y+origin_mm[0])/10,(origin_mm[1]+opening_mm*weight+extra)/10))
            if col and j:
                d = len(pts)-1
                a = d-rows-1
                indices.extend([a,d-1,d,a,d,a+1])
    shape = om.MFnMesh().create(om.MPointArray(pts), [3]*(len(indices)//3), indices)
    obj = c.rename(om.MFnDagNode(shape).fullPathName(),name)
    c.sets(obj,e=True,forceElement="initialShadingGroup")
    return obj

def animate(attribute, frames, values):
    # Preserve the reference swatch's eased departure from a hold, independently
    # of the different tangent defaults of mayapy and the interactive editor.
    for f, v in zip(frames, values):
        c.setKeyframe(attribute, time=f, value=v)
    c.keyTangent(attribute, edit=True, lock=False)
    c.keyTangent(attribute, edit=True, inTangentType="linear", outTangentType="linear")
    for i in range(1, len(values)-1):
        if values[i-1] == values[i] and values[i] != values[i+1]:
            c.keyTangent(attribute, edit=True, time=(frames[i],frames[i]), outTangentType="flat")

def build(segments=(16, 12), slack=False):
    from pyrrha_physics import scene
    c.file(new=True,force=True)
    c.currentUnit(linear='cm',time='film')
    c.playbackOptions(min=0,max=52,ast=0,aet=52)
    c.currentTime(0)
    surface("Band",10,(-12,2),slack=slack)
    surface("Outer",31,(0,9.5))
    surface("LipGoal",31,(0,9.5))
    surface("LipOpen",31,(0,9.5),5)
    blend = c.blendShape('LipOpen','LipGoal',origin='local')[0]
    animate(blend+'.weight[0]',[0,7,10,16,30,36,42,52],[0,0,.3,1,1,.25,0,0])
    c.hide('LipGoal','LipOpen')
    c.polyCube(name='Wall',w=20,h=22,d=1,ch=False)
    c.setAttr("Wall.translate",0,4,-.5,type="double3")
    c.polySphere(name="Tip",r=.5,sx=segments[0],sy=segments[1],ch=False)
    c.setAttr("Tip.scale",1.2,2.2,1,type='double3')
    c.makeIdentity('Tip',apply=True,scale=True)
    for b in ('Tip','Wall'):
        c.polyTriangulate(b,ch=False)
    t=[0,10,18,24,30,36,42,52]
    animate("Tip.ty",t,[-2.8,-1.35,.75,.75,-.25,-1.35,-1.65,-2.8])
    animate("Tip.tz",t,[.82,.82,.82,.82,.82,1.02,2,3])
    c.currentTime(0)
    nodes=[]
    for name,pins in [('Band',list(range(10))+list(range(400,410))),('Outer',[i*31+30 for i in range(41)])]:
        c.select(name)
        node = c.pyrCreateCloth()
        nodes.append(node)
        c.setAttr(node+'.thicknessMm',1.)
        c.setAttr(node+'.selfContact',True)
        shape, = c.listRelatives(name,shapes=True,noIntermediate=True,fullPath=True)
        c.select([shape+'.vtx[%s]'%i for i in pins])
        assert c.pyrBindRest(cloth=node)==len(pins)
    solver, = c.ls(type='pyrSolver')
    for b in ('Wall','Tip'):
        c.select(b)
        collider = c.pyrCreateCollider()
        c.setAttr(collider+'.radiusMm',.5)
    result, = c.listConnections(scene.cache_for(nodes[1])+'.resultShape',source=True,destination=False,shapes=True)
    c.select([result+'.vtx[%s]'%(31*i+j) for i in range(14,27) for j in range(10)])
    goal = c.pyrCreateConstraint(kind='goal')
    c.pyrPickTarget(constraint=goal,target='LipGoal')
    count=sum(c.polyEvaluate(s,triangle=True) for s in c.ls(type='mesh',long=True,allPaths=True))
    assert count < 100000
    c.setAttr(collider+'.selfContact',False)
    c.setAttr(solver+'.substeps',4)
    return nodes,solver,collider,goal,blend


def opening(blend, begin=13, hold=35, fall=38):
    plug = blend + ".weight[0]"
    c.cutKey(plug, clear=True)
    animate(plug, [0, 7, 10, begin, hold, fall, 42, 52], [0, 0, .3, 1, 1, .25, 0, 0])


def uid(node):
    return c.ls(node, uuid=True)[0]


def settings(nodes, tip, first=0, last=52):
    sub = c.getAttr(c.ls(type="pyrSolver")[0]+".substeps")
    return dict(inner=uid(nodes[0]), collider=uid(tip), first=first*sub, last=last*sub,
                originMm=[0, 7.5, 8], normal=[0, 0, 1], entry=[0, 1, 0], halfSpanMm=50, edgeVertex=620)


def execute(path, record_substeps=False):
    from pyrrha_physics import runtime
    worker, qt = runtime.environment()
    env = {k:qt.value(k) for k in qt.keys()}
    args = [str(worker), "layers", "--job", str(path)]
    if record_substeps:
        args.append("--record-substeps")
    with (path.parent/"engine.log").open("xb") as stream:
        code = subprocess.call(args, cwd=str(worker.parent), env=env,
                               stdout=stream, stderr=subprocess.STDOUT, timeout=360,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    status = path.parent / "status.json"
    if not status.exists():
        raise AssertionError((code, (path.parent/"engine.log").read_bytes()[-1200:]))
    return code, json.loads(status.read_bytes())


def solve(nodes, probe=None, failed=False, record_substeps=False):
    from pyrrha_physics import layer_capture
    start = perf_counter()
    capture = layer_capture.Capture(*nodes, compare=False, probe=probe)
    capture.begin()
    try:
        while not capture.advance():
            pass
        path = capture.submit()
    except Exception:
        capture.abort()
        raise
    launch = perf_counter()
    code, status = execute(path, record_substeps)
    seconds = perf_counter()-launch
    capture.stats = dict(group=capture.directory.name, jobs=capture.jobs, code=code,
                         captureSeconds=launch-start, workerSeconds=seconds, status=status)
    if failed:
        assert code and not (path.parent/"complete.json").exists()
    else:
        assert not code, (status, (path.parent/"engine.log").read_bytes()[-1200:])
        capture.finish()
    return capture
