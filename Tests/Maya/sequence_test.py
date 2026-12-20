"""Sample mounted results in independent DG contexts and verify the portable files."""
from hashlib import sha256
import json
import shutil
import struct

from maya import cmds

from fixture import expect_error, only, output, run
from playback import diagnostic
from wrap import original, points, shape, wrapped
from wrap_contacts import body, state
from wrap_paint import setup


def compare(frame, mesh):
    expected = points(mesh)
    world = frame.world()
    assert len(expected)*3 == len(world)
    error = max(abs(p[k]*0.01-world[i*3+k]) for i,p in enumerate(expected) for k in range(3))
    assert error < 2e-10, (frame.frame,mesh,error)
    assert list(frame.triangles)==list(shape(mesh).getTriangleOffsets()[1])


def same_scene():
    return (cmds.currentTime(query=True),cmds.ls(sl=True,long=True,flatten=True),
            cmds.undoInfo(query=True,undoName=True),cmds.currentUnit(q=True,linear=True),
            cmds.file(q=True,sn=True),set(cmds.ls(uuid=True)))


def rejects(call):
    try:
        call()
    except (ValueError,OSError,IndexError):
        return
    raise AssertionError("Expected an invalid sequence")


def corrupt(project, source):
    from pyrrha_sequence import Sequence
    path = project/"broken"
    shutil.copytree(str(source.parent),str(path))
    for name in ("samples.bin","mesh.bin","sequence.json","sequence.sha256"):
        file = path/name
        good = file.read_bytes()
        data = bytearray(good)
        data[-4] ^= 1
        file.write_bytes(data)
        rejects(lambda:Sequence(path))
        file.write_bytes(good)
    manifest = path/"sequence.json"
    def publish(doc):
        content = json.dumps(doc).encode("utf8")
        manifest.write_bytes(content)
        (path/"sequence.sha256").write_bytes((sha256(content).hexdigest()+"\n").encode("ascii"))
        rejects(lambda:Sequence(path))
    valid = source.read_bytes()
    for key,value in (("version",0),("space","screen"),("fps",0),("includeBindPose",False),
                      ("sampleBytes",1),("endFrame",2222)):
        doc = json.loads(valid)
        doc[key] = value
        publish(doc)
    for key,value in (("frame",0),("role","bindInput"),("status","input"),("objectToWorld",[1]*16)):
        doc = json.loads(valid)
        doc["samples"][-1][key] = value
        publish(doc)
    # Recompute content digests to ensure the independent structural tests run.
    for target in ("triangle","point","uv","vertex"):
        doc = json.loads(valid)
        info = doc["mesh"]
        if target in ("triangle","point"):
            file = path/"samples.bin"
            data = bytearray((source.parent/file.name).read_bytes())
            if target=="triangle":
                struct.pack_into("<I",data,24*info["vertexCount"],info["cornerCount"])
            else:
                struct.pack_into("<d",data,8,float("nan"))
            doc["samples"][0]["sha256"] = sha256(data[:doc["sampleBytes"]]).hexdigest()
        else:
            file = path/"mesh.bin"
            data = bytearray((source.parent/file.name).read_bytes())
            index = info["faceCount"]+(info["cornerCount"] if target=="uv" else 0)
            struct.pack_into("<I",data,4*index,999999)
            info["sha256"] = sha256(data).hexdigest()
        file.write_bytes(data)
        publish(doc)
        file.write_bytes((source.parent/file.name).read_bytes())


