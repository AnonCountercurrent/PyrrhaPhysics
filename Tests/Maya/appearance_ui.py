"""Visual layout check in an isolated Maya window using an existing pressure fixture."""
import json
import os

from maya import cmds, OpenMayaUI
from pyrrha_physics._qt import QtCore, QtGui, QtWidgets, shiboken

from layer_failure_ui import mounted
from pressure_solve import stamp


PAGES = ("setup", "materials", "constraints", "simulation", "cache", "wrap", "output", "debug")


def fingerprint(widget):
    palette = widget.palette()
    return (widget.styleSheet(), widget.font().toString(), palette.button().color().name(),
            palette.window().color().name(), palette.highlight().color().name())


def button_sample(widget, state):
    """Render the installed style without sending input to another window."""
    image = QtGui.QImage(96, 44, QtGui.QImage.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.transparent)
    option = QtWidgets.QStyleOptionButton()
    option.initFrom(widget)
    option.rect = image.rect()
    option.state = state
    painter = QtGui.QPainter(image)
    try:
        widget.style().drawControl(QtWidgets.QStyle.CE_PushButton, option, painter, widget)
    finally:
        painter.end()
    return image


def check_buttons(versions, log):
    style = QtWidgets.QStyle
    enabled = style.State_Enabled | style.State_Active
    plain = button_sample(versions.browse, enabled)
    action = button_sample(versions.mount, enabled)
    assert plain != action
    assert versions.mount.focusPolicy() == QtWidgets.QPushButton().focusPolicy()
    for flag in (style.State_MouseOver, style.State_HasFocus, style.State_Sunken):
        assert action != button_sample(versions.mount, enabled | flag), flag
    assert action != button_sample(versions.mount, style.State_Active)
    assert button_sample(versions.cache, enabled | style.State_On) != plain
    log("Primary, hover, focus, pressed, disabled and checked states are distinct from the default.")


def check_type(panel, page, log):
    from pyrrha_physics.appearance import text_family
    family = text_family(QtGui.QFontDatabase().families())
    if not family:
        return
    expected = QtGui.QFontInfo(QtGui.QFont(family)).family()
    body = (panel.heading, panel.tabs.tabBar(), panel.start, panel.quality, panel.quality_label,
            panel.run_button, panel.forces.contact, panel.current)
    detail = (panel.versions.items, panel.explanation)
    size = panel.run_button.fontInfo().pixelSize()
    small = panel.explanation.fontInfo().pixelSize()
    log("{} font={} body={}px detail={}px".format(page, expected, size, small))
    for widget in body + detail:
        info = widget.fontInfo()
        assert info.family() == expected, (page, widget, info.family(), expected)
        assert info.pixelSize() == (size if widget in body else small), (page, widget, info.pixelSize())
    assert size >= small >= 12
    if page == "regular-simulation":
        if os.environ["PYRRHA_GUI_SCALE"] == "auto":
            target = max(13, round(9.3 * panel.logicalDpiY() / 72))
        else:
            target = panel.fontInfo().pixelSize() + 2
        assert size == target, (panel.logicalDpiY(), size, target)
    assert panel.heading.fontInfo().bold() and not panel.quality_label.fontInfo().bold()


def measure(panel, page, log):
    assert panel.emblem.isVisible() and not panel.emblem.pixmap().isNull()
    side = max(16, panel.heading.fontMetrics().height())
    assert panel.emblem.size() == QtCore.QSize(side, side)
    assert not panel.emblem.hasScaledContents()
    pixmap = panel.emblem.pixmap()
    assert pixmap.width() == round(side * pixmap.devicePixelRatioF())
    assert pixmap.toImage().pixelColor(pixmap.width() - 1, 0).alpha() == 0
    assert panel.emblem.geometry().right() < panel.heading.x()
    assert panel.heading.geometry().right() < panel.locate.x()
    area = panel.tabs.currentWidget()
    bar = panel.tabs.tabBar()
    short = []
    for widget in panel.findChildren(QtWidgets.QPushButton):
        if widget.isVisible() and widget.text():
            w = widget.fontMetrics().horizontalAdvance(widget.text().replace("&", ""))
            if not widget.icon().isNull():
                w += widget.iconSize().width()+4
            if widget.width() < w+4:
                short.append((widget.text(), widget.width(), w))
    overflow = area.horizontalScrollBar().maximum()
    if page.endswith("-simulation"):
        check_type(panel, page, log)
        gravity = panel.forces.form.labelForField(panel.forces.gravity)
        label_width = gravity.fontMetrics().horizontalAdvance(gravity.text())
        assert abs(gravity.minimumWidth() - label_width) <= 2, (page, gravity.minimumWidth(), label_width)
    log("{} width={} scroll-x={} scroll-y={} tab-right={}/{} buttons={}".format(
        page, panel.width(), overflow, area.verticalScrollBar().maximum(),
        bar.tabRect(bar.count()-1).right(), bar.width(), short))
    assert not overflow and not short, (page, overflow, short)
    for index in range(bar.count()):
        rect = bar.tabRect(index)
        assert rect.left() >= 0 and rect.right() < bar.width(), (page, index, rect)
        assert bar.fontMetrics().horizontalAdvance(bar.tabText(index)) <= rect.width()
    for view in (panel.tree, panel.versions.items):
        if view.isVisible():
            assert not view.horizontalScrollBar().maximum(), (
                page, view, view.viewport().size(), view.horizontalScrollBar().maximum(),
                view.visualRect(view.model().index(0, 0)))
    if panel.tree.isVisible():
        header = panel.tree.header()
        title = panel.tree.headerItem().text(0)
        assert header.fontMetrics().horizontalAdvance(title) + 2 * panel.gap <= header.sectionSize(0)
    if page == "regular-cache":
        assert not area.verticalScrollBar().maximum()
    if page.endswith("-simulation") and page != "tight-simulation":
        inputs = (panel.start, panel.end, panel.quality, panel.substeps,
                  panel.forces.gravity, panel.forces.method)
        positions = [field.mapTo(panel, QtCore.QPoint()).x() for field in inputs]
        assert max(positions) - min(positions) <= 1, positions


