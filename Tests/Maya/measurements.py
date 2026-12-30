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
    issue = problem("Invalid CUDA world at step 176 (Newton limit 100) "
                    "StrictMode: Newton Iteration Exits with Max Iteration",names,0,76,4,joint=True)
    assert issue.frame==44 and "最多 320 次迭代" in issue.text and "100" in issue.text
    issue = problem("Invalid CUDA world at step 149 (Newton limit 320) "
                    "StrictMode: Newton Iteration Exits with Max Iteration",names,0,76,4)
    assert issue.frame==37.25 and "320" in issue.text and "149" in issue.text
    assert "最多 320 次迭代" not in issue.text
    issue = problem("CUDA convergence failure at step 149 Line search limit",names,0,76,4)
    assert issue.frame==37.25 and "线搜索" in issue.text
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
    coverage = ("step,frame,id,kind,strength,active,influence,weighted_rms_m,max_error_m,vertex,"
                "painted_area_m2,area_rms_m,peak_weight\n"
                "1,-2.5,left,grab,1,3,1.6,0.0004,0.005,2,0.00002,0.0006,0.02\n"
                "2,-2,left,grab,0,0,0,,,,0.00002,,\n")
    doc["vertexCount"] = 3
    (project/"drives.csv").write_text(coverage)
    extended = read()
    assert extended["left","折算静止面积"] == ("20.000 mm²",-2.5)
    assert extended["left","面积加权均方根峰值"] == ("0.6000 mm",-2.5)
    assert extended["left","最坏点绘制权重"] == ("vtx[2] · 0.02",-2.5)
    assert all(extended[key]==value for key,value in readings.items())
    both = coverage.replace("0,0,0,,,,0.00002,,", "1,3,1.6,0.0001,0.003,0,0.00002,0.001,1")
    (project/"drives.csv").write_text(both)
    assert read()["left","最坏点绘制权重"] == ("vtx[2] · 0.02",-2.5)
    assert read()["left","面积加权均方根峰值"] == ("1.0000 mm",-2)
    partial = both.replace("1,3,1.6", "0.1,3,0.16", 1)
    (project/"drives.csv").write_text(partial)
    peak = read()
    assert peak["left","峰值时的通道强度"] == ("0.1",-2.5)
    assert peak["left","满强度单点峰值"] == ("3.0000 mm",-2)
    assert peak["left","满强度最坏点权重"] == ("vtx[0] · 1",-2)
    data = []
    list(report(path,doc,data,(-2,-2)))
    selected = {(v.identity, v.label):v for v in data}
    assert selected["left","最大单点偏差"].component == "vtx[0]"
    assert selected["left","峰值时的通道强度"].value == "1"
    assert selected["a","最小可见余量"].value == "5.0000 mm"
    assert ("left","满强度单点峰值") not in selected
    empty = []
    list(report(path,doc,empty,(-3,-3)))
    assert not empty
    tie = partial.replace("0.003,0,0.00002", "0.005,0,0.00002")
    (project/"drives.csv").write_text(tie)
    assert read()["left","最坏点绘制权重"] == ("vtx[2] · 0.02",-2.5)
    (project/"drives.csv").write_text(partial.replace("1,3,1.6", "0.1,3,0.16"))
    assert ("left","满强度单点峰值") not in read()
    (project/"drives.csv").write_text(coverage)
    release = []
    list(report(path,doc,release,(-2,-2)))
    assert any(v.label=="首次解除" and v.frame==-2 for v in release)
    assert not any(v.component for v in release)
    for interval in ((-4,-2),(-2,-3),(-3,-1),(-2.5,-2),(False,-2)):
        try:
            list(report(path,doc,[],interval))
        except ValueError:
            continue
        raise AssertionError("Invalid frame bounds accepted")
    for a,b in ((",2,0.00002,",",3,0.00002,"),("0.0006","0.006"),("0.0006","nan"),
                ("0.00002,,","0.00003,,"),(",0.02\n",",1.1\n"),(",peak_weight",""),
                ("1,3,1.6","0,3,1.6"), ("1,3,1.6","1,3,3.1"), ("0.0004","0.0051"),
                ("vertex,painted_area","id,painted_area")):
        damaged = coverage.replace(a,b)
        assert damaged != coverage
        (project/"drives.csv").write_text(damaged)
        try:
            list(report(path,doc,[],(-2,-2)))
        except (ValueError,TypeError):
            continue
        raise AssertionError("Accepted a damaged coverage record")
    (project/"drives.csv").write_text(drives)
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


def support_checks(project):
    from pyrrha_physics.diagnostics import report
    doc = dict(startFrame=-3,endFrame=-2,vertexCount=4,
               physics=dict(substeps=2, drives=[dict(id="h",kind="hold",pointCount=3)]))
    header = ("step,frame,id,kind,strength,active,influence,weighted_rms_m,max_error_m,vertex,"
              "painted_area_m2,area_rms_m,peak_weight")
    columns = ",hold_tangent_rms_m,hold_tangent_max_m,hold_tangent_vertex,hold_lift_max_m,hold_lift_vertex"
    first = "1,-2.5,h,hold,1,3,2,0.001,0.003,0,0.02,0.002,1"
    last = "2,-2,h,hold,1,3,2,0.001,0.002,3,0.02,0.001,1"
    off = "2,-2,h,hold,0,0,0,,,,0.02,,"
    side,peak,lift = "切向位移 · 最大加权均方根","切向位移 · 单点最大值","自由侧离面 · 单点最大值"

    def read(text, interval=None):
        (project/"drives.csv").write_text(text)
        data = []
        list(report(project/"result.json",doc,data,interval))
        return {v.label:(v.value,v.frame,v.component) for v in data}

    old = read("\n".join([header,first,last]))
    assert side not in old and peak not in old and lift not in old
    assert old["高度不足 · 单点最大值"] == ("3.0000 mm",-2.5,"vtx[0]")
    table = "\n".join([header+columns,first+",.002,.004,2,.001,1",last+",.003,.004,3,.006,2"])
    both = read(table)
    assert both[side] == ("3.0000 mm",-2,"")
    assert both[peak] == ("4.0000 mm",-2.5,"vtx[2]")
    assert both[lift] == ("6.0000 mm",-2,"vtx[2]")
    assert read(table,(-2,-2))[peak] == ("4.0000 mm",-2,"vtx[3]")
    assert all(both[label] == item for label,item in old.items())
    zero = "\n".join([header+columns,first+",0,0,,0,",off+",,,,,"])
    assert read(zero)[lift] == read(zero)[peak] == ("0.0000 mm",-2.5,"")
    assert peak not in read(zero,(-2,-2))
    malformed = [zero+"1", zero[:-1], zero.replace("0,0,,0,","0,0,1,0,"),
                 table.replace("hold_lift_vertex","unknown"), table.replace(".001,1\n","nan,1\n"),
                 table.replace(".004,2","-.001,2"), table.replace(".004,2",".001,2"),
                 table.replace(".004,2",".004,4"), table.replace(".001,1\n",".001,-1\n"),
                 table.replace(".004,2",".004,"), table.replace("h,hold","h,grab")]
    for text in malformed:
        assert text not in (table,zero)
        try:
            read(text,(-2,-2))
        except ValueError:
            continue
        raise AssertionError("Accepted damaged support measurements")


def test(project):
    from pyrrha_physics.locate import Targets
    from pyrrha_physics import scene
    csv_checks(project)
    support_checks(project)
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
