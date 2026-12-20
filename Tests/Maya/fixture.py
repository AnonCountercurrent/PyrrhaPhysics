"""Disposable Maya projects and deterministic geometry shared by integration tests."""
from pathlib import Path
import os
import tempfile

from maya import cmds, standalone


def maya_directory(path):
    try:
        cmds.workspace(path.as_posix(), openWorkspace=True)
        return path
    except RuntimeError:
        if os.name != "nt":
            raise
        # Maya 2022 may use a different code page than the Windows ANSI APIs.
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(path.parent), buf, len(buf))
        if not 0 < size < len(buf):
            raise
        alias = Path(buf.value) / path.name
        assert alias.samefile(path)
        cmds.workspace(alias.as_posix(), openWorkspace=True)
        print("Maya project uses the short path alias of", path.parent)
        return alias


def run(test):
    standalone.initialize(name="python")
    try:
        import pyrrha_physics
        pyrrha_physics.load_plugin()
        base = os.environ.get("PYRRHA_TEST_PROJECT")
        directory = Path(base) / "data" if base else None
        if directory:
            directory.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="Pyrrha 场景 ", dir=str(directory) if directory else None) as tmp:
            project = Path(tmp) / "Maya Project"
            project.mkdir()
            (project / "workspace.mel").write_text('//Maya 2022 Project Definition\n\nworkspace -bw "default";\nworkspace -fr "scene" "scenes";\n')
            project = maya_directory(project)
            try:
                test(project)
            finally:
                cmds.pyrCapture(abort=True)
                cmds.file(new=True, force=True)
                os.chdir(str(Path(base or tmp).parent))
    finally:
        standalone.uninitialize()


def expect_error(fn):
    try:
        fn()
    except RuntimeError:
        return
    raise AssertionError("Invalid operation succeeded")


def swatch():
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", time="film")
    cmds.playbackOptions(minTime=1, maxTime=3)
    transform = cmds.polyPlane(name="cloth", sx=1, sy=1, w=10, h=10)[0]
    cmds.polyTriangulate(transform, constructionHistory=True)
    shape = cmds.listRelatives(transform, shapes=True, noIntermediate=True)[0]
    for frame, height in enumerate((0, 3, 0), 1):
        cmds.setKeyframe(transform + ".translateY", time=frame, value=frame * 10)
        cmds.setKeyframe(shape + ".pnts[0].pnty", time=frame, value=height)
    cmds.currentTime(2)
    cmds.select(transform)
    return transform, shape


def only(kind):
    nodes = cmds.ls(type=kind)
    assert len(nodes) == 1, (kind, nodes)
    return nodes[0]


def output():
    return cmds.listConnections(only("pyrCache") + ".resultShape", destination=False, source=True, shapes=True)[0]


def height(shape, frame, vertex=0):
    cmds.currentTime(frame)
    return cmds.pointPosition("{}.vtx[{}]".format(shape, vertex), world=True)[1]
