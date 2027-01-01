"""Entry points for the installed PyrrhaPhysics Maya module."""

from pathlib import Path

from maya import cmds

MANAGER_ICON = "pyrrhaPhysics.png"


def _module_root():
    return Path(cmds.getModulePath(moduleName="PyrrhaPhysics")).resolve()


def load_plugin():
    # Distributions share a module root. Developer builds have one root per host.
    folder = _module_root() / "plug-ins"
    host = folder / str(cmds.about(apiVersion=True) // 10000)
    if host.is_dir():
        folder = host
    cmds.loadPlugin(str(folder / "PyrrhaMaya.mll"), quiet=True)
    if not cmds.about(batch=True):
        from . import menu
        if not cmds.menu(menu.MENU, exists=True):
            menu.install()


def worker_path():
    return _module_root() / "worker" / "PyrrhaWorker.exe"
