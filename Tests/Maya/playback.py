import json
from pathlib import Path
import struct
import subprocess

from maya import cmds
from fixture import expect_error, height, only, output, run, swatch


def diagnostic(name):
    import pyrrha_physics
    info = cmds.pyrValidate()
    cmds.pyrCapture(begin=name)
    for _ in range(int(info[5]) - int(info[4]) + 1):
        cmds.pyrCapture(sample=True)
    job = Path(cmds.pyrCapture(finish=True))
    subprocess.run([str(pyrrha_physics.worker_path()), "run", "--job", str(job)], check=True)
    return "cache/pyrrha/{}/result.json".format(name)


def verify():
    cache = only("pyrCache")
    result = output()
    for frame, expected in ((3, 32), (1, 10), (2, 24), (2, 24), (2.9, 24)):
        value = height(result, frame)
        status = cmds.getAttr(cache + ".outStatus")
        assert status == "cache", (frame, value, status)
        assert abs(value - expected) < 0.0001, (frame, value, expected)
        assert abs(height(result, frame, 1) - (11 * int(frame) - 1)) < 0.0001
    assert abs(height(result, 4) - 30) < 0.0001
    assert "range" in cmds.getAttr(cache + ".outStatus")
    cmds.setAttr(cache + ".enabled", False)
    assert abs(height(result, 2) - 23) < 0.0001
    cmds.setAttr(cache + ".enabled", True)
    assert abs(height(result, 2) - 24) < 0.0001


def test(project):
    transform, source = swatch()
    cmds.pyrCreateCloth()
    cache = only("pyrCache")
    def compare():
        cmds.pyrCapture(compare=True)
        for _ in range(3):
            cmds.pyrCapture(sample=True)
        return cmds.pyrCapture(finish=True)

    first = diagnostic("one")
    fingerprint = json.loads((project / first).read_bytes())["inputHash"]
    assert compare() == fingerprint
    assert not cmds.getAttr(cache + ".enabled")
    assert cmds.pyrAttachCache(first) == "one"
    assert cmds.getAttr(cache + ".manifestPath") == first
    cmds.undo()
    assert not cmds.getAttr(cache + ".enabled")
    cmds.redo()
    assert cmds.polyEvaluate(output(), uvcoord=True) == cmds.polyEvaluate(source, uvcoord=True)
    for mode in ("off", "parallel"):
        cmds.evaluationManager(mode=mode)
        verify()
    for suffix, kind in [("ma", "mayaAscii"), ("mb", "mayaBinary")]:
        path = (project / ("playback." + suffix)).as_posix()
        cmds.file(rename=path)
        cmds.file(save=True, type=kind)
        cmds.file(new=True, force=True)
        cmds.file(path, open=True, force=True)
        verify()
    assert len(list((project / "cache/pyrrha").iterdir())) == 1

    cmds.setKeyframe(transform + ".translateY", time=2, value=40)
    assert compare() != fingerprint
    second = diagnostic("two")
    assert abs(height(output(), 2) - 24) < 0.0001
    cmds.pyrAttachCache(second)
    assert abs(height(output(), 2) - 44) < 0.0001
    cmds.pyrAttachCache(first)
    assert abs(height(output(), 2) - 24) < 0.0001
    expect_error(lambda: cmds.pyrAttachCache("../" + first))
    assert cmds.getAttr(cache + ".manifestPath") == first
    manifest = project / second
    metadata = json.loads(manifest.read_bytes())
    for key in ("clothId", "topologyHash", "outputHash"):
        manifest.write_text(json.dumps(dict(metadata, **{key: "a" * 64})))
        expect_error(lambda: cmds.pyrAttachCache(second))
        assert cmds.getAttr(cache + ".manifestPath") == first
    manifest.write_text(json.dumps(metadata))
    data_file = (project / first).parent / "output/positions.bin"
    data = data_file.read_bytes()
    assert len(data) == 144
    for payload in (data[:52] + struct.pack("<f", 8) + data[56:], data[:-1], None):
        if payload is None:
            data_file.unlink()
        else:
            data_file.write_bytes(payload)
        cmds.currentTime(1)
        assert abs(height(output(), 2) - 43) < 0.0001
        assert cmds.getAttr(cache + ".outStatus").startswith("input:")
        expect_error(lambda: cmds.pyrAttachCache(first))
    data_file.write_bytes(data)
    cmds.currentTime(1)
    assert abs(height(output(), 2) - 24) < 0.0001
    # Reversing the order of face vertices keeps the point count fixed.
    cmds.polyNormal(source, normalMode=0, constructionHistory=True)
    assert cmds.polyEvaluate(source, vertex=True) == 4
    expect_error(lambda: cmds.pyrAttachCache(first))
    assert "topology" in cmds.getAttr(cache + ".outStatus")

    swatch()
    cmds.pyrCreateCloth()
    solver = only("pyrSolver")
    cmds.setAttr(solver + ".startFrame", -3)
    cmds.setAttr(solver + ".endFrame", -1)
    cmds.pyrAttachCache(diagnostic("negative"))
    assert abs(height(output(), -1.2) - 11) < 0.0001


if __name__ == "__main__":
    run(test)
