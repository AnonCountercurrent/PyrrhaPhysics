"""Language, identity and layout checks in an isolated Maya session."""
import re
from string import Formatter

from maya import cmds
from PySide2 import QtWidgets

from fixture import swatch


def fields(text):
    return [(key, spec, conversion) for _, key, spec, conversion in Formatter().parse(text)
            if key is not None]


def check_stitch_layout(panel, cloth, shot):
    seam = cmds.pyrCreateStitch(clothA=cloth, clothB=cloth, verticesA="0", verticesB="3")
    panel.refresh(force=True)
    panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
    panel.constraints.stitch_mode.setChecked(True)
    stitches = panel.constraints.stitches
    assert stitches.node == seam
    for code in ("en", "zh", "ja"):
        panel.language.setCurrentIndex(panel.language.findData(code))
        for width in (230, 355):
            panel.setFixedSize(width, 735)
            yield 150
            area = panel.tabs.currentWidget()
            assert stitches.editor.isVisible()
            assert not area.horizontalScrollBar().maximum(), (code, width)
            for control in (stitches.enabled, stitches.reverse, stitches.by_length):
                assert control.width() >= control.minimumSizeHint().width(), (code, control.text())
            if width == 230:
                shot(panel, code + "-stitch")
    cmds.delete(seam)


