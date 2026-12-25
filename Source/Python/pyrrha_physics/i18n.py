"""Language selection for the Physics Manager. Scene data stays language neutral."""
from .messages import MESSAGES

LANGUAGES = {"en": "English", "ja": "日本語", "zh": "简体中文"}
OPTION = "pyrrhaPhysicsManagerLanguage"
_language = "zh"  # Keep the original diagnostics in batch sessions.


def load_language():
    from maya import cmds
    saved = cmds.optionVar(query=OPTION) if cmds.optionVar(exists=OPTION) else None
    if not isinstance(saved, str) or saved not in LANGUAGES:
        locale = cmds.about(uiLanguage=True).lower()[:2]
        saved = locale if locale in LANGUAGES else "en"
    global _language
    _language = saved
    return saved


def set_language(code):
    from maya import cmds
    if code not in LANGUAGES:
        raise ValueError("Unsupported panel language")
    cmds.optionVar(stringValue=(OPTION, code))
    global _language
    _language = code


def tr(source):
    if _language == "zh":
        return source
    return MESSAGES[source][0 if _language == "en" else 1]


def scene_role(key):
    names = {"Solver": "解算器", "Cloth": "布料", "Material": "物理材质",
             "Input": "输入", "Cache": "缓存", "Output": "输出"}
    if key in names:
        return tr(names[key])
    role, number = key.split(" ")
    return tr(role + " {}").format(number)


class PanelText:
    """Bind fixed designer text once, before scene values populate the controls.

    Only the original captions and options are translated. Never look up live
    node names, file paths, user input or dynamically populated list items.
    """
    def __init__(self, panel):
        from PySide2 import QtWidgets
        self.captions = []
        self.options = []
        for widget in panel.findChildren(QtWidgets.QWidget):
            if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
                if widget.text() in MESSAGES:
                    self.captions.append((widget.setText, widget.text()))
            if widget.toolTip() in MESSAGES:
                self.captions.append((widget.setToolTip, widget.toolTip()))
            if isinstance(widget, QtWidgets.QComboBox):
                for index in range(widget.count()):
                    source = widget.itemText(index)
                    if source in MESSAGES:
                        self.options.append((widget, index, source))

    def apply(self):
        for setter, source in self.captions:
            setter(tr(source))
        for widget, index, source in self.options:
            widget.setItemText(index, tr(source))