def animated_uv():
    from fixture import swatch
    from maya.api import OpenMaya as om
    from pyrrha_physics.sequence import export, preview
    from pyrrha_sequence import NO_UV, Sequence
    swatch()
    cloth = cmds.pyrCreateCloth()
    cmds.pyrAttachCache(diagnostic("seam"))
    tr = cmds.polyPlane(n="TwoSets",sx=1,sy=1,width=6,height=6)[0]
    raw = cmds.listRelatives(tr,shapes=True)[0]
    cmds.setAttr(tr+".translateY",10)
    cmds.polyUVSet(raw,copy=True,uvSet="map1",newUVSet="detail")
    cmds.polyUVSet(raw,currentUVSet=True,uvSet="detail")
    modifier = cmds.polyMoveUV(raw+".map[*]",translateU=.3,constructionHistory=True)[0]
    # Pull a corner of a convex quad past the diagonal on frame two.
    for axis,amount in (("x",4),("z",-4)):
        for t,value in ((1,0),(2,amount)):
            cmds.setKeyframe(raw+".pnts[0].pnt"+axis,time=t,value=value)
    cmds.select(tr)
    w = cmds.pyrBindWrap(cloth=cloth)
    cmds.pyrSetWeights(node=w,value=0,allVertices=True)
    result = wrapped(w)
    args = dict(include_bind_pose=True,allow_unchecked=True)
    cmds.polyUVSet(result,currentUVSet=True,uvSet="map1")
    assert shape(raw).currentUVSetName()=="detail" and shape(result).currentUVSetName()=="map1"
    primary = Sequence(export(w,**args))
    detail = Sequence(export(w,uv_set="detail",**args))
    assert primary.mesh.uv_set=="map1" and detail.mesh.uv_set=="detail"
    assert abs(detail.mesh.uv[0]-primary.mesh.uv[0]-0.3)<1e-6
    for t in (1,2,3):
        cmds.currentTime(t)
        compare(primary.frame(t),result)
    assert primary.frame(1).triangles!=primary.frame(2).triangles
    cmds.setKeyframe(modifier+".translateU",time=1,value=0)
    cmds.setKeyframe(modifier+".translateU",time=2,value=.8)
    expect_error(lambda:export(w,uv_set="detail",**args))
    assert Sequence(export(w,uv_set="map1",**args)).mesh.uv==primary.mesh.uv

    points = om.MPointArray([(-4,10,-4),(-4,10,4),(4,10,4),(4,10,-4)])
    obj = om.MFnMesh().create(points,[4],[0,1,2,3])
    cmds.select(om.MFnDagNode(obj).fullPathName())
    w = cmds.pyrBindWrap(cloth=cloth)
    assert preview(w)["mesh"]["missingUvCorners"]==4
    unmapped = Sequence(export(w,**args))
    assert not unmapped.mesh.uv and list(unmapped.mesh.uv_ids)==[NO_UV]*4


