"""UI-independent capture locking, scene changes and isolated verification."""
from maya import cmds

from fixture import expect_error,only,run,swatch
from playback import diagnostic
from sequence_test import same_scene
from tasks import wait_for
from wrap import make_target


def test(project):
    from pyrrha_physics import tasks,delivery
    from pyrrha_physics.delivery import Request
    from pyrrha_sequence import Sequence
    controller = tasks.instance()
    out = controller.delivery
    swatch()
    cloth = cmds.pyrCreateCloth()
    expect_error(lambda:Request(cloth))
    first = diagnostic("a")
    second = diagnostic("b")
    cmds.pyrAttachCache(first)
    request = Request(cloth)
    cmds.pyrAttachCache(second)
    expect_error(lambda:controller.start_export(request))
    assert not out.active and not request.watch.ids
    cmds.pyrAttachCache(first)
    request = Request(cloth)
    controller.start(compare=True)
    expect_error(lambda:controller.start_export(request))
    controller.cancel()
    request.close()

    request = Request(cloth)
    controller.start_export(request)
    expect_error(controller.start)
    expect_error(lambda:controller.start_export(request))
    assert controller.active and controller.phase=="capture"
    controller.cancel()
    assert controller.phase=="cancelled" and not controller.active
    assert not out.sequence and not out.package
    assert not list((project/"data/pyrrha/sequences").glob("[0-9a-f]*"))
    expect_error(lambda:controller.start_export(request))

    before = same_scene()
    controller.start_export(Request(cloth,alembic=False))
    wait_for(controller)
    assert controller.phase=="exported",controller.message
    original = out.sequence
    assert original.is_file() and not out.package
    assert Sequence(original).info["source"]["jobId"]=="a"
    assert same_scene()==before

    _,mesh,_ = make_target()
    cmds.select(mesh)
    wrap = cmds.pyrBindWrap(cloth=cloth)
    expect_error(lambda:Request(wrap))
    stale = Request(wrap,allow_unchecked=True)
    cmds.setAttr(wrap+".envelope",0.8)
    expect_error(lambda:controller.start_export(stale))
    cmds.setAttr(wrap+".envelope",1.0)

    args = dict(allow_unchecked=True,include_bind_pose=True,space="object",start=2,end=3)
    before = same_scene()
    controller.start_export(Request(wrap,**args))
    wait_for(controller,45000)
    assert controller.phase=="exported",controller.message
    assert out.package.is_dir() and out.receipt["worldErrorMm"]<=0.001
    assert "gapLowerMm" not in out.receipt and out.sequence!=original
    seq = Sequence(out.sequence)
    assert seq.info["target"]["wrapId"]==cmds.ls(wrap,uuid=True)[0]
    assert list(seq.frames)==[2,3] and seq.bind_pose() and seq.info["space"]=="object"
    assert same_scene()==before
    saved = out.package

    def abort():
        if controller.phase=="exchange" and not controller.cancel_pending:
            controller.cancel()

    controller.changed.connect(abort)
    controller.start_export(Request(cloth))
    wait_for(controller,45000)
    controller.changed.disconnect(abort)
    assert controller.phase=="cancelled",controller.message
    assert out.sequence.is_file() and not out.package and not out.worker.output.exists()

    # Interpreter launch fails after a valid preflight and a full capture.
    request = Request(cloth)
    real = delivery.mayapy
    delivery.mayapy = lambda:str(project/"no-mayapy.exe")
    try:
        controller.start_export(request)
        wait_for(controller)
    finally:
        delivery.mayapy = real
    assert controller.phase=="failed" and out.sequence.is_file() and not out.package
    assert original.is_file() and saved.is_dir() and not out.worker.output.exists()
    assert same_scene()==before

    controller.start_export(Request(cloth))
    cmds.file(new=True,force=True)
    cmds.currentTime(11)
    wait_for(controller)
    assert controller.phase=="failed"
    assert not out.sequence and not out.package
    assert not cmds.ls(type="pyrCache") and cmds.currentTime(q=True)==11

    # Once the portable files exist the verifier is independent of the scene.
    swatch()
    cloth = cmds.pyrCreateCloth()
    cmds.pyrAttachCache(diagnostic("c"))

    def leave():
        if controller.phase=="exchange" and cmds.ls(type="pyrCache"):
            assert only("pyrCache")
            cmds.file(new=True,force=True)
            cmds.currentTime(14)

    controller.changed.connect(leave)
    controller.start_export(Request(cloth))
    wait_for(controller,45000)
    controller.changed.disconnect(leave)
    assert controller.phase=="exported",controller.message
    assert out.package.is_dir() and Sequence(out.sequence).info["source"]["jobId"]=="c"
    assert not cmds.ls(type="pyrCache") and cmds.currentTime(q=True)==14
    assert saved.is_dir() and original.is_file()


if __name__=="__main__":
    run(test)
