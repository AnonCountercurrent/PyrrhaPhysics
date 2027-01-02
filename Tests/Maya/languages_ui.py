"""Language, identity and layout checks in an isolated Maya session."""
import re

from maya import cmds
from pyrrha_physics._qt import QtWidgets

from fixture import swatch


def check_stitch_layout(panel, cloth, shot):
    seam = cmds.pyrCreateStitch(clothA=cloth, clothB=cloth, verticesA="0", verticesB="3")
    panel.refresh(force=True)
    panel.tabs.setCurrentIndex(panel.CONSTRAINTS)
    panel.constraints.stitch_mode.setChecked(True)
    stitches = panel.constraints.stitches
    assert stitches.node == seam
    from pyrrha_physics import i18n
    for code in i18n.LANGUAGES:
        panel.language.setCurrentIndex(panel.language.findData(code))
        for width in (230, 355):
            panel.setFixedSize(width, 735)
            yield 150
            area = panel.tabs.currentWidget()
            assert stitches.editor.isVisible()
            assert not area.horizontalScrollBar().maximum(), (code, width)
            for control in (stitches.enabled, stitches.reverse, stitches.by_length):
                assert control.width() >= control.minimumSizeHint().width(), (code, control.text())
            if width == 230 and code in ("en", "ja", "zh", "zh-TW", "ar", "de"):
                shot(panel, code + "-stitch")
    cmds.delete(seam)


def check_form_captions(panel, code):
    """Check fixed labels even if there is no collider or active paint tool."""
    from pyrrha_physics.i18n import ENGLISH, tr

    labels = {label.text() for label in panel.collisions.findChildren(QtWidgets.QLabel)}
    for source in ("接触半径 · mm", "共用摩擦系数", "本件摩擦系数"):
        assert tr(source) in labels, (code, source, labels)
    for palette, prefix in ((panel.constraints.palette, "黑 0 · 白 1"),
                            (panel.wraps.palette, "黑 0 保留原动画")):
        hint, = [key for key in ENGLISH if key.startswith(prefix)]
        labels = [label.text() for label in palette.options.findChildren(QtWidgets.QLabel)]
        assert tr(hint) in labels, (code, hint, labels)


def check_contact_labels(code):
    from pyrrha_physics import layer_start, probe_dialog
    from pyrrha_physics.i18n import tr

    orders = ("between", "inside", "outside", "crossing", "missing", "reversed", "fold", "ambiguous")
    labels = [probe_dialog.order_label(order) for order in orders]
    assert len(set(labels)) == len(orders), (code, labels)

    report = dict(members=[dict(cloth="lining"), dict(cloth="skirt")], firstFace=17, secondFace=94)
    cases = [
        (dict(member=None), ("lining", 17), ("skirt", 94)),
        (dict(member=1, collider="palm", clothFace=42, colliderFace=63), ("skirt", 42), ("palm", 63)),
        (dict(member="self", collider="palm", firstFace=19, secondFace=51), ("palm", 19), ("palm", 51)),
    ]
    for item, left, right in cases:
        text = layer_start.faces(report, item)
        first = tr("{} 面 {}").format(*left)
        second = tr("{} 面 {}").format(*right)
        assert first in text and second in text, (code, text, first, second)


def check_diagnostics(code):
    from pyrrha_physics import failure, failure_dialog, gap_dialog, gap_plot
    from pyrrha_physics.i18n import RIGHT_TO_LEFT, tr

    entry = failure.Entry("abcd1234", "cloth", "key", 1600000000000000000, "", True)
    assert tr("有现场") in entry.label() and tr("仅状态") in entry._replace(recorded=False).label()
    assert failure.explain(failure.CHANGED) == tr(failure.CHANGED)
    assert failure.explain("worker: unknown input") == "worker: unknown input"
    body = dict(target=dict(marginMm=-.001), proxy=dict(marginMm=0.))
    data = dict(colliders=[body], failedIndex=0, toleranceMm=.001, reason="tracking")
    assert "0.5 mm" in failure_dialog.advice(data)
    data["reason"] = "clearance"
    assert not failure_dialog.advice(data)
    body["target"]["marginMm"] = -.003
    assert tr("动画目标") in failure_dialog.advice(data)
    body["proxy"]["marginMm"] = -.004
    hint = failure_dialog.advice(data)
    assert tr("动画目标与求解代理") in hint and "−0.001 mm" in hint, (code, hint)

    empty = dict(state="empty")
    lines = [dict(state=state) for state in gap_plot.EXPLANATION]
    lines.extend(dict(state="measured", slackMm=value) for value in (-.05, 0., .05))
    readings = [gap_plot.reading(line) for line in lines]
    assert len(set(readings)) == len(lines), (code, readings)
    assert "0.05000 mm" in readings[-1] and "0.05000 mm" in readings[-3]
    advice = {gap_dialog.guidance(dict(target=line, proxy=empty)) for line in lines}
    assert len(advice) == 4, (code, advice)
    assert tr("是") != tr("否") and tr("正") != tr("反")
    assert ("\u200e−0.001 mm\u200e" in hint) == (code in RIGHT_TO_LEFT), (code, hint)
    assert ("\u200e0.05000 mm\u200e" in readings[-1]) == (code in RIGHT_TO_LEFT)


