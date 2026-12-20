"""Exercise atlas publication and mixing through Maya without a CUDA solve."""
from dataclasses import replace

from maya import cmds
from fixture import maya_directory, only, run
from pose_fit_test import fixture, xyz
from tasks import wait_for


def reject(fn):
    try:
        fn()
    except (RuntimeError, ValueError, OSError):
        return
    raise AssertionError("Invalid atlas operation was accepted")


def bake_pair(project, prepared=None):
    from pyrrha_physics import baking, tasks, atlas
    tr, mesh, _ = prepared or fixture(project)
    controller = tasks.instance()
    cmds.select(tr + ".vtx[3]")
    request = baking.Request(only("pyrCloth"), [1, 3], target=mesh, width=64, height=64,
                             uv_set="second", denominator=2)
    controller.inspect_poses(request)
    wait_for(controller)
    assert controller.phase == "reviewed", controller.message
    controller.render_poses(controller.bake.review)
    wait_for(controller)
    assert controller.phase == "baked", controller.message
    return mesh, atlas.candidates(project.resolve(), controller.bake.snapshot.parent.name)


def test(project):
    from pyrrha_physics import baking, tasks, atlas
    controller = tasks.instance()
    job = controller.atlas
    mesh, (a, b) = bake_pair(project)
    db = atlas.catalog()
    assert db.poses == (a, b) and not db.skipped and not db.atlases
    assert a.frame == 1 and b.frame == 3 and a.uv == "second" and b.covered == 4096
    assert a.shape == cmds.ls(mesh, uuid=True)[0]
    selected, before = cmds.ls(sl=True, long=True), xyz(mesh)
    nodes = set(cmds.ls(uuid=True))

    def finish(phase):
        wait_for(controller, 30000)
        assert controller.is_atlas and controller.phase == phase, (controller.phase, controller.message)
        assert not controller.active and controller.directory == job.directory

    def unchanged():
        assert selected == cmds.ls(sl=True, long=True)
        assert nodes == set(cmds.ls(uuid=True))
        assert cmds.currentTime(q=True) == 3 and xyz(mesh) == before

    for bad in (a, replace(b, project=project.parent), replace(b, uv="other"), replace(b, bits=8),
                replace(b, nodes=a.nodes[::-1]), replace(b, layout="0"*64), replace(b, contested=1)):
        reject(lambda: atlas.Selection([(a, "A"), (bad, "B")]))
    for label in ("", "A", " New", "test\n", "a/b", "abc\\x", "线"*43):
        reject(lambda: atlas.Selection([(a, "A"), (b, label)]))
    pair = [(a, "中立"), (b, "弯曲")]
    for weights in ([], [1, 1]*a.vertices, [-1, 2]*a.vertices, [0, True]*a.vertices):
        reject(lambda: atlas.Selection(pair, ("根部", "袖口"), weights))
    source = atlas.Selection(pair, ("根部", "袖口"), [.25, .75]*a.vertices)
    pair.reverse()
    assert source.poses[0][0] == a
    saved = controller.bake.output / "frame-1" / "normal.png"
    original = saved.read_bytes()
    saved.write_bytes(b"")
    assert not atlas.catalog().poses
    saved.write_bytes(original)
    batch = controller.bake.output / "batch.json"
    data = batch.read_bytes()
    batch.write_bytes(data + b" ")
    db = atlas.catalog()
    assert not db.poses and len(db.skipped) == 1
    reject(lambda: controller.inspect_atlas(source))
    batch.write_bytes(data)
    controller.inspect_atlas(source)
    reject(controller.start)
    reject(lambda: controller.inspect_atlas(source))
    reject(lambda: controller.render_poses(controller.bake.review))
    controller.cancel()
    finish("cancelled")
    assert not job.ready()
    unchanged()
    actual = baking.executable
    try:
        baking.executable = lambda: str(project / "missing.exe")
        controller.inspect_atlas(source)
        finish("failed")
    finally:
        baking.executable = actual
    controller.inspect_atlas(source)
    finish("atlasReview")
    assert job.ready() and job.report["covered"] == 4096 and not job.report["distinctNodes"]
    reject(lambda: controller.publish_atlas("0"*64))
    data = job.input.read_bytes()
    job.input.write_bytes(data + b" ")
    reject(lambda: controller.publish_atlas(job.review))
    job.input.write_bytes(data)
    approval = job.review
    controller.publish_atlas(approval)
    finish("atlasPublished")
    assert not job.ready() and job.can_mix(job.verified)
    ref = job.verified
    assert ref.poses == ("中立", "弯曲") and atlas.catalog().atlases == (ref,)
    reject(lambda: controller.publish_atlas(approval))
    reject(lambda: controller.verify_atlas(replace(ref, stamp="0"*64)))
    reject(lambda: controller.verify_atlas(replace(ref, poses=ref.poses[::-1])))
    reject(lambda: controller.verify_atlas(replace(ref, id="..")))
    for samples in ([], [(True, [[0], [0]])], [(1, [[0]])], [(0, [[1, 0], [1, 0]])],
                    [(2, [[1], [0]]), (2, [[0], [1]])], [(2**31, [[1], [1]])],
                    [(1, [[float("nan")], [0]])], [(1, [[17], [1]])], [(1, [[True], [0]])]):
        reject(lambda: atlas.Mix(ref, samples))
    rows = [[0], [1]]
    mix = atlas.Mix(ref, [(-2, [[0], [0]]), (1, rows), (5, [[1], [1]])])
    rows[1][0] = 9999
    controller.mix_atlas(mix)
    controller.cancel()
    finish("cancelled")
    assert not (job.directory / "textures").exists() and job.can_mix(ref)
    controller.mix_atlas(mix)
    finish("mixed")
    out = job.mixed
    assert job.report["outputs"][0]["normal"]["decodedSha256"] == ref.check()["report"]["poses"][0]["normalSha256"]
    assert job.report["request"]["samples"][1]["coefficients"] == [[0], [1]]
    assert job.report["version"] == 2
    assert [(o["frame"], o["fileFrame"]) for o in job.report["outputs"]] == [(-2, 1), (1, 2), (5, 3)]
    assert job.report["outputs"][0]["normal"]["path"] == "normal.0001.png"
    png = job.directory / job.report["outputs"][1]["normal"]["path"]
    raw = png.read_bytes()
    png.write_bytes(raw[:-19])
    controller.verify_mix(out)
    finish("failed")
    png.write_bytes(raw)
    controller.verify_mix(out)
    finish("mixVerified")
    assert job.mixed == out and job.can_mix(ref)
    unchanged()

    alternative = project.parent / "Other"
    alternative.mkdir()
    (alternative / "workspace.mel").write_bytes((project / "workspace.mel").read_bytes())
    controller.verify_atlas(ref)
    maya_directory(alternative)
    finish("detached")
    assert not job.can_mix(ref)
    reject(lambda: controller.verify_atlas(ref))
    reject(lambda: controller.inspect_atlas(source))
    maya_directory(project)
    controller.inspect_atlas(source)
    finish("atlasReview")
    approval = job.review
    cmds.file(new=True, force=True)
    reject(lambda: controller.publish_atlas(approval))
    controller.verify_atlas(ref)
    cmds.file(new=True, force=True)
    finish("detached")
    reject(lambda: controller.mix_atlas(mix))
    controller.verify_atlas(ref)
    finish("atlasVerified")
    assert job.can_mix(ref) and not cmds.ls(type="file")
    packet = ref.path.parent / "layers.bin"
    data = packet.read_bytes()
    packet.write_bytes(data[:-1])
    assert not atlas.catalog().atlases
    reject(lambda: controller.verify_atlas(ref))
    packet.write_bytes(b"x" + data[1:])
    controller.verify_atlas(ref)
    finish("failed")
    reject(lambda: controller.mix_atlas(mix))
    packet.write_bytes(data)
    controller.verify_atlas(ref)
    finish("atlasVerified")
    verify_paths(controller, ref)
    print("Verified atlas tasks, offline mixing, integrity, scene changes, recovery and receipts.")


