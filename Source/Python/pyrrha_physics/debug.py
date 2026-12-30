"""Viewport diagnostics for the active garment in the Physics Manager."""
from maya import cmds
from maya.api import OpenMaya as om
from PySide2 import QtCore, QtWidgets

from . import scene
from .appearance import role, section
from .widgets import description
from .i18n import tr


class DebugPanel(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(section("约束绘制"))
        self.display = ConstraintDisplay(layout)
        self.destroyed.connect(self.display.close)
        layout.addStretch(1)

    def refresh(self, cloth, force=False):
        self.display.sync(cloth, force)


class ConstraintDisplay:
    """The manager owns the overlay, including while a different tab is visible."""

    def __init__(self, layout):
        self.cloth = None
        self.active = False
        self.toggle = QtWidgets.QCheckBox("在视口显示约束")
        self.toggle.setToolTip("仅显示当前衣件。切换页面或播放动画时保持显示。")
        layout.addWidget(self.toggle)
        self.legend = description()
        self.legend.setTextFormat(QtCore.Qt.RichText)
        self.legend.hide()
        layout.addWidget(self.legend)
        self.notice = role(description(), "note")
        self.notice.hide()
        layout.addWidget(self.notice)
        self.toggle.clicked.connect(self.change)
        self.callbacks = [om.MSceneMessage.addCallback(event, self.reset)
                          for event in (om.MSceneMessage.kBeforeNew, om.MSceneMessage.kBeforeOpen)]
        # Maya writes model panel overrides into uiConfigurationScriptNode.
        # Keep the checkbox on so the manager restores the overlay after the write.
        self.callbacks.extend(om.MSceneMessage.addCallback(event, self.detach)
                              for event in (om.MSceneMessage.kBeforeSave, om.MSceneMessage.kBeforeExport))

    def translate_legend(self):
        self.legend.setText(
            '<span style="color:#ff626b">● {}</span><br><br>'
            '<span style="color:#ffce44">● Pin {}</span> &nbsp; '
            '<span style="color:#ff9844">＋ {}</span><br>{}<br><br>'
            '<span style="color:#58eba0">● Grab / Attach / Goal / Surface / Hold</span><br>{}<br><br>'
            '<span style="color:#44caff">● Stitch</span><br>{}<br><br>{}'.format(
                tr("固定顶点"), tr("当前顶点"), tr("固定点"),
                tr("拉开时，黄虚线连接顶点和绑定位置。"),
                tr("绿实线指向目标位置，绿虚线连接控制器。"),
                tr("蓝线连接配对点。空心表示等待收紧或已松开。"),
                tr("亮度随强度和权重变化，空心表示已松开。")))

    def change(self):
        if self.toggle.isChecked():
            self.sync(self.cloth, True)
        else:
            self.reset()

    def reset(self, *_):
        self.toggle.setChecked(False)
        self.notice.hide()
        self.legend.hide()
        self.detach()

    def detach(self, *_):
        if self.active and cmds.pluginInfo("PyrrhaMaya", query=True, loaded=True):
            cmds.pyrConstraintDisplay(disable=True)
        self.active = False

    def close(self, *_):
        for callback in self.callbacks:
            om.MMessage.removeCallback(callback)
        self.callbacks.clear()
        self.detach()

    def sync(self, cloth, refresh):
        self.cloth = cloth
        if not self.toggle.isChecked():
            return
        if not cloth:
            self.reset()
            return
        try:
            if not hasattr(cmds, "pyrConstraintDisplay"):
                raise RuntimeError(tr("请重启 Maya 加载支持约束显示的新版插件。"))
            options = {"refresh": True} if refresh else {}
            scale = self.toggle.fontMetrics().height() / 17.0
            warning = cmds.pyrConstraintDisplay(cloth=cloth, scale=scale, **options)
            self.active = True
            self.legend.show()
            self.notice.setText(tr("部分标记已隐藏。") + scene.guidance(warning) if warning else "")
            self.notice.setVisible(bool(warning))
        except RuntimeError as exc:
            self.reset()
            self.notice.setText(scene.guidance(str(exc)))
            self.notice.show()
