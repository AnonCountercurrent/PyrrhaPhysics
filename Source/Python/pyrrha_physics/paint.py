"""Per-session brush settings. The plug-in owns the live stroke and preview."""
from maya import cmds
from PySide2 import QtWidgets

from .widgets import ButtonRow, button, combo, description
from .i18n import tr

CONTEXT = "pyrWeightContext"
_masked = False
_settings = dict(mode="replace", radiusCm=5.0, value=1.0, opacity=1.0, hardness=0.5)


def current():
    if not cmds.about(batch=True) and cmds.currentCtx() == CONTEXT:
        return cmds.pyrPaintContext(CONTEXT, query=True, node=True) or None
    return None


def stop():
    if not cmds.about(batch=True) and cmds.currentCtx() == CONTEXT:
        cmds.setToolTo("selectSuperContext")


def apply(node, selected=False):
    global _masked
    from . import tasks
    if tasks.instance().phase == "capture":
        raise RuntimeError(tr("请在采集结束后绘制。"))
    if not cmds.contextInfo(CONTEXT, exists=True):
        cmds.pyrPaintContext(CONTEXT)
    options = _settings.copy()
    if selected:
        options["selectedOnly"] = True
    cmds.pyrPaintContext(CONTEXT, edit=True, node=node, **options)
    _masked = selected
    if cmds.currentCtx() != CONTEXT:
        cmds.setToolTo(CONTEXT)


def number(low=0, high=1, step=0.05):
    field = QtWidgets.QDoubleSpinBox()
    field.setRange(low, high)
    field.setDecimals(3)
    field.setSingleStep(step)
    field.setKeyboardTracking(False)
    field.setMinimumWidth(64)
    field.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
    return field


class Palette(QtWidgets.QWidget):
    def __init__(self, message, error, hidden, display=False, validate=None):
        super().__init__()
        self.display = display
        self.validate = validate
        self.hidden = hidden
        self.message = message
        self.error = error
        self.node = None
        self.live = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.begin = button("绘制权重", self.start)
        self.begin.setToolTip("在回绑结果上绘制混合权重。" if display else "在解算结果网格上绘制当前通道。")
        layout.addWidget(self.begin)
        self.options = QtWidgets.QWidget()
        layout.addWidget(self.options)
        tools = QtWidgets.QVBoxLayout(self.options)
        tools.setContentsMargins(0, 0, 0, 0)
        self.finish = button("结束绘制", self.stop)
        self.discard = button("取消当前笔", self.cancel)
        tools.addLayout(ButtonRow(self.finish, self.discard))
        self.mode = combo()
        for name, key in (("替换", "replace"), ("增加 / 减少", "add"), ("平滑", "smooth")):
            self.mode.addItem(name, key)
        self.mode.setCurrentIndex(self.mode.findData(_settings["mode"]))
        tools.addWidget(self.mode)
        self.radius = number(0.001, 100000, 0.5)
        self.value = number(-1)
        self.opacity = number()
        self.hardness = number()
        self.value_label = QtWidgets.QLabel()
        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        for key, title, field in (("radiusCm", "半径 · cm", self.radius),
                                  ("value", self.value_label, self.value),
                                  ("opacity", "不透明度", self.opacity),
                                  ("hardness", "硬度", self.hardness)):
            field.setValue(_settings[key])
            form.addRow(title, field)
            field.valueChanged.connect(self.change)
        tools.addLayout(form)
        self.mask = QtWidgets.QCheckBox("仅选中顶点")
        tools.addWidget(self.mask)
        self.mask.toggled.connect(self.change)
        self.mode.currentIndexChanged.connect(self.change)
        self.update_mode()
        if display:
            hint = ("黑 0 保留原动画，白 1 跟随驱动。\n混合总量仍生效。请核对接触状态。\n"
                    "Esc 取消当前笔，Q 退出。")
        else:
            hint = "黑 0 · 白 1　修改权重后请核对旧缓存。\nEsc 取消当前笔，Q 退出。"
        tools.addWidget(description(hint))
        self.options.hide()

    def update_mode(self):
        mode = self.mode.currentData()
        self.value.blockSignals(True)
        self.value.setMinimum(-1 if mode == "add" else 0)
        self.value.blockSignals(False)
        self.value_label.setText(tr("加减量") if mode == "add" else tr("替换值"))
        for control in (self.value_label, self.value):
            control.setVisible(mode != "smooth")

    def restore_settings(self):
        # Both pages edit the same tool. Read the latest session values
        # without issuing a second edit or changing the selection mask.
        for field, value in ((self.mode, self.mode.findData(_settings["mode"])),
                             (self.radius, _settings["radiusCm"]), (self.value, _settings["value"]),
                             (self.opacity, _settings["opacity"]), (self.hardness, _settings["hardness"])):
            old = field.blockSignals(True)
            try:
                if field is self.mode:
                    field.setCurrentIndex(value)
                    self.update_mode()
                else:
                    field.setValue(value)
            finally:
                field.blockSignals(old)

    def change(self, *_):
        self.update_mode()
        _settings.update(mode=self.mode.currentData(), radiusCm=self.radius.value(),
                         value=self.value.value(), opacity=self.opacity.value(),
                         hardness=self.hardness.value())
        if self.live and self.node and current() == self.node:
            self.start()

    def cancel(self):
        if current():
            cmds.pyrPaintContext(CONTEXT, edit=True, cancelStroke=True)

    def start(self):
        try:
            if self.validate:
                self.validate()
            apply(self.node, self.mask.isChecked())
            self.sync(self.node)
            self.message("")
        except RuntimeError as exc:
            self.stop()
            self.error(exc)

    def stop(self):
        stop()
        self.sync(self.node)

    def sync(self, node):
        self.node = node
        self.begin.setEnabled(bool(node))
        live = bool(node and current() == node)
        if live == self.live:
            return
        if live:
            self.restore_settings()
        self.live = live
        self.begin.setVisible(not live)
        self.options.setVisible(live)
        for group in self.hidden:
            group.setVisible(not live)
        self.mask.blockSignals(True)
        self.mask.setChecked(bool(live and _masked))
        self.mask.blockSignals(False)
        if not live:
            self.message(tr("已退出绘制。请核对接触状态。") if self.display else tr("已退出绘制。修改权重后请核对旧缓存。"))
