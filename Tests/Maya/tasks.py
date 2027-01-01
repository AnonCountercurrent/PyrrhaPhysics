from maya import cmds
from fixture import expect_error, only, run, swatch


def wait_for(controller, timeout_ms=10000):
    from pyrrha_physics._qt import QtCore
    if not controller.active:
        return
    loop = QtCore.QEventLoop()
    controller.ended.connect(loop.quit)
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)
    loop.exec_()
    assert not controller.active, "Task timed out"


def test(project):
    from pyrrha_physics import tasks
    swatch()
    cmds.pyrCreateCloth()
    controller = tasks.instance()
    missing = tasks.runtime.location
    tasks.runtime.location = lambda: project / "missing-runtime"
    expect_error(lambda: controller.start(physics=True))
    assert not controller.active and controller.directory is None
    tasks.runtime.location = missing
    controller.start()
    expect_error(controller.start)
    controller.cancel()
    assert not (controller.directory / "job.json").exists()
    assert controller.phase == "cancelled"

    real_worker = tasks.worker_path
    tasks.worker_path = lambda: project / "missing.exe"
    controller.start()
    wait_for(controller)
    assert controller.phase == "failed" and controller.message
    tasks.worker_path = real_worker

    controller.start()
    wait_for(controller)
    assert controller.phase == "complete", controller.message
    assert not cmds.getAttr(only("pyrCache") + ".manifestPath")
    previous = controller.directory
    assert (previous / "result.json").is_file()

    controller.start(compare=True)
    wait_for(controller)
    assert controller.phase == "checked"
    assert controller.fingerprint == tasks.scene.read_json(previous / "job.json")["inputHash"]

    manifest = "cache/pyrrha/{}/result.json".format(previous.name)
    cmds.pyrAttachCache(manifest)

    def interrupt_worker():
        if controller.phase == "starting" and controller.process is not None:
            controller.process.kill()

    controller.changed.connect(interrupt_worker)
    controller.start()
    wait_for(controller)
    controller.changed.disconnect(interrupt_worker)
    assert controller.phase == "failed", controller.phase
    assert not (controller.directory / "result.json").exists()
    assert cmds.getAttr(only("pyrCache") + ".manifestPath") == manifest
    assert cmds.getAttr(only("pyrCache") + ".outStatus") == "cache"

    def change_scene():
        if controller.phase == "starting":
            cmds.file(new=True, force=True)
            cmds.currentTime(17)

    controller.changed.connect(change_scene)
    controller.start()
    wait_for(controller)
    assert controller.phase == "complete", controller.message
    assert not cmds.ls(type="pyrCloth") and cmds.currentTime(q=True) == 17
    assert (previous / "result.json").is_file()


if __name__ == "__main__":
    run(test)