def scene_state():
    return (mounted(), cmds.currentTime(q=True), cmds.ls(sl=True),
            cmds.file(q=True, modified=True), cmds.undoInfo(q=True, undoName=True))


def checks(root, log, shot, scale):
    from pyrrha_physics import appearance, manager, scene
    assert [appearance.body_pixels(dpi) for dpi in (96, 120, 144, 168, 192)] == [13, 16, 19, 22, 25]
    assert appearance.text_family([]) is None
    assert appearance.text_family(["Microsoft YaHei UI"]) == "Microsoft YaHei UI"
    assert appearance.text_family(["Noto Sans SC", "微软雅黑"]) == "微软雅黑"
    project = root.parents[1]
    name = os.environ["PYRRHA_GUI_DEMO"]
    receipt = project/"data"/name/"shot.json"
    assert stamp(receipt) == os.environ["PYRRHA_GUI_RECEIPT"]
    data = json.loads(receipt.read_bytes())
    take = next(v for v in data["versions"] if v["phase"] == "complete" and v["grab"])
    path = project/"scenes"/name/take["scene"]
    assert stamp(path) == take["sceneSha256"]
    app = QtWidgets.QApplication.instance()
    window = shiboken.wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), QtWidgets.QMainWindow)
    control = QtWidgets.QPushButton("Independent")
    control.ensurePolished()

    def host_style():
        return app.styleSheet(), fingerprint(window), fingerprint(control)

    host = host_style()
    cmds.workspace(project.as_posix(), openWorkspace=True)
    cmds.file(path.as_posix(), open=True, force=True)
    yield 280
    scene.choose(data["members"][0]["cloth"])
    original = scene_state()
    panel = manager.show()
    for _ in range(80):
        if panel.controller.probe.device:
            break
        yield 100
    assert panel.controller.probe.device, panel.controller.probe.issue
    panel.mode.setCurrentIndex(1)
    panel.refresh(force=True)
    assert panel is manager.show()
    log("font={} unit={} dpi={}".format(panel.font().toString(), panel.fontMetrics().height(),
                                         panel.logicalDpiY()))
    sizes = [(tag, round(width * scale), round(700 * scale))
             for tag, width in (("regular", 356), ("narrow", 230), ("wide", 520))]
    # An existing dock can retain its pixel width after increasing Maya's font scale.
    if scale == 1.5:
        sizes.append(("tight", 230, 735))
    elif scale == 2:
        sizes.append(("tight", 320, 830))
    for size, width, height in sizes:
        panel.setFixedSize(width, height)
        yield 100
        for index, page in enumerate(PAGES):
            panel.tabs.setCurrentIndex(index)
            panel.tabs.currentWidget().verticalScrollBar().setValue(0)
            yield 130
            label = size + "-" + page
            shot(panel, label)
            measure(panel, label, log)
            if page == "cache":
                versions = panel.versions
                assert versions.checks.isVisible()
                current = versions.labels[versions.current]
                assert current in versions.cache.text() and current in panel.current.text()
                if size == "regular":
                    check_buttons(versions, log)
                    previous = versions.items.currentRow()
                    versions.items.setCurrentRow(1 if previous == 0 else 0)
                    assert versions.items.currentRow() != previous
                    assert current in versions.cache.text() and current in panel.current.text()
                    versions.items.setCurrentRow(previous)
    if scale > 1:
        # Enlarging the dock must restore the regular type size, even with the page hidden.
        panel.setFixedSize(sizes[0][1], sizes[0][2])
        yield 180
        if panel.appearance.family:
            assert panel.run_button.fontInfo().pixelSize() == panel.appearance.pixels
    assert original == scene_state()
    assert host == host_style()
    manager.close()
    yield 270
    again = manager.show()
    yield 260
    assert again is not panel and manager.show() is again
    assert original == scene_state()
    assert again.styleSheet()
    cmds.file(new=True, force=True)
    again.setFixedSize(round(230 * scale), round(560 * scale))
    again.refresh(force=True)
    yield 400
    assert not again.locate.isEnabled()
    assert not again.tree.isVisible() and not again.rest_help.isVisible()
    shot(again, "empty-setup")
    measure(again, "empty-setup", log)
    again.tabs.setCurrentIndex(again.CACHE)
    yield 230
    assert not again.versions.checks.isVisible() and not again.versions.items.isVisible()
    shot(again, "empty-cache")
    measure(again, "empty-cache", log)
    manager.close()
    yield 180
    assert host == host_style()
    assert stamp(path) == take["sceneSha256"]
    assert "UI error" not in (root/"steps.log").read_text(encoding="utf-8")
    log("Outside widget, scene and both cache attachments unchanged.")
