"""Motion reports may be read without changing Maya time, selection or attachment."""
from copy import deepcopy

from maya import cmds

from fixture import run, only, output, swatch
from playback import diagnostic


def refuse(operation):
    try:
        operation()
    except (ValueError, RuntimeError):
        return
    raise AssertionError("Unsafe operation accepted")


def run_review(source,request,cancel=False):
    from pyrrha_physics._qt import QtCore
    from pyrrha_physics.motion_run import Review, _live
    results = []
    loop = QtCore.QEventLoop()
    task = Review(source,request)
    def finished(*args):
        results.append(args)
        loop.quit()
    task.finished.connect(finished)
    timeout = QtCore.QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    timeout.start(15000)
    task.start()
    if cancel:
        task.cancel()
    if not results:
        loop.exec_()
    timeout.stop()
    assert len(results)==1 and not task.active and task not in _live
    assert not task.marker.parent.exists()
    return results[0]


def test(project):
    from pyrrha_physics.motion import Source
    from pyrrha_physics.motion_run import verify_report
    refuse(Source)
    transform,mesh = swatch()
    cmds.pyrCreateCloth()
    cache = only("pyrCache")
    refuse(Source)
    first,second = diagnostic("first"),diagnostic("second")
    cmds.pyrAttachCache(first)
    cmds.currentTime(2)
    shape = output()
    source = Source()
    limits = (.2,1.,1.)
    def options(select=True):
        return source.request(1,3,1,limits,select)
    for invalid in [(1,4,1,limits),(1,2,2,limits),(1,3,1,(1.,0.,1.))]:
        refuse(lambda:source.request(*invalid,False))
    for selection in [[],[transform],[shape+".f[0]"],[shape+".e[0]"]]:
        if selection:
            cmds.select(selection,replace=True)
        else:
            cmds.select(clear=True)
        refuse(options)
    other = cmds.polyPlane()[0]
    cmds.select([shape+".vtx[1]",other+".vtx[3]"],replace=True)
    refuse(options)
    cmds.select(shape+".vtx[1:3]",replace=True)
    request = options()
    assert request["vertices"]==[1,2,3]
    previous = cmds.ls(sl=True,long=True)
    err,report = run_review(source,request)
    assert not err and report["whole"]["vertices"]==4,err
    assert report["selection"]["vertices"]==3
    assert report["whole"]["worst"]["vertex"]==0
    assert report["selection"]["worst"]["vertex"]!=0
    drift = report["selection"]["fromFirst"]
    assert drift["reference"]==source.start and drift["peak"]["vertex"] in request["vertices"]
    assert drift["endP95Mm"]<=drift["maxP95Mm"]<=drift["peak"]["mm"]
    for bad in (dict(reference=source.start+1),dict(endP95Mm=float("nan")),
                dict(p95Frame=source.end+1),dict(maxP95Mm=drift["peak"]["mm"]+1),
                dict(peak=dict(drift["peak"],vertex=0)),dict(drop=dict(drift["peak"],mm=-1.))):
        wrong = deepcopy(report)
        wrong["selection"]["fromFirst"].update(bad)
        refuse(lambda:verify_report(source,request,wrong))
    for bad in (dict(jobId="other"),dict(outputHash="a"*64),dict(selection=None),
                dict(intervals=2),dict(whole={})):
        refuse(lambda:verify_report(source,request,dict(report,**bad)))
    wrong = deepcopy(report)
    wrong["selection"]["worst"]["vertex"] = 0
    refuse(lambda:verify_report(source,request,wrong))
    no_set = options(False)
    err,all_points = run_review(source,no_set)
    assert not err and all_points["selection"] is None and all_points["whole"]==report["whole"]
    err,result = run_review(source,no_set,True)
    assert result is None and "取消" in err
    err,result = run_review(source,dict(no_set,outputHash="0"*64))
    assert result is None and err
    assert cmds.ls(sl=True,long=True)==previous and cmds.currentTime(q=True)==2
    refuse(lambda:source.locate(3,4))
    refuse(lambda:source.locate(4,0))
    assert cmds.ls(sl=True,long=True)==previous and cmds.currentTime(q=True)==2
    source.locate(3,0)
    assert cmds.currentTime(q=True)==3 and options()["vertices"]==[0]
    source.locate(1)
    assert cmds.currentTime(q=True)==1 and options()["vertices"]==[0]
    cmds.rename(transform,"Moved")
    source.verify()
    cmds.setAttr(cache+".enabled",False)
    refuse(lambda:source.locate(3,1))
    assert not source.current() and cmds.currentTime(q=True)==1
    cmds.setAttr(cache+".enabled",True)
    cmds.currentUnit(time="ntsc",updateAnimation=False)
    assert not source.current()
    cmds.currentUnit(time="film",updateAnimation=False)
    source.verify()
    cmds.pyrAttachCache(second)
    assert not source.current()
    refuse(source.verify)
    source = Source()
    saved = (project/"mounted.mb").as_posix()
    cmds.file(rename=saved)
    cmds.file(save=True,type="mayaBinary")
    cmds.file(saved,open=True,force=True)
    assert not source.current()
    refuse(lambda:source.locate(2,0))
    source = Source()
    path = project/second
    path.write_bytes(path.read_bytes()+b" ")
    assert not source.current()
    refuse(source.verify)


if __name__=="__main__":
    run(test)