def test(project):
    from pyrrha_physics.sequence import Export, export, preview
    from pyrrha_sequence import Sequence
    tr,cloth,w = setup()
    cache = only("pyrCache")
    raw = original(w)
    result = wrapped(w)
    root = project/"data"/"pyrrha"/"sequences"
    cmds.currentTime(2.5)
    cmds.select(result+".vtx[5:7]")
    initial = same_scene()
    meta = preview(w,space="object",include_bind_pose=True)
    assert meta["sampleCount"]==4 and meta["target"]["kind"]=="wrap"
    assert meta["mesh"]["vertexCount"]==12 and meta["mesh"]["faceCount"]==6
    assert meta["mesh"]["triangleCount"]==12 and meta["mesh"]["uvSet"]=="map1"
    assert not root.exists()
    for cfg in (dict(start=0),dict(end=4),dict(start=3,end=2),dict(space="view"),dict(uv_set="bad")):
        expect_error(lambda:preview(w,**cfg))
    rejects(lambda:preview(w,start=1.1))
    expect_error(lambda:preview(result))
    expect_error(lambda:export(w))
    assert not list(root.glob("*/sequence.json"))
    expect_error(lambda:export(cloth,allow_unchecked=True))
    args = dict(allow_unchecked=True,include_bind_pose=True)
    path = export(w,space="object",**args)
    full = Sequence(path)
    assert not str(project).replace("\\","/").encode() in path.read_bytes()
    assert full.mesh.vertex_count==12 and full.info["fps"]==24
    assert full.bind_pose().info["role"]=="bindInput" and full.frame(1).info["role"]=="motion"
    assert full.bind_pose().frame==1 and full.frame(3).info["contact"]["state"]=="unchecked"
    assert full.info["source"]["currentInput"]=="uncompared"
    assert full.info["source"]["backend"]=="diagnostic.offset"
    assert list(full.mesh.counts)==[4]*6
    assert list(full.mesh.corners)==list(shape(result).getVertices()[1])
    assert list(full.mesh.uv_ids)==list(shape(result).getAssignedUVs()[1])
    u,v = shape(result).getUVs()
    assert list(full.mesh.uv)==[a for pair in zip(u,v) for a in pair]
    assert same_scene()==initial,(same_scene()[:4],initial[:4])
    files = sorted(root.glob("*/sequence.json"))
    expect_error(lambda:cmds.pyrExportSequence(node=w,begin=full.info["id"],allowUnchecked=True))
    expect_error(lambda:cmds.pyrExportSequence(node=w,begin="../bad"))
    assert sorted(root.glob("*/sequence.json"))==files
    rejects(lambda:full.frame(0))
    rejects(lambda:full.frame(1.2))
    single = Sequence(export(cloth,start=2,end=2))
    assert single.bind_pose() is None and list(single.frames)==[2]
    assert single.info["space"]=="world" and single.mesh.vertex_count==4
    assert same_scene()==initial
    cmds.currentTime(1)
    compare(full.bind_pose(),raw)
    for t in (3,2,1):
        cmds.currentTime(t)
        compare(full.frame(t),result)
        if t==2:
            compare(single.frame(t),output())
    corrupt(project,path)

    # Transform and pose of the *current input* may have changed since the solve.
    # Never replace a same-numbered motion sample with the optional reference.
    cmds.setKeyframe(tr+".translateY",time=1,value=10.7)
    now = Sequence(export(cloth,include_bind_pose=True))
    cmds.currentTime(1)
    base = cmds.listConnections(cloth+".inMesh",s=True,d=False,shapes=True)[0]
    compare(now.bind_pose(),base)
    compare(now.frame(1),output())
    assert abs(now.bind_pose().world()[1]-now.frame(1).world()[1])>0.006
    cmds.setKeyframe(tr+".translateY",time=1,value=10)
    cmds.currentUnit(linear="m")
    metric = Sequence(export(w,start=2,end=3,**args))
    assert list(metric.frames)==[2,3] and metric.info["units"]=="m"
    for t in (2,3):
        cmds.currentTime(t)
        compare(metric.frame(t),result)
        assert max(abs(a-b) for a,b in zip(metric.frame(t).world(),full.frame(t).world()))<2e-10
    cmds.currentUnit(linear="cm")
    cmds.currentUnit(time="ntsc",updateAnimation=False)
    expect_error(lambda:preview(cloth))
    cmds.currentUnit(time="film",updateAnimation=False)

    cmds.currentTime(3)
    plane,_ = body("Floor",31.96)
    cmds.pyrSetWrapContacts(node=w,mode="inspect",surface=plane)
    state(w,"tooClose")
    expect_error(lambda:export(w,**args))
    cmds.pyrSetWrapContacts(node=w,mode="correct",surface=plane,limitMm=3)
    reviewed = Sequence(export(w))
    assert reviewed.frame(3).info["contact"]==state(w,"adjusted")
    assert reviewed.frame(3).info["status"]=="adjusted"
    compare(reviewed.frame(3),result)
    cmds.move(0,0.1,0,result+".vtx[0]",r=True)
    expect_error(lambda:export(w))
    cmds.undo()
    for item in (w,cache):
        cmds.setAttr(item+".enabled",False)
        expect_error(lambda:export(w))
        cmds.setAttr(item+".enabled",True)
    cmds.currentTime(2)
    earlier = cmds.getAttr(cache+".manifestPath")
    another = diagnostic("changed")
    baseline = sorted(root.glob("*/sequence.json"))
    project_files = lambda: sorted(root.glob("*/sequence.json"))
    live = Export(w)
    live.begin()
    live.step()
    expect_error(lambda:cmds.pyrExportSequence(sample="unknown"))
    expect_error(lambda:Export(cloth).begin())
    assert live.step()==2
    live.cancel()
    assert not live.active and project_files()==baseline
    expect_error(lambda:cmds.pyrExportSequence(begin=live.token,node=w))
    job = Export(cloth)
    job.begin()
    expect_error(job.finish)
    assert not job.active
    for action in (lambda:cmds.setAttr(w+".envelope",0.9),
                   lambda:cmds.setKeyframe(tr+".translateY",time=3,value=30.5),
                   lambda:cmds.pyrAttachCache(another),
                   lambda:cmds.setAttr(plane+".translateY",0)):
        job = Export(w)
        job.begin()
        job.step()
        action()
        expect_error(job.step)
        assert not job.active and project_files()==baseline
        cmds.undo()
    assert cmds.getAttr(cache+".manifestPath")==earlier
    w = cmds.rename(w,"DressBinding")
    task = Export(w)
    task.begin()
    cmds.rename(w,"OuterTransport")
    for i in range(3):
        task.step()
    assert Sequence(task.finish()).info["target"]["wrapId"]==meta["target"]["wrapId"]
    baseline = project_files()
    job = Export(cloth)
    job.begin()
    for _ in range(3):
        job.step()
    pending = root/(".partial-"+job.token)
    rejects(lambda:Sequence(pending))
    (pending/"mesh.bin").write_bytes(b"changed")
    expect_error(job.finish)
    assert project_files()==baseline
    data = (project/earlier).parent/"output"/"positions.bin"
    saved = data.read_bytes()
    job = Export(cloth)
    job.begin()
    job.step()
    data.write_bytes(saved[:-1]+bytes([saved[-1]^1]))
    expect_error(job.step)
    expect_error(lambda:export(cloth))
    assert project_files()==baseline
    data.write_bytes(saved)
    job = Export(cloth)
    job.begin()
    job.step()
    cmds.file(new=True,force=True)
    expect_error(job.step)
    assert project_files()==baseline
    animated_uv()


if __name__=="__main__":
    run(test)
