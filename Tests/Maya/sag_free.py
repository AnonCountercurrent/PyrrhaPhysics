"""Independent contact startup, result switching, failure and sidecar checks."""
import json
from copy import deepcopy

from maya import cmds

from fixture import run,only,expect_error
from physical import grid
from tasks import wait_for


def setup():
    cmds.file(new=True,force=True)
    cmds.currentUnit(linear="cm",time="ntsc")
    cmds.playbackOptions(minTime=0,maxTime=6)
    cmds.currentTime(0)
    garment = grid(6,6)
    cloth = cmds.pyrCreateCloth()
    assert cmds.pyrBindRest(cloth=cloth,noFixed=True)==0
    tray = grid(8,8,"tray",height_cm=29.851)
    cmds.setAttr(tray+".translateX",-1.4)
    cmds.setAttr(tray+".translateZ",-1.1)
    collider = cmds.pyrCreateCollider()
    cmds.setAttr(collider+".radiusMm",.5)
    cmds.setAttr(cloth+".thicknessMm",1)
    cmds.select(garment)
    return cloth,tray,collider


def test(project):
    from pyrrha_physics import tasks,diagnostics,scene
    cloth,tray,collider = setup()
    controller = tasks.instance()
    startup = cloth+".initialization"
    expect_error(lambda:cmds.pyrValidate(physics=True))
    cmds.setAttr(startup,1)
    assert cmds.pyrValidate(physics=True)
    cmds.setAttr(collider+".enabled",False)
    expect_error(lambda:cmds.pyrValidate(physics=True))
    cmds.setAttr(collider+".enabled",True)

    def entries(doc,job):
        rows = []
        for _ in diagnostics.report(job/"result.json",doc,rows):
            pass
        return rows

    def capture(mode):
        cmds.setAttr(startup,mode)
        controller.start(physics=True)
        wait_for(controller,120000)
        assert controller.phase=="complete",controller.message
        job = controller.directory
        doc = scene.result_summary(job/"result.json",cmds.ls(cloth,uuid=True)[0])
        assert doc["schemaVersion"]==8
        assert doc["physics"]["fixedWorldVertices"]==[] and "drives" not in doc["physics"]
        rows = entries(doc,job)
        assert any(r.kind=="startup" and r.component.startswith("vtx[") for r in rows)
        uid = cmds.ls(collider,uuid=True)[0]
        force = [r for r in rows if r.identity==uid and r.value.endswith(" N")]
        sub = doc["physics"]["substeps"]
        expected = ({0.} if mode==2 else set()) | {1./sub,1.}
        assert {r.frame for r in force}==expected
        assert len(force)==len(expected)
        assert 0<=min(r.frame for r in rows)<=1 and max(r.frame for r in rows)<=6
        return job,doc

    baseline,a = capture(1)
    fitted,b = capture(2)
    assert a["inputHash"]!=b["inputHash"] and a["frameHashes"][0]==b["frameHashes"][0]
    assert (baseline/"input/motion.bin").read_bytes()==(fitted/"input/motion.bin").read_bytes()
    assert a["physics"]["solver"]==b["physics"]["solver"]
    assert a["physics"]["material"]==b["physics"]["material"]
    assert a["physics"]["initialization"]=="contact-only" and b["physics"]["initialization"]=="sag-free-v2"
    assert not (baseline/"sag-free.bin").exists()

    def rejects(fn):
        try:
            fn()
        except ValueError:
            return
        raise AssertionError("Damaged initialization metadata accepted")

    for original,field,value in ((a,"fixedWorldVertices",[0]), (a,"colliders",[]),
                                 (b,"colliders",[]), (b,"fixedWorldVertices",[True]),
                                 (b,"substeps",True), (b,"fixedWorldVertices",[2,1])):
        doc = deepcopy(original)
        doc["physics"][field] = value
        folder = baseline if original is a else fitted
        rejects(lambda:scene.validate_summary(folder/"result.json",doc,b["clothId"],8))

    def relative(folder):
        return (folder/"result.json").relative_to(project).as_posix()

    cache = only("pyrCache")
    for path in (fitted,baseline):
        cmds.pyrAttachCache(relative(path),cloth=cloth)
        assert cmds.getAttr(cache+".outStatus")=="cache"
    cmds.undo()
    assert cmds.getAttr(cache+".manifestPath")==relative(fitted)
    cmds.redo()
    assert cmds.getAttr(cache+".manifestPath")==relative(baseline)
    cmds.undo()
    file = project/"startup.mb"
    cmds.file(rename=file.as_posix())
    cmds.file(save=True,type="mayaBinary",force=True)
    cmds.file(new=True,force=True)
    cmds.file(file.as_posix(),open=True,force=True)
    cmds.currentTime(3)
    assert cmds.getAttr(startup)==2 and cmds.getAttr(cache+".outStatus")=="cache"
    controller.start(compare=True,physics=True)
    wait_for(controller,120000)
    assert controller.phase=="checked" and controller.fingerprint==b["inputHash"]

    cmds.setAttr(tray+".translateY",-5.)
    controller.start(physics=True)
    wait_for(controller,120000)
    assert controller.phase=="failed" and "insufficient support" in controller.message
    assert not (controller.directory/"result.json").exists()
    assert cmds.getAttr(cache+".manifestPath")==relative(fitted)
    assert cmds.getAttr(cache+".outStatus")=="cache"
    # A damaged report is rejected independently of the position cache.
    path = fitted/"sag-free.json"
    clean = path.read_bytes()
    try:
        old = json.loads(clean)
        assert old.pop("factorization")=="multifrontal-llt"
        assert 0 <= old.pop("factor_s") <= old["solve_s"]
        path.write_text(json.dumps(old),encoding="utf-8")
        assert entries(b,fitted)
        for field, value in (("schema",True),("worst_face",.5),("mass_kg","NaN"),
                             ("factor_s",-1),("factor_s",old["fit_s"]+1),("factorization","unknown"),
                             ("candidate_normals",-1),("support_normals",b["vertexCount"]+1),
                             ("estimated_body_reactions_N",[]),("estimated_body_reactions_N",[[0,"NaN",0]]),
                             ("fixed_reaction_N",[0,0])):
            data = json.loads(clean)
            data[field] = value
            path.write_text(json.dumps(data),encoding="utf-8")
            rejects(lambda:entries(b,fitted))
    finally:
        path.write_bytes(clean)
    path = fitted/"startup.csv"
    clean = path.read_bytes()
    try:
        rows = clean.splitlines(keepends=True)
        fields = rows[1].split(b",")
        fields[1] = b"999999"
        rows[1] = b",".join(fields)
        path.write_bytes(b"".join(rows))
        rejects(lambda:entries(b,fitted))
    finally:
        path.write_bytes(clean)
    for filename in ("sag-free.bin","startup.csv","contact-loads.csv","sag-free.json"):
        path = fitted/filename
        clean = path.read_bytes()
        try:
            if filename=="sag-free.bin":
                path.write_bytes(bytes([clean[0]^1])+clean[1:])
            elif filename=="sag-free.json":
                doc = json.loads(clean)
                doc["inputHash"] = a["inputHash"]
                path.write_text(json.dumps(doc),encoding="utf-8")
            else:
                path.write_bytes(b"".join(clean.splitlines(True)[:-1]))
            rejects(lambda:entries(b,fitted))
        finally:
            path.write_bytes(clean)
    assert entries(b,fitted)


if __name__=="__main__":
    run(test)