def checks(root, log, shot):
    from pyrrha_physics import i18n, manager, menu
    for source, translations in i18n.MESSAGES.items():
        assert len(translations) == 2
        for value in translations:
            assert value and fields(value) == fields(source), source
        assert not re.search("[一-鿿ぁ-ヿ]", translations[0]), source

    cmds.optionVar(stringValue=(i18n.OPTION, "unknown"))
    swatch()
    cloth = menu.create_cloth()
    panel = manager.show()
    yield 500
    assert panel.language.currentData() == "en"
    solver = panel.nodes["Solver"]
    panel.tabs.setCurrentIndex(panel.SIMULATION)
    panel.mode.setCurrentIndex(1 if panel.controller.probe.device else 0)
    panel.materials.preset.setCurrentIndex(2)
    if panel.mode.currentIndex():
        panel.forces.startup.setCurrentIndex(2)
        panel.forces.startup.activated[int].emit(2)
        yield 500
        assert cmds.getAttr(cloth+".initialization")==2
        prediction = panel.forces.prediction
        assert prediction.currentData() == 2
        prediction.setCurrentIndex(prediction.findData(1))
        prediction.activated[int].emit(prediction.currentIndex())
        yield 400
        assert cmds.getAttr(solver+".velocityPrediction") == 1
    prediction_modes = {"en": ("Auto · Large meshes", "Always on", "Always off"),
                        "zh": ("自动 · 大网格", "始终开启", "始终关闭"),
                        "ja": ("自動 · 大規模メッシュ", "常にオン", "常にオフ")}
    modes = {"en": ("Standard","Contact only","Sag-free"),
             "zh": ("常规","仅接触","无下坠"),
             "ja": ("標準","接触のみ","たるみ防止")}
    initial = (panel.mode.currentIndex(), panel.start.value(), panel.end.value(), panel.substeps.value())
    expected = {"ja": ("クロス作成", "シミュレーション", "ソルバ"),
                "zh": ("创建布料", "运行", "解算器"), "en": ("Create Cloth", "Simulation", "Solver")}
    for code in ("ja", "zh", "en", "ja"):
        panel.tabs.setCurrentIndex(panel.SIMULATION)
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 120
        assert panel.tabs.currentIndex() == panel.SIMULATION
        assert panel.materials.preset.currentIndex() == 2
        assert initial == (panel.mode.currentIndex(), panel.start.value(), panel.end.value(), panel.substeps.value())
        assert panel.nodes["Cloth"] == cloth and panel.nodes["Solver"] == solver
        if initial[0]:
            startup = panel.forces.startup
            assert startup.isVisible() and panel.forces.start_note.isVisible()
            assert startup.currentData()==2 and cmds.getAttr(cloth+".initialization")==2
            assert tuple(startup.itemText(i) for i in range(3))==modes[code]
            prediction = panel.forces.prediction
            assert prediction.currentData() == 1 and cmds.getAttr(solver+".velocityPrediction") == 1
            assert tuple(prediction.itemText(i) for i in range(3)) == prediction_modes[code]
            assert "32,768" in prediction.toolTip()
        for control, caption in ((panel.forces.strict, "严格收敛"), (panel.forces.preset, "长带预设"),
                                 (panel.forces.extended, "最多 320 次迭代"),
                                 (panel.collisions.pair, "本件单独设置摩擦"),
                                 (panel.constraints.band, "长带分段释放…"), (panel.constraints.pull, "牵引与松手…"),
                                 (panel.wraps.scan, "逐帧检查显示面…"), (panel.wraps.hold, "停姿修型…"),
                                 (panel.wraps.audit, "显示资产核对…"), (panel.versions.timing, "任务耗时…")):
            assert control.text() == i18n.tr(caption), (code, caption, control.text())
        for control, prefix in ((panel.forces.strict, "把牛顿迭代的速度阈值"),
                                (panel.forces.extended, "常规起步时，将整个求解组"),
                                (panel.forces.preset, "为整个求解组开启"),
                                (panel.collisions.pair_value, "只影响当前衣件与所选碰撞体")):
            source, = [value for value in i18n.MESSAGES if value.startswith(prefix)]
            assert control.toolTip() == i18n.tr(source), (code, source, control.toolTip())
        assert panel.constraints.stitch_mode.text() == {
            "en": "Stitch", "ja": "Stitch · 縫合", "zh": "Stitch · 缝合"}[code]
        assert panel.constraints.stitches.enabled.text() == {
            "en": "Enabled", "ja": "縫合を有効化", "zh": "启用缝线"}[code]
        assert panel.constraints.stitches.join.text() == {
            "en": "Stitch to B", "ja": "B 側と縫合", "zh": "缝到 B 侧"}[code]
        assert panel.constraints.stitches.by_length.text() == {
            "en": "Match by arc length", "ja": "弧長で対応 · 頂点数不問",
            "zh": "按弧长匹配 · 点数可不同"}[code]
        options = panel.constraints.kind
        assert options.itemText(options.findData("goal")) == {
            "en": "Goal · Shape", "ja": "Goal · 目標形状", "zh": "Goal · 目标形状"}[code]
        create, simulation, role = expected[code]
        assert panel.create.text() == create, panel.create.text()
        assert panel.tree_items["Solver"].text(0) == role
        assert panel.tree_items["Solver"].text(1) == solver
        panel.setFixedSize(900, 695)
        yield 100
        assert panel.tabs.tabText(panel.SIMULATION) == simulation
        bar = panel.tabs.tabBar()
        assert bar.isVisible() and bar.tabToolTip(panel.SIMULATION) == simulation
        for j in range(bar.count()):
            rect = bar.tabRect(j)
            assert 0 <= rect.left() <= rect.right() < bar.width(), (code, j, rect)
            assert bar.fontMetrics().horizontalAdvance(bar.tabText(j)) <= rect.width(), (code, j, rect)
        if initial[0]:
            panel.tabs.currentWidget().ensureWidgetVisible(panel.forces.startup)
            shot(panel, "{}-startup".format(code))
        for width in (355, 230):
            panel.setFixedSize(width, 710)
            yield 120
            assert panel.tabs.tabToolTip(panel.SIMULATION) == simulation
            assert panel.language.isVisible()
            assert panel.language.width() >= panel.language.minimumSizeHint().width()
            assert panel.heading.geometry().right() < panel.locate.x()
            assert panel.page_picker.isVisible() or panel.tabs.tabBar().isVisible()
            if panel.page_picker.isVisible():
                assert panel.page_picker.currentText() == simulation
            if initial[0]:
                area = panel.tabs.currentWidget()
                option = panel.forces.extended
                area.ensureWidgetVisible(option)
                yield 100
                assert not area.horizontalScrollBar().maximum(), (code, width, area.horizontalScrollBar().maximum())
                assert option.isVisible() and option.width() >= option.minimumSizeHint().width(), (
                    code, width, option.width(), option.minimumSizeHint().width())
            shot(panel, "{}-{}".format(code, width))
        panel.mode.setCurrentIndex(0)
        assert panel.validate(), panel.check_label.text()
        assert {"en": "frames", "ja": "フレーム", "zh": "帧"}[code] in panel.check_label.text()
        panel.mode.setCurrentIndex(initial[0])
        panel.setFixedSize(355, 730)
        for index in range(panel.tabs.count()):
            panel.tabs.setCurrentIndex(index)
            yield 80
            if code == "en":
                for control in panel.findChildren(QtWidgets.QWidget):
                    if not control.isVisible() or control is panel.language:
                        continue
                    for text in (control.toolTip(), control.text() if isinstance(
                            control, (QtWidgets.QLabel, QtWidgets.QAbstractButton)) else ""):
                        assert not re.search("[一-鿿ぁ-ヿ]", text), text
                    if isinstance(control, QtWidgets.QComboBox):
                        for i in range(control.count()):
                            assert not re.search("[一-鿿ぁ-ヿ]", control.itemText(i)), control.itemText(i)
            area = panel.tabs.currentWidget()
            assert not area.horizontalScrollBar().maximum(), (code, index)
            log("{} {} scroll {}".format(code, index, area.horizontalScrollBar().maximum()))
        panel.select_item(panel.tree_items["Solver"], 0)
        assert cmds.ls(selection=True) == [solver]
        log("Checked " + code)
    yield from check_stitch_layout(panel, cloth, shot)
    manager.close()
    yield 300
    panel = manager.show()
    yield 400
    assert panel.language.currentData() == "ja" and panel.create.text() == "クロス作成"
    assert "UI error" not in (root / "steps.log").read_text(encoding="utf-8")
    manager.close()