def verify_paths(controller, ref):
    from maya import OpenMaya as om, OpenMayaRender as render
    from pathlib import Path
    from pyrrha_physics import atlas
    times = [-14, -1, 0, 1, 4, 7, 9, 10, 11, 14, 10001, 24001]
    controller.mix_atlas(atlas.Mix(ref, [(t, [[i/12.], [0]]) for i, t in enumerate(times)]))
    wait_for(controller)
    assert controller.phase == "mixed", controller.message
    job = controller.atlas
    node = cmds.shadingNode("file", asTexture=True)
    relative, mapping = job.mixed.sequence()
    assert not relative.is_absolute() and mapping == tuple(zip(times, range(1, len(times)+1)))
    cmds.setAttr(node+".fileTextureName", relative.as_posix(), type="string")
    cmds.setAttr(node+".useFrameExtension", True)
    items = om.MSelectionList()
    items.add(node)
    obj = om.MObject()
    items.getDependNode(0, obj)
    for time, extension in mapping:
        cmds.setKeyframe(node+".frameExtension", time=time, value=extension,
                         inTangentType="linear", outTangentType="step")
    for k in list(range(len(times)))+list(reversed(range(len(times))))+[1, 10, 0]:
        cmds.currentTime(times[k])
        record = job.report["outputs"][k]
        actual = render.MRenderUtil.exactFileTextureName(obj)
        assert actual and Path(actual).samefile(job.directory/record["normal"]["path"]), (times[k], actual)
    cmds.delete(node)


if __name__ == "__main__":
    run(test)