def checks(root, log, shot):
    from pyrrha_physics import i18n, manager, menu
    cmds.optionVar(stringValue=(i18n.OPTION, "unknown"))
    swatch()
    cloth = menu.create_cloth()
    panel = manager.show()
    yield 500
    assert panel.language.currentData() == (i18n.language_for_locale(cmds.about(uiLanguage=True)) or "en")
    assert panel.language.count() == len(i18n.LANGUAGES)
    for index in range(panel.language.count()):
        code = panel.language.itemData(index)
        assert panel.language.itemText(index) == i18n.LANGUAGES[code]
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
    expected["zh-TW"] = ("建立布料", "執行", "解算器")
    expected["es"] = ("Crear tela", "Simulación", "Solucionador")
    expected["ar"] = ("إنشاء قماش", "المحاكاة", "محرّك المحاكاة")
    # Switch away from the detected UI language first so a preference is saved.
    initial_language = panel.language.currentData()
    codes = [key for key in i18n.LANGUAGES if key != initial_language]
    for code in codes + [initial_language]:
        panel.tabs.setCurrentIndex(panel.SIMULATION)
        panel.language.setCurrentIndex(panel.language.findData(code))
        yield 120
        assert panel.language.currentData() == code
        assert cmds.optionVar(query=i18n.OPTION) == code
        assert panel.isRightToLeft() == (code in i18n.RIGHT_TO_LEFT)
        check_contact_labels(code)
        check_diagnostics(code)
        check_form_captions(panel, code)
        assert panel.tabs.currentIndex() == panel.SIMULATION
        assert panel.materials.preset.currentIndex() == 2
        assert initial == (panel.mode.currentIndex(), panel.start.value(), panel.end.value(), panel.substeps.value())
        assert panel.nodes["Cloth"] == cloth and panel.nodes["Solver"] == solver
        if initial[0]:
            startup = panel.forces.startup
            assert startup.isVisible() and panel.forces.start_note.isVisible()
            assert startup.currentData()==2 and cmds.getAttr(cloth+".initialization")==2
            options = modes.get(code, tuple(map(i18n.tr, ("常规", "仅接触", "无下坠"))))
            assert tuple(startup.itemText(i) for i in range(3)) == options
            prediction = panel.forces.prediction
            assert prediction.currentData() == 1 and cmds.getAttr(solver+".velocityPrediction") == 1
            options = prediction_modes.get(code, tuple(map(i18n.tr, ("自动 · 大网格", "始终开启", "始终关闭"))))
            assert tuple(prediction.itemText(i) for i in range(3)) == options
            assert "32768" in prediction.toolTip()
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
            source, = [value for value in i18n.ENGLISH if value.startswith(prefix)]
            assert control.toolTip() == i18n.tr(source), (code, source, control.toolTip())
        assert panel.constraints.stitch_mode.text() == {
            "en": "Stitch", "ja": "Stitch · 縫合", "zh": "Stitch · 缝合"}.get(code, i18n.tr("Stitch · 缝合"))
        assert panel.constraints.stitches.enabled.text() == {
            "en": "Enabled", "ja": "縫合を有効化", "zh": "启用缝线"}.get(code, i18n.tr("启用缝线"))
        assert panel.constraints.stitches.join.text() == {
            "en": "Stitch to B", "ja": "B 側と縫合", "zh": "缝到 B 侧"}.get(code, i18n.tr("缝到 B 侧"))
        assert panel.constraints.stitches.by_length.text() == {
            "en": "Match by arc length", "ja": "弧長で対応 · 頂点数不問",
            "zh": "按弧长匹配 · 点数可不同"}.get(code, i18n.tr("按弧长匹配 · 点数可不同"))
        options = panel.constraints.kind
        assert options.itemText(options.findData("goal")) == {
            "en": "Goal · Shape", "ja": "Goal · 目標形状", "zh": "Goal · 目标形状"}.get(code, i18n.tr("Goal · 目标形状"))
        create, simulation, role = expected.get(code, (i18n.tr("创建布料"), i18n.tr("运行"), i18n.tr("解算器")))
        assert panel.create.text() == create, panel.create.text()
        assert panel.mesh_preview.text().replace("\n", " ") == i18n.tr("局部加密预览…")
        assert panel.tree_items["Solver"].text(0) == role, (code, panel.tree_items["Solver"].text(0), role)
        assert panel.tree_items["Solver"].text(1) == solver
        # A 900 px dock may use the page picker at 200% Maya scaling.
        panel.setFixedSize(900, 695)
        yield 100
        if panel.page_picker.isVisible():
            assert panel.page_picker.currentText() == simulation, code
            panel.setFixedSize(1800, 695)
        yield 100
        assert panel.tabs.tabText(panel.SIMULATION) == simulation, code
        bar = panel.tabs.tabBar()
        assert bar.isVisible() and bar.tabToolTip(panel.SIMULATION) == simulation, code
        for j in range(bar.count()):
            rect = bar.tabRect(j)
            assert 0 <= rect.left() <= rect.right() < bar.width(), (code, j, rect)
            assert bar.fontMetrics().horizontalAdvance(bar.tabText(j)) <= rect.width(), (code, j, rect)
        if initial[0]:
            panel.tabs.currentWidget().ensureWidgetVisible(panel.forces.startup)
            if code in expected:
                shot(panel, "{}-startup".format(code))
        for width in (355, 230):
            panel.setFixedSize(width, 710)
            yield 120
            assert panel.tabs.tabToolTip(panel.SIMULATION) == simulation
            assert panel.language.isVisible()
            assert panel.language.width() >= panel.language.minimumSizeHint().width()
            assert not panel.heading.geometry().intersects(panel.locate.geometry()), code
            assert panel.page_picker.isVisible() or panel.tabs.tabBar().isVisible()
            if panel.page_picker.isVisible():
                assert panel.page_picker.currentText() == simulation
            if initial[0]:
                area = panel.tabs.currentWidget()
                option = panel.forces.extended
                area.ensureWidgetVisible(option)
                yield 100
                assert not area.horizontalScrollBar().maximum(), (code, width, area.horizontalScrollBar().maximum())
                for control in (option, panel.forces.strict, panel.forces.preset):
                    assert control.isVisible() and control.width() >= control.minimumSizeHint().width(), (
                        code, width, control.text(), control.width(), control.minimumSizeHint().width())
            if width == 230 or code in expected:
                shot(panel, "{}-{}".format(code, width))
        panel.mode.setCurrentIndex(0)
        assert panel.validate(), panel.check_label.text()
        message = i18n.tr("{} · {} 帧 · {} 点 · {} 面\n当前帧检查通过，采集时逐帧核对拓扑。")
        assert panel.check_label.text().endswith(message.split("\n")[-1]), code
        panel.mode.setCurrentIndex(initial[0])
        # Resize while the other pages are hidden. Qt 5 sometimes keeps a
        # stale minimum width in a hidden layout without showing a scrollbar.
        for width in (355, 230):
            panel.setFixedSize(width, 730)
            yield 60
            for index in range(panel.tabs.count()):
                panel.tabs.setCurrentIndex(index)
                yield 55
                area = panel.tabs.currentWidget()
                page = area.widget()
                rect = page.childrenRect()
                assert not area.horizontalScrollBar().maximum(), (code, width, index)
                assert 0 <= rect.left() and rect.right() < page.width(), (code, width, index, rect)
                if code not in ("zh", "zh-TW", "ja") and width == 355:
                    for control in panel.findChildren(QtWidgets.QWidget):
                        if not control.isVisible() or control is panel.language:
                            continue
                        for text in (control.toolTip(), control.text() if isinstance(
                                control, (QtWidgets.QLabel, QtWidgets.QAbstractButton)) else ""):
                            assert not re.search("[一-鿿ぁ-ヿ]", text), text
                        if isinstance(control, QtWidgets.QComboBox):
                            for i in range(control.count()):
                                assert not re.search("[一-鿿ぁ-ヿ]", control.itemText(i)), control.itemText(i)
        panel.select_item(panel.tree_items["Solver"], 0)
        assert cmds.ls(selection=True) == [solver]
        log("Checked " + code)
    yield from check_stitch_layout(panel, cloth, shot)
    panel.language.setCurrentIndex(panel.language.findData("zh-TW"))
    manager.close()
    yield 300
    panel = manager.show()
    yield 400
    assert panel.language.currentData() == "zh-TW" and panel.create.text() == "建立布料"
    panel.language.setCurrentIndex(panel.language.findData("ja"))
    assert panel.create.text() == "クロス作成"
    check_form_captions(panel, "ja")
    assert "UI error" not in (root / "steps.log").read_text(encoding="utf-8")
    manager.close()
