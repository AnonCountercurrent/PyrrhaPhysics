"""Fit capture holds a live scene inspection until all preview keys have been read."""
from hashlib import sha256
import json
import struct
from uuid import uuid4

from maya import cmds
from maya.api import OpenMaya as om, OpenMayaAnim as oma

from clip_audit_test import issue, prepare, state
from clip_preview_test import install, status
from fixture import expect_error, run
from wrap import shape


def matches(mesh, name, record):
    world = om.MSpace.kWorld
    fn = shape(mesh)
    p = fn.getPoints(world)
    count, vertices = fn.getVertices()
    assert all(n==3 for n in count)
    n, c = len(p), len(vertices)
    assert len(record)==4+24*n+36*c
    positions = struct.unpack_from("<%dd"%(3*n),record,4)
    assert max(abs(.01*p[i][j]-positions[3*i+j]) for i in range(n) for j in range(3))<1.e-8
    for k, method in enumerate((fn.getFaceVertexNormal,fn.getFaceVertexTangent,fn.getFaceVertexBinormal)):
        for corner,v in enumerate(vertices):
            args = (corner//3,v,world)
            sample = method(*args, name) if k else method(*args)
            raw = struct.unpack_from("<3f",record,4+24*n+(k*c+corner)*12)
            assert (sample.normal()-om.MVector(raw).normal()).length()<1.e-5,(k,corner,sample,raw)


def test(project):
    target, mesh, group, snapshot = prepare(project)
    material = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="Inset")
    cmds.sets(mesh+".f[8:29]", edit=True, forceElement=material)
    opts = issue(snapshot,target)
    cmd = cmds.pyrCaptureFitClip
    root = project/"data"/"pyrrha"/"clipReceivers"
    bad = lambda:uuid4().hex
    def invalid_start(**changes):
        expect_error(lambda:cmd(**dict(dict(opts,begin=bad()),**changes)))

    invalid_start()
    invalid_start(preview=mesh)
    cmds.currentTime(7.)
    cmds.select(mesh+".vtx[5:7]", replace=True)
    scene = install(opts)
    preview = scene["shape"]
    reader = scene["reader"]
    status(scene,"outside")
    opts["preview"] = scene["transform"]
    invalid_start(begin="bad")
    invalid_start(preview=mesh)
    invalid_start(clipId=bad())
    invalid_start(manifestHash="0"*64)
    invalid_start(target=preview)
    expect_error(lambda:cmd(checkOnly=True,**opts))

    key = bad()
    before = state(mesh)
    initial = json.loads(cmd(begin=key,**opts))
    assert initial["total"]==17 and initial["checkMidpoints"] and initial["completed"]==0
    meta = initial["capture"]
    assert meta["id"]==key and meta["uvSet"]=="second" and meta["preview"]==preview
    assert meta["readerId"]==cmds.ls(reader,uuid=True)[0] and meta["previewId"]==cmds.ls(preview,uuid=True)[0]
    assert meta["snapshotSha256"]==sha256(snapshot.read_bytes()).hexdigest()
    invalid_start()
    expect_error(lambda:cmd(sample=bad()))
    expect_error(lambda:cmd(abort=bad()))
    assert cmd(sample=key)==1
    assert not (root/key).exists() and state(mesh)==before
    cmds.select(mesh+".vtx[10:12]", replace=True)
    before=state(mesh)
    assert cmd(sample=key)==2 and state(mesh)==before
    cmd(abort=key)
    assert not list(root.iterdir()) and before==state(mesh)
    key = bad()
    cmd(begin=key,**opts)
    expect_error(lambda:cmd(finish=key))
    assert not list(root.iterdir())

    for plug,value in ((reader+".enabled",False),(group+".translateY",.4),
                       (scene["transform"]+".rotateX",30.)):
        key=bad()
        old=cmds.getAttr(plug)
        cmd(begin=key,**opts)
        assert cmd(sample=key)==1
        cmds.setAttr(plug,value)
        expect_error(lambda:cmd(sample=key))
        cmds.setAttr(plug,old)
        assert not list(root.iterdir())
    for src,dst in (("time1.outTime",reader+".inTime"),(reader+".outValid",preview+".visibility"),
                    (scene["transform"]+".worldInverseMatrix[0]",reader+".worldToLocal")):
        cmds.disconnectAttr(src,dst)
        try:
            invalid_start()
        finally:
            cmds.connectAttr(src,dst)
    cmds.setAttr(reader+".enabled",False)
    key=bad()
    cmd(begin=key,**opts)
    expect_error(lambda:cmd(sample=key))
    cmds.setAttr(reader+".enabled",True)
    assert not list(root.iterdir())

    # Changing project between calls or editing after the last sample must
    # never publish an earlier scene inspection.
    other=project/"Other"
    other.mkdir()
    (other/"workspace.mel").write_bytes((project/"workspace.mel").read_bytes())
    token=bad()
    cmd(begin=token,**opts)
    try:
        cmds.workspace(other.as_posix(),openWorkspace=True)
        expect_error(lambda:cmd(sample=token))
    finally:
        cmds.workspace(project.as_posix(),openWorkspace=True)
    assert not list(root.iterdir())
    token=bad()
    cmd(begin=token,**opts)
    for _ in range(17):
        cmd(sample=token)
    cmds.setAttr(reader+".enabled",False)
    expect_error(lambda:cmd(finish=token))
    cmds.setAttr(reader+".enabled",True)
    assert not list(root.iterdir())

    key=bad()
    opts["preview"]=preview
    before=state(mesh)
    initial=json.loads(cmd(begin=key,**opts))
    for i in range(initial["total"]):
        assert cmd(sample=key)==i+1 and not (root/key).exists()
    result=json.loads(cmd(finish=key))
    assert result["sceneChecked"] and result["integerFrames"]==5 and result["completed"]==17
    assert result["midpoints"]["samples"]==32
    assert state(mesh)==before
    status(scene,"outside")
    receipt=result["capture"]
    assert receipt["maxErrorMm"]<=.001 and -1<=receipt["worstFrame"]<=3
    assert receipt["id"]==key and list(root.iterdir())==[root/key]
    invalid_start(begin=key)
    expect_error(lambda:cmd(finish=key))
    meta=(root/key/"receiver.json").read_bytes()
    assert sha256(meta).hexdigest()==receipt["sha256"]
    doc=json.loads(meta)
    assert doc["clipId"]==opts["clipId"] and doc["clipSha256"]==opts["manifestHash"]
    assert doc["template"]["uvSet"]=="second" and doc["first"]==-1 and doc["last"]==3
    raw=(root/key/"receiver.bin").read_bytes()
    n=doc["bytesPerFrame"]
    assert len(raw)==5*n
    for j,record in enumerate(doc["samples"]):
        t=j-1
        block=raw[n*j:n*(j+1)]
        assert struct.unpack_from("<i",block)[0]==record["frame"]==t
        assert sha256(block).hexdigest()==record["sha256"]
        oma.MAnimControl.setCurrentTime(om.MTime(t,om.MTime.uiUnit()))
        status(scene,"clip")
        matches(preview,"second",block)

    # A change under the 0.001 mm world tolerance should still fail if the
    # shape has a distinct object-space vertex buffer from the reader.
    tweak = preview+".pnts[3].pntx"
    cmds.setAttr(tweak, .00005)
    trial = bad()
    cmd(begin=trial,**opts)
    expect_error(lambda:cmd(sample=trial))
    cmds.setAttr(tweak,0.)
    assert list(root.iterdir())==[root/key]

    key2=bad()
    cmd(begin=key2,**opts)
    assert cmd(sample=key2)==1
    cmds.file(new=True,force=True)
    expect_error(lambda:cmd(sample=key2))
    assert list(root.iterdir())==[root/key]


if __name__=="__main__":
    run(test)
