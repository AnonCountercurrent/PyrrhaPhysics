"""Version measurements and scene-bound error actions."""
from maya import cmds
from fixture import only, run
from contact import make_tray
from physical import prepare


def csv_checks(project):
    from pyrrha_physics.diagnostics import problem, report
    names = {"body_id":"Torso"}
    issue = problem("Invalid CUDA world at step 220 StrictMode: Newton Iteration Exits with Max Iteration:",names,0,120,4)
    assert issue.frame==55 and "牛顿" in issue.text
    issue = problem("Collider body_id, step 7 (frame -1.250000): insufficient clearance at cloth face 18, collider face 109.", names,-3,120,4)
    assert issue.frame == -1.25 and issue.identity=="body_id" and "18" in issue.text and "Torso" in issue.text
    assert problem("Frame -2.25: Torso: collider topology changed.",names,-4,5,4).identity=="body_id"
    assert problem("Frame 12: Triangle indices changed.",names,1,5,4).frame is None
    assert len(problem("Some error"+"."*600,names).text)<180
    doc = dict(startFrame=-3,endFrame=-2,physics=dict(substeps=2,colliders=[dict(id="a"),dict(id="b")],
               drives=[dict(id="left",kind="grab",pointCount=3)]))
    path = project/"result.json"
    source = "step,collider,tracking_m,proxy_margin_m,target_margin_m\n"
    source += "1,0,0,0.003,0.001\n1,1,0.0001,0.002,0.001\n2,0,0,0.003,0.005\n2,1,0.0003,0.002,0.0004\n"
    drives = ("step,frame,id,kind,strength,active,influence,weighted_rms_m,max_error_m,vertex\n"
              "1,-2.5,left,grab,1,3,1.6,0.0004,0.005,2\n2,-2,left,grab,0,0,0,,,\n")
    (project/"drives.csv").write_text(drives)
    contact = project/"contact.csv"
    contact.write_text(source)

    def read():
        data = []
        list(report(path,doc,data))
        return { (row.identity,row.label): (row.value,row.frame) for row in data }

    readings = read()
    assert readings["a","最小可见余量"] == ("1.0000 mm",-2.5)
    assert readings["b","最大跟随偏差"] == ("0.3000 mm",-2)
    assert readings["left","首次解除"] == ("0",-2)
    assert readings["left","最大单点偏差"] == ("5.0000 mm",-2.5)
    for text in (None, source.replace("1,0,0","1,1,0"), source.replace("0.003","nan"),
                 source.rsplit("\n",2)[0], source+"1,1,0,0,0\n"):
        if text is None:
            contact.unlink()
        else:
            contact.write_text(text)
        try:
            read()
        except (OSError,ValueError):
            continue
        raise AssertionError("Accepted missing, incomplete or invalid metrics")


def test(project):
    from pyrrha_physics.locate import Targets
    from pyrrha_physics import scene
    csv_checks(project)
    cloth_mesh = prepare(end=3)
    cloth = only("pyrCloth")
    tray = make_tray()
    node = cmds.pyrCreateCollider()
    uid = cmds.ls(node, uuid=True)[0]
    context = Targets(cloth,30)
    assert context.resolve() == "|"+cloth_mesh
    assert context.resolve(uid) == "|"+tray
    tray = cmds.rename(tray,"MovingTray")
    node = cmds.rename(node,"TrayCollision")
    assert context.name(uid)==node and context.resolve(uid)=="|MovingTray"
    context.act(uid)
    assert cmds.ls(sl=True) == [tray]
    context.act(uid,1.25)
    assert abs(cmds.currentTime(q=True)-1.25) < 0.001
    path = (project/"review.mb").as_posix()
    cmds.file(rename=path)
    cmds.file(save=True,force=True,type="mayaBinary")
    cmds.delete(node)
    cmds.select(tray)
    cmds.rename(cmds.pyrCreateCollider(),node)
    assert not context.resolve(uid)
    cmds.file(new=True,force=True)
    cmds.file(path,open=True,force=True)
    assert scene.current()==cloth and cmds.ls(uid)==[node]
    assert not context.resolve(uid)
    assert Targets(cloth,30).resolve(uid)=="|MovingTray"
    assert not Targets(cloth,24).resolve()


if __name__=="__main__":
    run(test)
