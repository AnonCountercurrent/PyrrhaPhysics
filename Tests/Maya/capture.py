import json
from pathlib import Path
import struct
import subprocess

from maya import cmds
from fixture import expect_error, only, run, swatch


def test(project):
    import pyrrha_physics
    transform, source = swatch()
    cmds.pyrCreateCloth()
    solver = only("pyrSolver")
    info = cmds.pyrValidate()
    assert info[1:3] == ["4", "2"], info
    assert info[4:6] == ["1", "3"], info
    cmds.select(transform)
    cmds.currentTime(2)
    cmds.pyrCapture(begin="sample")
    expect_error(lambda: cmds.pyrCapture(begin="duplicate"))
    for n in (1, 2, 3):
        assert cmds.pyrCapture(sample=True) == n
    manifest = Path(cmds.pyrCapture(finish=True))
    assert manifest.samefile(project / "cache/pyrrha/sample/job.json")
    assert cmds.currentTime(q=True) == 2 and cmds.ls(sl=True) == [transform]
    assert json.loads(manifest.read_bytes())["clothId"] == info[0]
    data = (manifest.parent / "input/samples.bin").read_bytes()
    for offset, y in enumerate([10, 23, 30]):
        assert abs(struct.unpack_from("<f", data, offset*48 + 4)[0] * 100 - y) < 0.0001
    subprocess.run([str(pyrrha_physics.worker_path()), "run", "--job", str(manifest)], check=True)
    assert (manifest.parent / "result.json").is_file()
    assert not cmds.getAttr(only("pyrCache") + ".enabled")
    cmds.pyrCapture(begin="stopped")
    cmds.pyrCapture(sample=True)
    cmds.select(clear=True)
    cmds.pyrCapture(abort=True)
    assert cmds.currentTime(q=True) == 2 and cmds.ls(sl=True) == [transform]
    for name, change in [
        ("range", lambda: cmds.setAttr(solver + ".endFrame", 4)),
        ("edit", lambda: cmds.setAttr(transform + ".translateX", 7)),
        ("keys", lambda: cmds.setKeyframe(transform + ".translateY", time=3, value=99)),
        ("disconnect", lambda: cmds.disconnectAttr(source + ".outMesh", only("pyrCloth") + ".inMesh")),
    ]:
        cmds.pyrCapture(begin=name)
        cmds.pyrCapture(sample=True)
        change()
        expect_error(lambda: cmds.pyrCapture(sample=True))
        assert cmds.currentTime(q=True) == 2
        assert not (manifest.parent.parent / name / "job.json").exists()
    expect_error(cmds.pyrValidate)
    swatch()
    cmds.pyrCreateCloth()
    cmds.pyrCapture(begin="old")
    cmds.pyrCapture(sample=True)
    cmds.file(new=True, force=True)
    cmds.currentTime(19)
    expect_error(lambda: cmds.pyrCapture(sample=True))
    assert cmds.currentTime(q=True) == 19
    assert not (manifest.parent.parent / "old/job.json").exists()


if __name__ == "__main__":
    run(test)
