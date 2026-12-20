"""Keep a pose review tied to its capture and the foreground task owner."""
import json
from maya import cmds
from fixture import expect_error, only, run
from pose_test import solve, target
from sequence_test import same_scene
from tasks import wait_for


def test(project):
    from pyrrha_physics import tasks, baking

    manifest = solve(project)
    before = manifest.read_bytes()
    controller = tasks.instance()
    bake = controller.bake
    cloth = only("pyrCloth")
    cache = only("pyrCache")
    tr, mesh, group = target()
    cmds.currentTime(2.5)
    cmds.select(mesh + ".vtx[1:3]")
    state = same_scene()
    frames = [1, 3, 5]

    def request(size=128):
        return baking.Request(cloth, frames, target=mesh, width=size, height=size, uv_set="second")

    def inspect(size=128):
        controller.inspect_poses(request(size))
        wait_for(controller, 30000)
        assert controller.phase == "reviewed" and bake.ready(), (bake.phase, bake.message)
        assert not (bake.snapshot.parent / "textures").exists()
        assert controller.directory == bake.snapshot.parent
        assert bake.report["capture"]["frames"] == frames
        assert bake.report["mapping"]["covered"] == size*size
        assert bake.review and bake.batch is None

    controller.inspect_poses(request())
    expect_error(controller.start)
    expect_error(lambda: controller.inspect_poses(request()))
    assert controller.phase == "capture" and controller.baking and not controller.exporting
    controller.cancel()
    assert not controller.active and controller.phase == "cancelled"
    root = project / "data" / "pyrrha" / "bakes"
    assert not list(root.iterdir())
    inspect()
    assert state == same_scene()
    stamp = bake.review
    expect_error(lambda: controller.render_poses("0"*64))
    assert bake.ready()
    cmds.setAttr(cache + ".enabled", False)
    expect_error(lambda: controller.render_poses(stamp))
    cmds.undo()
    assert not bake.ready()
    inspect()
    expect_error(lambda: controller.render_poses(stamp))
    cmds.setAttr(group + ".translateZ", .2)
    expect_error(lambda: controller.render_poses(bake.review))
    cmds.undo()
    inspect()
    corrupted = bake.snapshot.parent / "poses.bin"
    with corrupted.open("r+b") as stream:
        stream.seek(-1, 2)
        data = stream.read(1)
        stream.seek(-1, 2)
        stream.write(bytes([data[0] ^ 1]))
    controller.render_poses(bake.review)
    wait_for(controller)
    assert controller.phase == "failed" and not bake.ready()
    assert not (bake.snapshot.parent / "textures").exists()

    inspect(1024)
    review = bake.review
    def cancel():
        if controller.phase == "rendering" and controller.completed == 1 and not controller.cancel_pending:
            controller.cancel()

    controller.changed.connect(cancel)
    controller.render_poses(review)
    expect_error(controller.start)
    wait_for(controller, 30000)
    controller.changed.disconnect(cancel)
    assert controller.phase == "cancelled" and bake.ready(), (controller.phase, bake.message)
    assert not (bake.snapshot.parent / "textures").exists()
    controller.render_poses(review)
    wait_for(controller, 30000)
    assert controller.phase == "baked", (controller.phase, controller.message)
    assert controller.directory == bake.output and not bake.ready()
    batch = json.loads((bake.output / "batch.json").read_bytes())
    assert batch["reviewSha256"] == review
    assert (bake.output / "batch.sha256").read_text().strip() == bake.batch
    assert all((bake.output / item["directory"] / "normal.png").is_file() for item in batch["poses"])
    expect_error(lambda: controller.render_poses(review))
    old = bake.output
    controller.inspect_poses(request())
    cmds.file(new=True, force=True)
    wait_for(controller)
    assert controller.phase == "failed" and not bake.ready()
    assert (old / "batch.json").is_file()
    cmds.file(new=True, force=True)
    assert manifest.read_bytes() == before
    print("Independent bake lifecycle passed")


if __name__ == "__main__":
    run(test)
