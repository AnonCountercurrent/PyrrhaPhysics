"""Isolated mayapy windows. Initialize a QApplication before Maya's QGuiApplication."""
import os
import sys
import time

from maya import cmds
import fixture

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.argv[3] == "2025":
    from PySide6 import QtWidgets
else:
    from PySide2 import QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def tick(done=lambda: True):
    end = time.monotonic()+30
    while True:
        app.processEvents()
        if done():
            break
        if time.monotonic() >= end:
            raise RuntimeError("Preview did not complete")
        time.sleep(.005)
    app.processEvents()


def state():
    return (cmds.currentTime(q=True), cmds.ls(sl=True, long=True), cmds.file(q=True, modified=True),
            cmds.undoInfo(q=True, undoName=True), cmds.undoInfo(q=True, redoName=True),
            sorted(cmds.ls(uuid=True)),
            sorted((c, cmds.getAttr(c+".manifestPath"), cmds.getAttr(c+".enabled"),
                    sorted(cmds.listConnections(c, plugs=True, connections=True) or []))
                   for c in cmds.ls(type="pyrCache")))


def languages(dialog, check):
    from pyrrha_physics import i18n
    from pyrrha_physics._qt import QtCore
    for code in i18n.LANGUAGES:
        i18n.set_language(code)
        for width in (425, 915):
            dialog.resize(width, 620)
            tick()
            assert dialog.width() == width, (code, width, dialog.width())
            assert (dialog.layoutDirection() == QtCore.Qt.RightToLeft) == (code in i18n.RIGHT_TO_LEFT)
            for button in dialog.findChildren(QtWidgets.QPushButton):
                if button.isVisibleTo(dialog):
                    needed = button.minimumSizeHint().width()
                    assert button.width() >= needed, (code, width, button.text(), button.width(), needed)
            check()
    i18n.set_language("zh")
    tick()


def run(test):
    fixture.run(test)
