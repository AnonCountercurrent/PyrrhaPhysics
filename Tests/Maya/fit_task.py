"""Verify fit/replay and explicit approval through the Maya task controller."""
from maya import cmds
from fixture import only, run
from pose_fit_test import fixture, xyz
from tasks import wait_for


def reject(callback):
    try:
        callback()
    except (RuntimeError, ValueError):
        return
    raise AssertionError("Unexpectedly accepted unsafe fit operation")


def test(project):
    from pyrrha_physics import tasks, baking
    controller = tasks.instance()
    bake, fit = controller.bake, controller.fit
    tr, mesh, parent = fixture(project)
    cloth = only("pyrCloth")

    def request():
        return baking.Request(cloth, [1, 3], target=mesh, width=64, height=64,
                              uv_set="second", denominator=2)

    def finish(phase):
        wait_for(controller, 30000)
        assert controller.phase == phase, (controller.phase, controller.message)

    def review():
        controller.inspect_poses(request())
        finish("reviewed")
        assert bake.ready() and not fit.ready()

    def begin(**settings):
        controller.fit_pose(frame=3, **settings)
        assert controller.active and controller.fitting and not controller.baking

    def unchanged():
        assert not cmds.ls(type="blendShape") and xyz(mesh)==before
        assert cmds.currentTime(q=True)==3 and selected==cmds.ls(sl=True,long=True)

    cmds.select(tr+".vtx[3]")
    selected = cmds.ls(sl=True,long=True)
    before = xyz(mesh)
    reject(begin)
    review()
    for frame in (2,1.5,True):
        reject(lambda:controller.fit_pose(frame=frame))
    for args in (dict(clearance=float("nan")), dict(maximum=0), dict(budget=10001),
                 dict(locked=[1,0]), dict(locked=[1,1]), dict(locked=[-1]),
                 dict(locked=[len(before)]), dict(locked=[True]), dict(refine=1), dict(refine=None)):
        reject(lambda:begin(**args))
    begin()
    reject(begin)
    reject(controller.start)
    reject(lambda:controller.render_poses(bake.review))
    reject(lambda:controller.inspect_poses(request()))
    controller.cancel()
    finish("cancelled")
    unchanged()
    assert bake.ready() and not fit.ready() and not fit.result
    begin(budget=.01,maximum=.01,locked=[1,2],refine=True)
    finish("rejected")
    assert not fit.ready() and fit.result["request"]["locked"]==[1,2]
    assert fit.params["schemaVersion"]==2 and "refinement" in fit.result["report"]
    assert fit.result["arrays"] is None and not (fit.folder/"points.bin").exists()
    reject(lambda:controller.install_pose(fit.token))
    unchanged()
    log = []
    def intercept():
        if controller.phase=="refitting" and not controller.cancel_pending:
            log.append(fit.token)
            controller.cancel()
    controller.changed.connect(intercept)
    begin()
    finish("cancelled")
    controller.changed.disconnect(intercept)
    assert log==[fit.token] and not fit.ready() and (fit.folder/"points.bin").is_file()
    unchanged()
    begin()
    cmds.setAttr(parent+".translateZ",.05)
    finish("failed")
    cmds.undo()
    assert not bake.ready() and not fit.ready()
    unchanged()
    review()
    begin()
    finish("fitted")
    assert fit.ready() and fit.result["accepted"] and fit.directory==fit.folder
    assert fit.params["schemaVersion"]==1 and "refinement" not in fit.result["report"]
    stale = fit.token
    reject(lambda:controller.install_pose(stale))
    cmds.currentTime(1)
    reject(lambda:fit.inspect(stale))
    cmds.currentTime(3)
    assert not fit.inspect(stale)["installed"]
    reject(lambda:controller.install_pose("a"*32))
    path = fit.folder/"fit.json"
    data = path.read_bytes()
    path.write_bytes(data+b" ")
    reject(lambda:controller.install_pose(stale))
    path.write_bytes(data)
    cmds.setAttr(parent+".translateZ",.05)
    assert not fit.ready()
    reject(lambda:controller.install_pose(stale))
    cmds.undo()
    unchanged()
    review()
    begin(refine=True)
    finish("fitted")
    assert fit.params["refinement"]=="bind-area" and "refinement" in fit.result["report"]
    token = fit.token
    stamp = bake.review
    fit.inspect(token)
    reject(lambda:controller.install_pose(stale))
    points = fit.folder/"points.bin"
    data = points.read_bytes()
    points.write_bytes(data[:-1])
    reject(lambda:controller.install_pose(token))
    unchanged()
    points.write_bytes(data)
    fit.inspect(token)
    result = controller.install_pose(token)
    assert result["installed"] and only("blendShape")==result["deformer"]
    assert controller.phase=="installed" and not fit.ready() and not bake.ready()
    reject(lambda:controller.render_poses(stamp))
    reject(lambda:controller.install_pose(token))
    cmds.undo()
    unchanged()
    review()
    begin()
    cmds.file(new=True,force=True)
    finish("failed")
    assert not fit.ready() and not bake.ready() and not cmds.ls(type="blendShape")
    print("Fit cancellation, replay, limits, changes, explicit approval and rollback passed.")


if __name__=="__main__":
    run(test)
