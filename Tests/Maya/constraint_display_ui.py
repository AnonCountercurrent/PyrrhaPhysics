"""Read back the actual Viewport 2.0 image in an isolated Maya GUI."""
import time

from maya import cmds
from pyrrha_physics._qt import QtGui

from paint_ui import canvas, save
from fixture import output
from physical import grid


def checks(root, log, screenshot):
    from pyrrha_physics import manager, paint

    cmds.file(new=True, force=True)
    cmds.currentTime(1)
    garment = grid(21, 21, spacing_cm=1)
    cloth = cmds.pyrCreateCloth()
    shape = output()

    def select(index):
        cmds.select("{}.vtx[{}]".format(shape, index))

    select(44)
    cmds.pyrBindRest(cloth=cloth)
    select(60)
    pin = cmds.pyrCreateConstraint(kind="pin", cloth=cloth)
    for frame, strength in ((1, 1), (8, 1), (9, 0)):
        cmds.setKeyframe(pin + ".strength", time=frame, value=strength)

    def link(kind, index, x):
        select(index)
        node = cmds.pyrCreateConstraint(kind=kind, cloth=cloth)
        control = cmds.spaceLocator(name=kind + "Target")[0]
        cmds.setAttr(control + ".translate", x, 30, 22)
        cmds.pyrPickTarget(constraint=node, target=control)
        cmds.setAttr(node + ".strength", 1)
        cmds.setAttr(control + ".translateZ", 25)
        return control

    select(156)
    goal = cmds.pyrCreateConstraint(kind="goal", cloth=cloth)
    guide = grid(21, 21, "GoalShape", spacing_cm=1)
    cmds.pyrPickTarget(constraint=goal, target=guide)
    cmds.setAttr(guide + ".visibility", False)
    cmds.setAttr(guide + ".translateZ", -4)
    select(267)  # x = 15, z = 12
    sliding = cmds.pyrCreateConstraint(kind="surface", cloth=cloth)
    ground = grid(2, 2, "Rail", height_cm=29, spacing_cm=20)
    cmds.pyrPickTarget(constraint=sliding, target=ground)
    cmds.setAttr(ground + ".visibility", False)
    cmds.setAttr(sliding + ".slideRadiusMm", 12)
    seam = cmds.pyrCreateStitch(clothA=cloth, clothB=cloth, verticesA="213", verticesB="217")
    left = link("grab", 339, 0)
    right = link("attach", 353, 20)
    cmds.select(clear=True)
    panel = manager.show()
    panel.setFixedHeight(740)
    panel.tabs.setCurrentIndex(panel.DEBUG)
    display = panel.debug.display
    view, widget = canvas()
    widget.setFixedSize(860, 740)
    yield 650
    cmds.currentTime(8)
    yield 350
    def capture(name):
        save(root, view, name)
        return QtGui.QImage(str(root / (name + ".png")))

    def color(image, x, z):
        # The orthographic camera in paint_ui.canvas looks down -Y at (10, 30, 10).
        pixels = image.width() / 42.0
        return image.pixelColor(round(image.width()/2 + (x-10)*pixels),
                                round(image.height()/2 + (z-10)*pixels)).getRgb()[:3]

    def override():
        return cmds.modelEditor("modelPanel4", query=True, rendererOverrideName=True)

    def state():
        return (cmds.ls(selection=True), cmds.currentCtx(), cmds.undoInfo(query=True, undoName=True),
                cmds.file(query=True, modified=True), cmds.ls(type="mesh"), cmds.getAttr(pin + ".weights"))

    assert display.toggle.isVisible() and not display.toggle.isChecked()
    assert panel.tabs.tabText(panel.DEBUG) in ("调试", "Debug")
    assert not override()
    capture("off")
    select(220)
    yield 450
    before = state()
    display.toggle.click()
    yield 900
    assert override() == "pyrrhaConstraintDisplay" and display.toggle.isChecked(), display.notice.text()
    assert before == state()
    screenshot(panel, "controls")
    on = capture("on")
    red, yellow = color(on, 2, 2), color(on, 18, 2)
    green = [color(on, x, 16) for x in (3, 17)] + [color(on, 9, 7)]
    log("Active colors {} {} {}".format(red, yellow, green))
    assert red[0] > 190 and red[1] < 100
    assert yellow[0] > 190 and yellow[1] > 140 and yellow[2] < 80
    assert all(g > 155 and r < 100 for r, g, b in green)
    # One tack runs from x=3 to x=7 at z=10. Read a strip across the line.
    def blue(image):
        pixels = image.width() / 42.0
        return any(b > 185 and g > 135 and r < 110 for r, g, b in
                   [color(image, 5, 10 + y/pixels) for y in range(-3, 4)])
    assert blue(on)
    cmds.setAttr(seam + ".enabled", False)
    yield 400
    assert not blue(capture("stitch-off"))
    cmds.undo()
    yield 400
    assert blue(capture("stitch-on"))
    log("Stitch link followed enable and undo in the viewport")
    # A 12 mm disk in the XZ plane. Sample a short strip for antialiasing.
    for dx, dz in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        samples = [color(on, 15 + dx*(1.2+t/40), 12 + dz*(1.2+t/40)) for t in range(-4, 5)]
        assert any(g > r + 45 for r, g, b in samples), samples
    log("Surface slide rim projected at the requested radius")
    panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
    yield 200
    assert not display.toggle.isVisible() and override()
    cmds.setAttr(garment + ".translateX", -7)
    yield 450
    stretched = capture("stretched")
    assert color(stretched, 11, 2) == yellow
    anchor = color(stretched, 18, 2)
    assert anchor[0] > 190 and anchor[1] < yellow[1] and anchor[2] < 80, anchor

    def dash_edges(image):
        # The resized viewport can move a thin stroke by a pixel or two.
        pixels = image.width() / 42.0
        samples = []
        for i in range(round(5 * pixels)):
            column = [color(image, 12 + i / pixels, 2 + y / pixels) for y in range(-2, 3)]
            samples.append(any(r > 170 and g > 140 and b < 80 for r, g, b in column))
        return sum(a != b for a, b in zip(samples, samples[1:]))

    assert dash_edges(stretched) >= 4
    cmds.setAttr(garment + ".translateX", 0)
    yield 450
    coincident = capture("coincident")
    assert color(coincident, 18, 2) == yellow and not dash_edges(coincident)
    log("Pin stayed at the world binding with a dashed link to the moving vertex")
    cmds.setAttr(pin + ".muteStrength", True)
    yield 650
    paused = capture("paused")
    assert cmds.getAttr(pin + ".strength") == 1
    assert color(paused, 2, 2) == red
    assert color(paused, 18, 2) == color(paused, 11, 10)
    cmds.undo()
    yield 650
    assert color(capture("active"), 18, 2) == yellow
    panel.tabs.setCurrentIndex(panel.SIMULATION)
    cmds.playbackOptions(minTime=1, maxTime=9, loop="once")
    cmds.currentTime(1)
    cmds.play(forward=True)
    yield 500
    while cmds.play(query=True, state=True):
        yield 100
    assert cmds.currentTime(query=True) == 9
    released = capture("released")
    assert color(released, 2, 2) == red and color(released, 18, 2) != yellow
    assert color(released, 18, 2) == color(released, 11, 10)
    assert released.copy(600, 193, 44, 44) != released.copy(430, 193, 44, 44)
    assert cmds.getAttr(pin + ".weights")[60] == 1
    log("Pin released on frame 9 while fixed and weights stayed unchanged")
    cmds.currentTime(8)
    select(60)
    cmds.pyrSetWeights(node=pin, selectedVertices=True, value=0.25)
    yield 650
    dim = color(capture("dim"), 18, 2)
    assert dim[0] < yellow[0] and dim[2] < 80, dim
    cmds.undo()
    yield 650
    assert color(capture("restored"), 18, 2) == yellow
    cmds.redo()
    yield 650
    assert color(capture("redone"), 18, 2) == dim
    log("Weight edits, undo and redo updated the brightness")
    cmds.setAttr(left + ".translateX", 5)
    yield 400
    moved = capture("moved")
    assert moved.copy(260, 536, 190, 100) != on.copy(260, 536, 190, 100)
    cmds.delete(right)
    yield 850
    missing = capture("missing")
    assert "Missing constraint target" in display.notice.text(), display.notice.text()
    assert color(missing, 17, 16) == color(missing, 10, 10)
    assert color(missing, 3, 16) == green[0]
    cmds.undo()
    yield 850
    assert not display.notice.text(), display.notice.text()
    log("Moved controller, deleted the other target, restored it without hiding valid channels")
    path = root / "display.ma"
    cmds.file(rename=path.as_posix())
    cmds.file(save=True, type="mayaAscii")
    yield 750
    assert override() and display.toggle.isChecked()
    assert "pyrrhaConstraintDisplay" not in path.read_text(encoding="utf-8", errors="replace")
    assert not cmds.file(query=True, modified=True)
    log("Clean scene file, resumed after save")
    cmds.setAttr(pin + ".boundTopology", "mismatch", type="string")
    yield 950
    assert "Constraint topology changed" in display.notice.text(), display.notice.text()
    cmds.undo()
    yield 950
    assert not display.notice.text()
    log("Skipped a mismatched constraint and recovered after undo")
    panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
    paint.apply(pin)
    panel.tabs.setCurrentIndex(panel.DEBUG)
    yield 550
    display.toggle.click()
    yield 450
    assert paint.current() == pin and not override()
    paint.stop()
    yield 450
    disabled = capture("disabled")
    assert color(disabled, 2, 2) == color(disabled, 10, 10)
    display.toggle.click()
    yield 450
    assert override()
    grid(21, 21, name="otherPanel", height_cm=15, spacing_cm=1)
    other = cmds.pyrCreateCloth()
    cmds.select(other)
    yield 700
    assert display.cloth == other and override()
    switched = capture("other")
    assert color(switched, 2, 2) != red
    cmds.select(cloth)
    yield 700
    assert display.cloth == cloth and color(capture("back"), 2, 2) == red
    log("Only the current cloth shows markers, even with identical topology")
    manager.close()
    yield 650
    assert not override()
    log("Preserved the paint tool and removed the overlay on manager close")
    panel = manager.show()
    panel.tabs.setCurrentIndex(panel.DEBUG)
    panel.debug.display.toggle.click()
    yield 500
    assert override()
    cmds.file(new=True, force=True)
    yield 450
    assert not override() and not panel.debug.display.toggle.isChecked()
    log("Removed the overlay before a new scene")
    grid(101, 101, spacing_cm=0.2)
    large = cmds.pyrCreateCloth()
    cmds.select(output() + ".vtx[0]")
    dense = cmds.pyrCreateConstraint(kind="pin", cloth=large)
    cmds.pyrSetWeights(node=dense, allVertices=True, value=1.0)
    cmds.select(clear=True)
    view, widget = canvas()
    yield 700
    panel.debug.display.toggle.click()
    yield 700
    assert override() and not panel.debug.display.notice.text()
    for level in (1, 0):
        cmds.setAttr(dense + ".strength", level)
        cmds.refresh(force=True)
        start = time.perf_counter()
        for i in range(5):
            cmds.refresh(force=True)
        log("10201 pins, strength {}: {:.1f} ms per refresh".format(
            level, (time.perf_counter() - start) * 200))
        sample = capture("dense-{}".format(level))
        if level:
            filled = sample
        else:
            assert filled != sample
    manager.close()
    yield 350
