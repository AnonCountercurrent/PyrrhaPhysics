"""CLI handoff to stock AbcImport, including bad archives and stale staging folders."""
from hashlib import sha256
import json
import shutil
import subprocess
import sys
import time

from maya import cmds
from maya.api import OpenMaya as om

from fixture import only,run,swatch
from playback import diagnostic
from wrap import make_target,wrapped


def convert(job, *extra, cancel=False, failure=False, space=None):
    args = [sys.executable]+job.arguments(space)+list(extra)
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as worker:
        if cancel:
            end = time.monotonic()+15
            while not (job.work/"status.json").exists() and worker.poll() is None:
                if time.monotonic()>end:
                    worker.terminate()
                    raise RuntimeError("Exchange startup timed out")
                time.sleep(0.01)
            job.cancel()
        try:
            log = worker.communicate(timeout=45)[0].decode("utf8","replace")
        except subprocess.TimeoutExpired:
            worker.terminate()
            log = worker.communicate(timeout=10)[0].decode("utf8","replace")
            print(job.status(),log[-2000:])
            raise
    if failure or cancel:
        assert worker.returncode!=0 and not job.output.exists(),log
        if cancel:
            assert worker.returncode==2 and job.status()["phase"]=="cancelled",log
    else:
        assert worker.returncode==0,log
        assert job.status()["phase"] in ("verified","published"),job.status()
    return log


def check_deliveries(project,exports):
    from pyrrha_sequence.package import Package,time_unit
    from sequence_test import rejects

    # Move just the deliveries to a different folder without a project, plug-in
    # files, raw sequences or solver cache. Leave the originals untouched.
    root = project/"independent"
    paths = [root/f.name for f in exports]
    for source,dest in zip(exports,paths):
        shutil.copytree(str(source),str(dest))
    x,y = [Package(path) for path in paths]
    x.compare(y)
    assert x.role=="Display" and x.diagnostic and x.vertices==12
    assert list(x.frames)==list(range(-2,4)) and x.preview_frame(None)==0
    assert x.preview_frame(-2)==-2 and y.preview_frame(3)==3
    assert time_unit(y.rate)=="24fps" and time_unit(30000/1001)=="29.97fps"
    rejects(lambda:x.compare(x))
    rejects(lambda:y.preview_frame(-3))
    archive = x.motion
    good = archive.read_bytes()
    archive.write_bytes(good+b"0")
    rejects(lambda:Package(x.folder))
    archive.write_bytes(good)
    x.recheck()
    manifest = x.folder/"exchange.json"
    original = manifest.read_bytes()
    def seal(doc):
        blob = json.dumps(doc).encode("utf8")
        manifest.write_bytes(blob)
        (x.folder/"exchange.sha256").write_bytes((sha256(blob).hexdigest()+"\n").encode("ascii"))

    for change in (dict(fps=30),dict(source=dict(x.info["source"],jobId="other"))):
        seal(dict(x.info,**change))
        rejects(lambda:Package(x.folder).compare(y))
    for change in (dict(units="m"),dict(fps=0),dict(startFrame=1),dict(endFrame=4)):
        seal(dict(x.info,**change))
        rejects(lambda:Package(x.folder))
    manifest.write_bytes(original)
    rejects(lambda:Package(x.folder))


def test(project):
    from pyrrha_physics.sequence import export
    from pyrrha_sequence.exchange import Exchange, published
    tr,_ = swatch()
    cmds.setAttr(tr+".scale",1.4,1,1.4)
    cloth = cmds.pyrCreateCloth()
    solver = only("pyrSolver")
    cmds.setAttr(solver+".startFrame",-4)
    cmds.pyrAttachCache(diagnostic("take"))
    _,model,shape = make_target()
    cmds.polyMapCut(shape+".e[*]",constructionHistory=True)
    cmds.polyUVSet(shape,copy=True,uvSet="map1",newUVSet="detail")
    cmds.select(model)
    node = cmds.pyrBindWrap(cloth=cloth)
    result = wrapped(node)
    assert cmds.polyEvaluate(result,uvcoord=True)>12
    seq = export(node,start=-2,end=3,space="object",uv_set="detail",include_bind_pose=True,
                 allow_unchecked=True)
    checksum = sha256(seq.read_bytes()).hexdigest()
    # Position samples in this test deliberately vary in both transform and local space.
    scene = (set(cmds.ls(uuid=True)),cmds.currentTime(q=True),cmds.ls(sl=True))
    deliveries = []
    for space in ("object","world"):
        job = Exchange(seq)
        convert(job,space=space)
        info = published(job.output,seq.parent.name,checksum)
        deliveries.append(job.output)
        assert info["mesh"]["uvSet"]=="detail" and info["space"]==space
        assert info["fps"]==24 and info["bindFrame"]==-4
        assert [s["frame"] for s in info["files"]["motion.abc"]["samples"]]==list(range(-2,4))
        assert info["files"]["bind.abc"]["samples"][0]["frame"]==-4
        assert set(p.name for p in job.output.iterdir())=={
            "motion.abc","bind.abc","exchange.json","exchange.sha256"}
        for f in job.output.iterdir():
            data = f.read_bytes()
            assert str(project).encode("utf8") not in data and project.as_posix().encode() not in data
    assert scene==(set(cmds.ls(uuid=True)),cmds.currentTime(q=True),cmds.ls(sl=True))
    check_deliveries(project,deliveries)
    verify = Exchange(seq)
    convert(verify,"--verify",job.identifier)
    assert verify.status()["phase"]=="verified"
    # A replay with the same destination may not replace the old package or its status.
    before = (job.output/"exchange.json").read_bytes()
    status = job.status()
    log = subprocess.run([sys.executable]+job.arguments(),stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT,timeout=30)
    assert log.returncode!=0 and before==(job.output/"exchange.json").read_bytes()
    assert job.status()==status
    corrupt = job.output/"motion.abc"
    saved = corrupt.read_bytes()
    corrupt.write_bytes(saved[:-4])
    log = convert(Exchange(seq),"--verify",job.identifier,failure=True)
    assert "checksum" in log.lower(),log
    corrupt.write_bytes(saved)
    convert(Exchange(seq),cancel=True)
    corrupt = seq.parent/"samples.bin"
    saved = corrupt.read_bytes()
    corrupt.write_bytes(saved[:-1]+bytes([saved[-1]^42]))
    log = convert(Exchange(seq),failure=True)
    assert "digest" in log.lower(),log
    corrupt.write_bytes(saved)
    assert sha256(seq.read_bytes()).hexdigest()==checksum
    # No fabricated UVs. A one-sample archive still carries the requested time.
    pts = om.MPointArray([(-4,10,-4),(-4,10,4),(4,10,4),(4,10,-4)])
    shape = om.MFnMesh().create(pts,[4],[0,1,2,3])
    cmds.select(om.MFnDagNode(shape).fullPathName())
    bare = cmds.pyrBindWrap(cloth=cloth)
    seq = export(bare,start=2,end=2,allow_unchecked=True)
    one = Exchange(seq)
    convert(one)
    info = published(one.output,seq.parent.name,sha256(seq.read_bytes()).hexdigest())
    assert info["mesh"]["uvCount"]==0
    assert len(info["files"])==1 and info["files"]["motion.abc"]["samples"][0]["frame"]==2
    convert(Exchange(seq),space="object",failure=True)


if __name__=="__main__":
    run(test)
