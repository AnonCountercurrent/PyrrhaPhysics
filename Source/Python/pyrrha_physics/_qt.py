"""Use the Qt ABI of the running Maya, even if both bindings are importable."""
from maya.api.OpenMaya import MGlobal

if MGlobal.apiVersion() >= 20250000:
    from PySide6 import QtCore, QtGui, QtSvg, QtWidgets
    from PySide6.QtGui import QAction
    import shiboken6 as shiboken
else:
    from PySide2 import QtCore, QtGui, QtSvg, QtWidgets
    from PySide2.QtWidgets import QAction
    import shiboken2 as shiboken


def available_geometry(widget):
    """Use the owner's monitor, including when a dock is floating on another screen."""
    screen = QtWidgets.QWidget.screen(widget) if widget is not None else None
    return (screen or QtGui.QGuiApplication.primaryScreen()).availableGeometry()
