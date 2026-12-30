"""Two sequential grips, release in material coordinates and three display correspondences."""
import json
import math
from array import array
import sys

from maya import cmds
from fixture import run

import ribbon_rig
from single_run import capture, mount



def pull(name, row, radial, tangent, start, middle, end):
    target = cmds.createNode("transform",name=name)
    theta = math.tau*row/64
    for attr,a,b in [("tx",math.sin(theta),math.cos(theta)),("tz",math.cos(theta),-math.sin(theta))]:
        plug = target+"."+attr
        for t,v in [(0,0.),(start,0.),(middle,radial*a),(end,radial*a+tangent*b)]:
            cmds.setKeyframe(plug,time=t,value=v)
        cmds.keyTangent(plug,edit=True,lock=False)
        cmds.keyTangent(plug,edit=True,inTangentType="linear",outTangentType="linear")
    return target


def anchors(strip,samples):
    n = len(strip.rows)-1
    result = []
    for t,v in samples:
        i = min(n-1,int(n*t))
        u = t*n-i
        s = strip.arc[i]*(1-u)+strip.arc[i+1]*u
        result.append(strip.support(s,v))
    return result


def displays(r,strip):
    n = r["count"]
    display = r["display"]
    exact = anchors(strip,r["samples"])
    source = [int((i//12+.5)*2.25/n) for i in range(n*12)]
    target = [int(t*2.25) for t,_ in r["samples"]]
    copies = [display,cmds.duplicate(display,name="Nearest")[0],cmds.duplicate(display,name="ByTurn")[0]]
    methods = [dict(materialPoint=exact),{},dict(sourceRegion=source,targetRegion=target)]
    outputs = {}
    for mode,model,options in zip(("material","nearest","region"),copies,methods):
        cmds.select(model)
        issues = cmds.pyrBindWrap(cloth=r["cloth"],checkOnly=True,**options)
        assert not issues,(mode,issues[:3])
        node = cmds.pyrBindWrap(cloth=r["cloth"],**options)
        if mode!="material":
            cmds.setAttr(model+".visibility",False)
        outputs[mode] = node
    assert sum(cmds.polyEvaluate(n,triangle=True) for n in cmds.ls(type="mesh",long=True,allPaths=True))<100000
    return outputs


def set_up(n,reference,*,refine=None,cover_trim=False):
    from pyrrha_physics import ribbon as band
    r = ribbon_rig.build(n,refine=refine,cover_trim=cover_trim)
    z = band.Strip(r["cloth"],list(range(7)))
    support = cmds.createNode("transform",name="Carrier")
    a,b,c,d,e = [reference[i] for i in (80,88,128,132,136)]
    intervals = (band.schedule(0.,a)+band.schedule(a,b,release=(67,67,5))
                 +band.schedule(b,c,5,(52,64,5))
                 +band.schedule(c,d,release=(34,34,10))+band.schedule(d,e,release=(26,26,10))
                 +band.schedule(e,1.,release=(12,12,4)))
    channels = band.apply(band.preview(z,support,intervals))
    assert len(channels)==10
    tip = pull("OuterGrip",144,1.5,2.,14,20,26)
    outer = band.schedule(e,1.,pickup=(12,16),release=(26,26,14))
    first, = band.apply(band.preview(z,tip,outer,"grab",approach=(35,1)))
    if refine or cover_trim:
        # The refinement experiment measures the same material binding.
        # The original correspondence comparison assumes uniform cells.
        cmds.select(r["display"])
        node = cmds.pyrBindWrap(cloth=r["cloth"],materialPoint=anchors(z,r["samples"]))
        outputs = {"material":node}
    else:
        outputs = displays(r,z)
    return r,z,channels,first,outputs


def pick(strip,reference):
    from pyrrha_physics import ribbon as band
    cmds.currentTime(48)
    tip = pull("SecondGrip",84,1.,0.,52,60,72)
    schedule = band.schedule(reference[80],reference[88],pickup=(48,52),release=(72,72,6))
    plan = band.preview(strip,tip,schedule,"grab",approach=(35,1))
    assert not plan["exposure"]["hits"],plan["exposure"]["hits"][:3]
    assert len(plan["overlap"])==plan["points"]
    node, = band.apply(plan)
    return node


def binary(path,code="f"):
    values = array(code)
    values.frombytes(path.read_bytes())
    return values


def compare_control(base,later,second):
    assert sorted(p.name for p in (base/"input").iterdir()
                  if p.read_bytes()!=(later/"input"/p.name).read_bytes())==["strengths.bin"]
    meta = json.loads((base/"job.json").read_bytes())
    drives = meta["physics"]["drives"]
    assert drives==json.loads((later/"job.json").read_bytes())["physics"]["drives"]
    a,b = [binary(p/"input/strengths.bin") for p in (base,later)]
    index, = [i for i,d in enumerate(drives) if d["id"]==cmds.ls(second,uuid=True)[0]]
    changes = [divmod(i,len(drives)) for i,(x,y) in enumerate(zip(a,b)) if x!=y]
    assert changes[0][0]==289 and all(j==index for i,j in changes)


def take(n,reference):
    from pyrrha_physics import fidelity, grip, ribbon as band, scene, sequence
    r,strip,channels,first,outputs = set_up(n,reference)
    cloth = r["cloth"]
    path,_ = capture(cloth)
    mount(path,cloth)
    second = pick(strip,reference)
    center = 7*round(84*n/144)+3
    if n==144:
        opposed,_ = capture(cloth)
        mount(opposed,cloth)
        conflict = grip.inspect(second,center,60,60,cached=True)[1]["rows"][0]
        assert conflict["combined"]["channels"]==2 and conflict["combined"]["influence"]==2
        assert sum((x-y)**2 for x,y in zip(conflict["combined"]["targetMm"],conflict["targetMm"]))>16.
    band.retime(channels[1],48,52)
    base,_ = capture(cloth)
    mount(base,cloth)
    peak = grip.inspect(second,center,60,60,cached=True)[1]["rows"][0]
    assert peak["combined"]["channels"]==1 and peak["combined"]["targetMm"]==peak["targetMm"]
    assert math.sqrt(sum(d*d for d in peak["deltaMm"]))<3.
    points = binary(base/"output/positions.bin")
    size = strip.meta["vertices"]*3
    assert len(points)==97*size
    peak_drift = max(abs(x-y)*1000 for t in range(1,13) for x,y in zip(points[:size],points[t*size:(t+1)*size]))
    assert peak_drift<.1
    for mode,node in outputs.items():
        export = sequence.export(node,allow_unchecked=True,include_bind_pose=True)
        if mode=="material":
            receipt = fidelity.readback(export,frames=(0,96))
            assert receipt["passed"] and receipt["points"]==481474
    band.retime(second,72,84)
    later,_ = capture(cloth)
    compare_control(base,later,second)
    band.retime(second,72,78)
    cmds.currentTime(0)
    band.retime(channels[0],72,80)
    cmds.setAttr(scene.cache_for(cloth)+".enabled",False)
    assert cmds.pyrBindRest(cloth=cloth,noFixed=True)==0
    strip = band.Strip(cloth,list(range(7)))
    band.apply(band.preview(strip,"Carrier",band.schedule(0.,strip.arc[1],release=(72,72,8))))
    free,_ = capture(cloth)
    meta = json.loads((free/"job.json").read_bytes())
    assert not meta["physics"]["fixedWorldVertices"]
    strengths = binary(free/"input/strengths.bin")
    assert max(strengths[320*len(meta["physics"]["drives"]):])==0
    released = binary(free/"output/positions.bin")
    assert released[-11]<points[-11]-.5


def test(project):
    from pyrrha_physics.ribbon import Strip
    initial = ribbon_rig.build(144,display=False)
    reference = Strip(initial["cloth"],list(range(7))).arc
    for n in ([72,144,288] if "--all" in sys.argv else [144]):
        take(n,reference)


if __name__=="__main__":
    run(test)
