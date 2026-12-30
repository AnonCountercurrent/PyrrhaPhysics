"""Check the small set of geometry reads used by the Maya layer inspector."""
from copy import deepcopy
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace

from maya import standalone


def fail(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("Bad gap report accepted")


def sample(directory):
    def sheet(z):
        return struct.pack("<9f",-1,-1,z,1,-1,z,0,1,z)

    files = directory/"input"
    files.mkdir()
    tri = struct.pack("<3I",0,1,2)
    (files/"triangles.bin").write_bytes(struct.pack("<9I",*range(9)))
    (files/"colliderTriangles.bin").write_bytes(tri*2)
    record = directory/"contact-failure.bin"
    blob = sheet(.001)+sheet(.002)+sheet(.003)+sheet(0)*2+sheet(.0035)*2
    record.write_bytes(blob)
    source = SimpleNamespace(doc={"physics":{"selfContact":True}},record=record,directory=directory,
                             verify=lambda:None,check_record=lambda event:0)
    colliders = [dict(id=k,vertices=3,triangles=1,requiredMm=1.) for k in ("A","B")]
    report = dict(colliders=colliders,vertices=9,triangles=3,thicknessMm=1.,toleranceMm=.001,
                  jobId="a"*32,inputHash="5"*64)
    parent = dict(failure=report,recordSha256="b"*64,phase="complete",schemaVersion=1)
    hits = [dict(face=i,vertices=list(range(i*3,i*3+3)),barycentric=[.25,.25,.5],
                 distanceMm=i+1,sign=1) for i in range(3)]
    line = dict(state="measured",firstFace=0,secondFace=0,firstM=[0,0,0],secondM=[0,0,.0035],
                spanMm=3.5,requiredMm=3.996,slackMm=-.496,hits=hits,selected=[0,1,2])
    return source,parent,line


def check(directory):
    from pyrrha_physics import gap
    source,parent,line = sample(directory)
    request = gap.options(parent,0,1)
    assert request["colliderId"]=="A" and request["otherColliderId"]=="B"
    for args in ((0,0),(-1,1),(1,2),(True,0),(0,1.0)):
        fail(lambda:gap.options(parent,*args))
    data = dict(options=deepcopy(request),target=deepcopy(line),proxy=deepcopy(line),selfContact=True)
    result = dict(deepcopy(parent),gap=data)
    validate = lambda r:gap.validate(r,source,parent,request)
    validate(result)
    for k,v in (("phase","verifying"),("schemaVersion",True),("failure",{}),("recordSha256","bad")):
        fail(lambda:validate(dict(result,**{k:v})))
    for k,v in (("options",{}),("selfContact",False),("selfContact",1),("proxy",None),("target",{})):
        fail(lambda:validate(dict(result,gap=dict(data,**{k:v}))))
    for mode in gap.MODES:
        for k,v in (("spanMm",3.),("spanMm",float("nan")),("firstM",[0,0,.1]),
                    ("firstFace",1),("secondFace",False),("secondM",[0,0,float("inf")]),
                    ("selected",[1,0,2]),("selected",[]),("selected",[0,True,2]),
                    ("selected",[1,2]),("selected",[0,0,1]),("requiredMm",3.6),("slackMm",.5),
                    ("hits",line["hits"][::-1]),("hits",[]),("state","empty"),("state","unknown")):
            wrong = deepcopy(result)
            wrong["gap"][mode][k] = v
            fail(lambda:validate(wrong))
        for k,v in (("face",True),("face",2),("distanceMm",1.),("distanceMm",2.4),("sign",-1),
                    ("vertices",[4,3,5]),("barycentric",[.1,.4,.5]),("sign",True),("sign",0),
                    ("vertices",[0,1,2]),("barycentric",[None,0.,1.]),("barycentric",[-.5,1.,.5])):
            wrong = deepcopy(result)
            wrong["gap"][mode]["hits"][1][k] = v
            fail(lambda:validate(wrong))
        for state in ("empty","ambiguous","grazing","crowded","endpoint"):
            unknown = deepcopy(result)
            unknown["gap"][mode].update(state=state,hits=[],selected=[],requiredMm=None,slackMm=None)
            validate(unknown)
    mixed = deepcopy(parent)
    mixed["failure"].update(secondFaceBase=1, secondThicknessMm=.6)
    for body in mixed["failure"]["colliders"]:
        body["radiusMm"] = .5
    changed = dict(deepcopy(mixed), gap=deepcopy(data))
    for side in gap.MODES:
        changed["gap"][side].update(requiredMm=3.196, slackMm=.304)
    gap.validate(changed, source, mixed, request)
    for side in gap.MODES:
        wrong = deepcopy(changed)
        wrong["gap"][side].update(requiredMm=3.996, slackMm=-.496)
        fail(lambda: gap.validate(wrong, source, mixed, request))
    source.doc["physics"]["selfContact"] = data["selfContact"] = False
    for side in gap.MODES:
        data[side].update(selected=[0],requiredMm=1.998,slackMm=1.502)
    validate(result)
    (directory/"input"/"triangles.bin").write_bytes(b"")
    fail(lambda:validate(result))


if __name__=="__main__":
    standalone.initialize(name="python")
    try:
        base = os.environ.get("PYRRHA_TEST_PROJECT")
        with tempfile.TemporaryDirectory(prefix="Layer 核对 ",dir=Path(base)/"data" if base else None) as d:
            check(Path(d))
    finally:
        standalone.uninitialize()
