"""Test one native receiver correction on a disposable, known position stream."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from fixture import expect_error, only, output, run
from physical import prepare
from pose_test import target
from wrap import shape


def fixture(project, first=1, setup=None, split_uv=False):
    # This synthetic contract has no solver dependencies. Reuse real Maya
    # capture, then write a known position offset for each non-pinned point.
    prepare(bind=False, end=first+4)
    solver = only("pyrSolver")
    cmds.setAttr(solver+".startFrame", first)
    cmds.currentTime(first)
    assert cmds.pyrBindRest() == 2
    if setup:
        setup(first)
    key = uuid4().hex
    cmds.pyrCapture(begin=key, physics=True)
    steps = cmds.getAttr(solver+".substeps") if cmds.ls(type="pyrCollider") else 1
    for _ in range(4*steps+1):
        cmds.pyrCapture(sample=True)
    job = Path(cmds.pyrCapture(finish=True))
    spec = json.loads(job.read_bytes())
    inputs = (job.parent/spec["samples"]["path"]).read_bytes()
    frames = []
    n = spec["vertexCount"]
    for frame in range(5):
        sample = bytearray(inputs[frame*n*12:(frame+1)*n*12])
        for i in range(n):
            offset = 12*i+4
            height, = struct.unpack_from("<f",sample,offset)
            struct.pack_into("<f",sample,offset,height-.0004*frame*(i//17))
        frames.append(bytes(sample))
    data = b"".join(frames)
    (job.parent/"output").mkdir()
    (job.parent/"output"/"positions.bin").write_bytes(data)
    result = {k:v for k,v in spec.items() if k not in ("samples","triangles","motion","colliderTriangles")}
    result.update(positions=dict(spec["samples"],path="output/positions.bin"),
                  frameHashes=[sha256(x).hexdigest() for x in frames],
                  outputHash=sha256(data).hexdigest(),workerVersion="fixture",
                  backendVersion="synthetic-position-contract")
    path = job.parent/"result.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    cmds.pyrAttachCache(path.resolve().relative_to(project.resolve()).as_posix())
    tr, mesh, parent = target(split_uv=split_uv)
    # A nonuniform transform and rotation, with the original common bind.
    cmds.setKeyframe(parent+".rotateX",time=3,value=3)
    cmds.setKeyframe(parent+".scaleX",time=3,value=1.04)
    cmds.currentTime(3)
    return tr, mesh, parent


def issue(cloth, target, frame=3, budget=100., maximum=8., locked=None):
    from pyrrha_physics import poses, worker_path
    snapshot = poses.capture(cloth,[1,frame],target=target,uv_set="second",denominator=2)
    key = uuid4().hex
    digest = sha256(snapshot.read_bytes()).hexdigest()
    exe = worker_path().with_name("PyrrhaFitWorker.exe")
    args = ["--input",str(snapshot),"--expect",digest,"--id",key]
    req = dict(schemaVersion=1,frame=frame,clearanceMm=1,budgetMm=budget,maximumP95Mm=maximum,
               locked=locked or [])
    def invoke(command, data=None):
        proc = subprocess.run([str(exe)]+command,input=data,capture_output=True,timeout=30)
        assert proc.returncode==0,(proc.stdout,proc.stderr)
        return json.loads(proc.stdout.splitlines()[-1])
    response = invoke(["fit"]+args,json.dumps(req).encode("ascii"))
    stamp = response["manifestSha256"]
    assert invoke(["verify"]+args+["--manifest",stamp])==dict(response,verified=True)
    return dict(cloth=cloth,target=target,fitId=key,manifestHash=stamp),response["accepted"]


def xyz(mesh):
    return [tuple(pt)[:3] for pt in shape(mesh).getPoints(om.MSpace.kWorld)]


def compare(mesh, expected):
    actual = xyz(mesh)
    assert len(actual)==len(expected)
    error = max(abs(x-y) for p,q in zip(actual,expected) for x,y in zip(p,q))
    assert error<.0001,error


def test(project):
    tr, mesh, parent = fixture(project)
    cloth = only("pyrCloth")
    cache = only("pyrCache")
    data,accepted = issue(cloth,tr)
    assert accepted
    bad,accepted = issue(cloth,tr,budget=.01,maximum=.01)
    assert not accepted
    points = project/"data"/"pyrrha"/"fits"/data["fitId"]/"points.bin"
    raw = points.read_bytes()
    expected = [tuple(v*100 for v in row) for row in struct.iter_unpack("<fff",raw)]
    def reject(**edits):
        expect_error(lambda:cmds.pyrPoseFit(**dict(data,**edits)))
        assert not cmds.ls(type="blendShape") and not cmds.ls("pyrrhaReceiverTarget*")
    cmds.currentTime(3)
    reject(**bad)
    reject(manifestHash="a"*64)
    reject(target=output())
    reject(fitId="../test")
    reject(installed=True)
    reject(installed=True,checkOnly=True)
    cmds.currentTime(2)
    reject()
    cmds.currentTime(3)
    cmds.setAttr(cache+".enabled",False)
    reject()
    cmds.setAttr(cache+".enabled",True)
    cmds.setAttr(parent+".translateZ",.2)
    reject()
    cmds.setAttr(parent+".translateZ",0.)
    other = cmds.instance(tr)[0]
    reject()
    cmds.delete(other)
    cmds.lockNode(tr,lock=True)
    reject()
    cmds.lockNode(tr,lock=False)
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        reject()
    finally:
        cmds.undoInfo(stateWithoutFlush=True)
    points.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    reject()
    points.write_bytes(raw)
    # An explicit shape can pass the first check while its parent has an
    # ambiguous visible output. The final receiver check must roll back
    # any edits made before discovering this, including animation keys.
    extra = cmds.polyPlane(constructionHistory=False)[0]
    another = cmds.listRelatives(extra,shapes=True)[0]
    other, = cmds.parent(another,tr,shape=True,relative=True)
    cmds.delete(extra)
    proof = json.loads(cmds.pyrPoseFit(checkOnly=True,**dict(data,target=mesh)))
    assert not proof["installed"]
    previous = xyz(mesh)
    history = set(cmds.listHistory(mesh))
    curves = set(cmds.ls(type="animCurve"))
    reject(target=mesh)
    assert set(cmds.listHistory(mesh))==history and set(cmds.ls(type="animCurve"))==curves
    compare(mesh,previous)
    cmds.delete(other)
    frames = [1,2,4,5,3]
    ref = {}
    for t in frames:
        cmds.currentTime(t,update=True)
        ref[t]=xyz(mesh)
    sel = [tr+".vtx[12]"]
    cmds.select(sel,replace=True)
    old = cmds.ls(sl=True,long=True,flatten=True)
    cmds.flushUndo()
    proof = json.loads(cmds.pyrPoseFit(checkOnly=True,**data))
    assert not proof["installed"] and proof["targetLowerMm"]==[]
    assert cmds.undoInfo(q=True,undoQueueEmpty=True)
    installed = json.loads(cmds.pyrPoseFit(**data))
    node = installed["deformer"]
    assert node==only("blendShape") and installed["maxPointErrorMm"]<.001
    assert cmds.getAttr(node+".pyrrhaFitManifest")==data["manifestHash"]
    assert cmds.getAttr(node+".pyrrhaFitFrame")==3
    assert cmds.ls(sl=True,long=True,flatten=True)==old
    compare(mesh,expected)
    assert not cmds.ls("pyrrhaReceiverTarget*")
    for attempt in range(2):
        cmds.undo()
        compare(mesh,ref[3])
        assert not cmds.ls(type="blendShape") and not cmds.ls("pyrrhaReceiverTarget*")
        if attempt:
            oma.MAnimControl.setCurrentTime(om.MTime(4,om.MTime.uiUnit()))
            assert not cmds.undoInfo(query=True,redoQueueEmpty=True)
        cmds.redo()
        if attempt:
            assert cmds.currentTime(query=True)==4
            compare(mesh,ref[4])
            cmds.currentTime(3)
        compare(mesh,expected)
        assert only("blendShape")==node and not cmds.ls("pyrrhaReceiverTarget*")
    expect_error(lambda:cmds.pyrPoseFit(**data))
    assert only("blendShape")==node
    for extension,kind in [("mb","mayaBinary"),("ma","mayaAscii")]:
        file = (project/("Fit."+extension)).as_posix()
        cmds.file(rename=file)
        cmds.file(save=True,type=kind)
        cmds.file(new=True,force=True)
        cmds.file(file,open=True,force=True)
        for t in frames:
            cmds.currentTime(t,update=True)
            compare(mesh,expected if t==3 else ref[t])
            assert cmds.getAttr(node+".weight[0]")==float(t==3)
        cmds.setAttr(node+".envelope",0)
        compare(mesh,ref[3])
        expect_error(lambda:cmds.pyrPoseFit(**data))
        cmds.setAttr(node+".envelope",1)
        compare(mesh,expected)
        assert json.loads(cmds.pyrPoseFit(installed=True,**data))["installed"]
    print("Installation, identity, receiver, frame, undo, redo, reopen and envelope verified.")


if __name__=="__main__":
    run(test)
