"""Verify Maya discovers the installed module without adding source paths."""

import importlib
import os
from pathlib import Path
import subprocess
import sys

from maya import cmds, mel, standalone


def check_module(root, version, year=None):
    actual = str(cmds.about(apiVersion=True) // 10000)
    if year:
        assert actual == year, (actual, year)
    assert actual in ("2022", "2025")
    assert sys.version_info.major == 3
    project = os.environ.get("PYRRHA_TEST_PROJECT")
    if project:
        workspace = Path(project).resolve()
        if not (workspace / "workspace.mel").is_file():
            raise FileNotFoundError(workspace / "workspace.mel")
        cmds.workspace(workspace.as_posix(), openWorkspace=True)
        assert Path(cmds.workspace(query=True, rootDirectory=True)) == workspace

    # Batch Maya loads only part of the UI. Check all installed modules
    # against this interpreter even when no window is open.
    for script in (root / "scripts").rglob("*.py"):
        compile(script.read_bytes(), str(script), "exec")

    # Maya adds module scripts to sys.path during standalone initialization.
    package = importlib.import_module("pyrrha_physics")
    assert Path(package.__file__).resolve().parent == root / "scripts" / "pyrrha_physics"
    assert cmds.moduleInfo(moduleName="PyrrhaPhysics", version=True) == version

    from pyrrha_physics import _qt
    binding = "PySide6" if actual == "2025" else "PySide2"
    assert _qt.QtCore.__package__ == binding
    assert _qt.shiboken.__name__ == ("shiboken6" if actual == "2025" else "shiboken2")
    importlib.import_module("pyrrha_physics.manager")

    for _ in range(2):
        package.load_plugin()
        path = cmds.pluginInfo("PyrrhaMaya", query=True, path=True)
        assert Path(path).resolve() == root / "plug-ins" / "PyrrhaMaya.mll"
        assert cmds.pluginInfo("PyrrhaMaya", query=True, version=True) == version
        assert "pyrrha_physics_tools" in cmds.pluginInfo("PyrrhaMaya", query=True, command=True)
        try:
            cmds.pyrrha_physics_tools()
        except RuntimeError:
            pass
        else:
            raise AssertionError("Manager command must reject standalone sessions")
        cmds.unloadPlugin("PyrrhaMaya")
        assert not cmds.pluginInfo("PyrrhaMaya", query=True, loaded=True)
        assert not mel.eval('exists "pyrrha_physics_tools"')

    worker = package.worker_path()
    assert worker == root / "worker" / "PyrrhaWorker.exe"
    output = subprocess.check_output([str(worker), "--version"], timeout=10)
    assert output.decode().strip() == "PyrrhaWorker " + version


if __name__ == "__main__":
    standalone.initialize(name="python")
    try:
        check_module(Path(sys.argv[1]).resolve(), *sys.argv[2:])
    finally:
        standalone.uninitialize()
