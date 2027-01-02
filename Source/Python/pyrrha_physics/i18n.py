"""Language selection for the Physics Manager. Scene data stays language neutral."""
import re
from weakref import WeakSet

from .messages import ENGLISH, LANGUAGES, RIGHT_TO_LEFT, catalog, language_for_locale


OPTION = "pyrrhaPhysicsManagerLanguage"
_translations = None  # Keep Simplified Chinese diagnostics in batch sessions.
_language = "zh"
_windows = WeakSet()

# Qt can separate the sign, number and Latin unit in right-to-left text.
# Anchor just the measurement, before formatting any user-provided values.
_NUMBER = r"[+−-]?(?:[0-9]+(?:\.[0-9]+)?|\{[^{}]*\})"
_MEASUREMENT = re.compile(
    # Match a percentage field as a whole, never its precision (e.g. "3%").
    r"[+−-]?\{[^{}]*%\}|"
    + _NUMBER + r"(?: *[/–×] *" + _NUMBER + r")*"
    r"(?: (?:mm/s|m/s²|m/s|g/m²|N·m|N/m|1/s|1/m|rad/m|mm²|mm|cm|fps|px|Pa|ms|MiB|[mNsg])(?!\w)|[°%])"
    + r"|" + _NUMBER + r"(?: *[–×] *" + _NUMBER + r")+"
    r"|\{:[^{}]*[fg]\} *→ *\{[^{}]*\}"
    r"|(?P<field>\{[^{}]*\})")
_FIELD = re.compile(r"\{[^{}]*\}")


def left_to_right(value):
    """Keep a numeric run in reading order without changing the stored data."""
    return "\u200e" + value + "\u200e" if _language in RIGHT_TO_LEFT else value


def _rtl_template(source, text):
    # A frame can be negative even when it has no physical unit. Match the
    # frame fields by position before formatting. Other slots can hold names,
    # paths or full messages and must retain their own reading direction.
    frames = set()
    if "帧" in source:
        for original, translated in zip(_FIELD.finditer(source), _FIELD.finditer(text)):
            before = source[:original.start()]
            after = source[original.end():]
            if before.endswith(("第 ", "帧 ", "至 ")) or after.startswith((" 帧", " 至 ")):
                frames.add(translated.start())

    def anchor(match):
        if match.group("field") and match.start() not in frames:
            return match.group()
        # Restore RTL between adjacent numbers (e.g. frame count and fps).
        # Maya 2022 renders the newer Unicode isolate controls as boxes.
        return left_to_right(match.group()) + "\u200f"

    return _MEASUREMENT.sub(anchor, text)


def _activate(code):
    global _translations, _language
    # Opening another tool can load the same preference. Leave existing
    # reviews alone and reuse the prepared right-to-left templates.
    if code == _language:
        return
    translations = catalog(code)
    _language = code
    if code in RIGHT_TO_LEFT:
        translations = {key: _rtl_template(key, text)
                        for key, text in translations.items()}
    _translations = translations
    if _windows:
        # Maya can destroy the C++ dialog while its Python wrapper is still
        # referenced by the dock. Never send that wrapper a translation event.
        from ._qt import shiboken
        for window in list(_windows):
            if shiboken.isValid(window):
                window.apply_language()
            else:
                _windows.discard(window)


def watch_language(window):
    """Observe modeless dialogs without keeping them alive."""
    _windows.add(window)


def load_language():
    from maya import cmds
    saved = cmds.optionVar(query=OPTION) if cmds.optionVar(exists=OPTION) else None
    code = language_for_locale(saved)
    if not code:
        code = language_for_locale(cmds.about(uiLanguage=True)) or "en"
    _activate(code)
    return code


def set_language(code):
    from maya import cmds
    _activate(code)
    cmds.optionVar(stringValue=(OPTION, code))


def tr(source):
    if _translations is None:
        return source
    return _translations.get(source) or ENGLISH.get(source, source)


class StatusText(str):
    """A loggable task message that the UI can redraw in a new language.

    Existing task callers receive the string as it was emitted. Keep only the
    original template and its arguments for display. Never reverse-translate
    names, external diagnostics or arbitrary strings.
    """
    def __new__(cls, source, *values):
        text = super().__new__(cls, tr(source).format(*values))
        text.source = source
        text.values = values
        return text


def current_text(text):
    if isinstance(text, StatusText):
        return tr(text.source).format(*text.values)
    return text


def scene_role(key):
    names = {"Solver": "解算器", "Cloth": "布料", "Material": "物理材质",
             "Input": "输入", "Cache": "缓存", "Output": "输出"}
    if key in names:
        return tr(names[key])
    role, number = key.split(" ")
    return tr(role + " {}").format(number)


def apply_direction(window):
    from ._qt import QtCore
    window.setLayoutDirection(QtCore.Qt.RightToLeft if _language in RIGHT_TO_LEFT else QtCore.Qt.LeftToRight)


class PanelText:
    """Bind fixed designer text once, before scene values populate the controls.

    Only the original captions and options are translated. Never look up live
    node names, file paths, user input or dynamically populated list items.
    """
    def __init__(self, panel):
        from ._qt import QtWidgets
        self.captions = []
        self.options = []
        if panel.windowTitle() in ENGLISH:
            self.captions.append((panel.setWindowTitle, panel.windowTitle()))
        for widget in panel.findChildren(QtWidgets.QWidget):
            if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
                if widget.text() in ENGLISH:
                    self.captions.append((widget.setText, widget.text()))
            if widget.toolTip() in ENGLISH:
                self.captions.append((widget.setToolTip, widget.toolTip()))
            if isinstance(widget, QtWidgets.QLineEdit) and widget.placeholderText() in ENGLISH:
                self.captions.append((widget.setPlaceholderText, widget.placeholderText()))
            if isinstance(widget, QtWidgets.QComboBox):
                for index in range(widget.count()):
                    source = widget.itemText(index)
                    if source in ENGLISH:
                        self.options.append((widget, index, source))

    def apply(self, window=None):
        if window is not None:
            apply_direction(window)
        for setter, source in self.captions:
            setter(tr(source))
        for widget, index, source in self.options:
            widget.setItemText(index, tr(source))

