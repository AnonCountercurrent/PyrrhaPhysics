"""Validate the staged language catalogs without opening a Maya window."""
import ast
from collections import Counter
from pathlib import Path
import re
from string import Formatter
import sys
from unittest.mock import patch


# Keep symbols independent of the display language. Exclude possessives and
# format specifications such as {mm:.6g} and {:.2%} from the literal text.
UNITS = re.compile(
    r"(?<![\w.'’])(?:mm/s|m/s²|m/s|g/m²|N·m|N/m|1/s|1/m|rad/m|mm²|mm|cm|"
    r"fps|px|Pa|ms|MiB|[mNsg](?!['’]))(?!\w)|[°%]")

# Preserve named tools, shortcut keys, axes and explicit numerical limits.
FIXED = re.compile(
    r"PyrrhaReviewWorker|PyrrhaBakeWorker\.exe|Pyrrha|mayapy(?:\.exe)?|engine\.log|"
    r"Alembic|CUDA|XYZ|\+Y|Esc(?![A-Za-z])|vtx|RGB|MAS(?![A-Za-z])|"
    r"(?<![A-Za-z])Q(?![A-Za-z])|[0-9]+[.,][0-9]+|[0-9]{2,}")

# A translation can refer to the same UV set once instead of twice.
IDENTIFIERS = re.compile(
    r"(?<![a-zA-Z])(?:[ABXYZ]|v2|P95|RMS|FEM|Maya)(?![a-zA-Z])|UV|F(?=\{)"
    r"|Stitch|Surface|Goal|Grab|Attach|Pin|Hold")


# Fixed captions are captured by PanelText after construction. Unlike a
# dynamic tr() call, a missing entry would otherwise be silently skipped.
CAPTION_CALLS = {
    "button", "compact", "description", "info", "section", "fields", "ModeTabs",
    "QLabel", "QCheckBox", "QPushButton", "QGroupBox", "QRadioButton",
    "addItem", "addItems", "addRow", "setText", "setTitle", "setToolTip",
    "setWindowTitle", "setPlaceholderText", "setSpecialValueText",
    "setHeaderLabels", "setHorizontalHeaderLabels", "notice_key",
}


def check_reference(path, call, english):
    name = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
    if name in ("tr", "StatusText") and call.args and isinstance(call.args[0], ast.Str):
        key = call.args[0].s
        assert key in english, (path, call.lineno, key)
    elif name in CAPTION_CALLS:
        # Include the labels in form rows and static option lists. Stop at
        # expressions and other calls, which can carry paths or user data.
        pending = list(call.args)
        while pending:
            arg = pending.pop()
            if isinstance(arg, (ast.List, ast.Tuple)):
                pending.extend(arg.elts)
            elif isinstance(arg, ast.Str) and re.search("[一-鿿]", arg.s):
                assert arg.s in english, (path, arg.lineno, arg.s)


def signature(text):
    parts = list(Formatter().parse(text))
    fields = [(key, spec, conversion) for _, key, spec, conversion in parts if key is not None]
    literal = " ".join(part for part, _, _, _ in parts)
    units = UNITS.findall(literal)
    return fields, units, text.count("\n"), Counter(FIXED.findall(literal))


def check_catalogs(package):
    from pyrrha_physics import i18n
    from pyrrha_physics.messages import catalog

    assert i18n.tr("创建布料") == "创建布料"
    # Importing the panel should load only its English fallback.
    prefix = "pyrrha_physics.locales."
    assert {m[len(prefix):] for m in sys.modules if m.startswith(prefix)} == {"en"}
    with patch.object(i18n, "_translations", {}):
        assert i18n.tr("创建布料") == "Create Cloth"
        assert i18n.tr("pyrClothShape1") == "pyrClothShape1"
    assert len(set(i18n.LANGUAGES.values())) == len(i18n.LANGUAGES)
    assert i18n.RIGHT_TO_LEFT <= i18n.LANGUAGES.keys()
    expected = {code.lower().replace("-", "_") for code in i18n.LANGUAGES if code != "zh"}
    installed = {p.stem for p in (package / "locales").glob("*.py") if p.name != "__init__.py"}
    assert expected == installed, expected ^ installed
    for code in i18n.LANGUAGES:
        assert i18n.language_for_locale(code) == code
        if code == "zh":
            continue
        entries = catalog(code)
        assert entries.keys() == i18n.ENGLISH.keys(), (code, entries.keys() ^ i18n.ENGLISH.keys())
        assert entries["创建布料"] != "创建布料", code
        # Identical translations can turn an action into its opposite.
        for first, second in (("满足要求", "清除"), ("开", "关"),
                              ("通过", "检查未通过"), ("通过 · ", "阻断 · "),
                              ("正面", "反面"), ("仅正面", "仅反面"),
                              ("挂载所选两件", "解除两件挂载"), ("挂载失败 · ", "解除失败 · "),
                              ("已暂停 · ", "已停用 · "), ("本件自碰撞", "自交面"),
                              ("最坏点绘制权重", "满强度最坏点权重"), ("是", "否"), ("正", "反"),
                              ("有现场", "仅状态"), ("跟随超限", "余量不足"),
                              ("动画目标", "求解代理"), ("超限", "范围内"),
                              ("此线未穿过布面", "沿布面擦过，穿布次数不确定"),
                              ("新建片段", "工程片段"), ("核对当前场景", "确认创建预览"),
                              ("历史摘要 · 尚未复核", "已独立复核"),
                              ("核对预览材质", "确认安装预览材质"), ("已核验", "待核验"),
                              ("检查图层", "确认发布"), ("整帧归零", "只用选中层")):
            assert entries[first].strip() != entries[second].strip(), (code, first, second)
        for source, value in entries.items():
            assert isinstance(value, str) and value.strip() and "\ufffd" not in value, (code, source)
            original = signature(source)
            translated = signature(value)
            assert original[:3] == translated[:3], (code, source, value)
            missing = original[3] - translated[3]
            missing_ids = set(IDENTIFIERS.findall(source)) - set(IDENTIFIERS.findall(value))
            assert not missing and not missing_ids, (code, source, missing, missing_ids, value)
            if code not in ("ja", "zh-TW"):
                assert not re.search("[一-鿿ぁ-ヿ]", value), (code, source, value)
    for path in (package / "locales").glob("*.py"):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_bytes())
        tables = [node for node in ast.walk(tree) if isinstance(node, ast.Dict)]
        assert len(tables) == 1 and len(tables[0].keys) == len(i18n.ENGLISH), path

    # Report missing constant keys at the call site, even when English fallback
    # would keep the control functional.
    # Also cover designer captions collected by PanelText. Use complete
    # literal templates so that obsolete entries can be detected here.
    unused = set(i18n.ENGLISH)
    for path in package.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.Str):
                unused.discard(node.s)
            elif isinstance(node, ast.Call):
                check_reference(path, node, i18n.ENGLISH)
    assert not unused, sorted(unused)


def check_status_messages():
    """Guard against reversed decisions that still pass the format checks."""
    from pyrrha_physics.messages import catalog

    sw = catalog("sw")
    assert sw["通过"] == "Imefaulu" and sw["阻断"] == "Imezuiwa"
    assert "imefaulu" in sw["{} · {} 帧 · {} 点 · {} 面\n当前帧检查通过，采集时逐帧核对拓扑。"]
    for source in ("检查未通过", "检查未通过 · ", "检查未通过 · {}\n{}", "显示原始回绑，未通过验收。"):
        assert "haukufaulu" in sw[source], (source, sw[source])
    for source in ("两件与所有启用碰撞体的起始距离均通过。", "两件的起始间距通过。没有启用的碰撞体。"):
        assert "umefaulu" in sw[source], (source, sw[source])
    cancelled = "已取消，不使用本次结果。"
    assert "hayatatumika" in sw[cancelled]
    ha = catalog("ha")
    assert "Ba za a yi amfani" in ha[cancelled]
    sides = ha["距离内 · 正面 {} · 反面 {} · 方向不明 {}"].format(11, 22, 33)
    assert "Gaba 11" in sides and "Baya 22" in sides, sides


def check_measurements():
    from pyrrha_physics import i18n

    source = "表面距离 {:.6f} mm · 要求 {:.6f} mm · 余量 {:+.6f} mm · {}"
    with patch.object(i18n, "_translations", None), patch.object(i18n, "_language", "zh"):
        for code in sorted(i18n.RIGHT_TO_LEFT) + ["en", "zh"]:
            i18n._activate(code)
            previous = i18n._translations
            i18n._activate(code)
            assert i18n._translations is previous, code
            text = i18n.tr(source).format(.8, 1., -.2, "cloth_A")
            assert ("\u200e-0.200000 mm\u200e" in text) == (code in i18n.RIGHT_TO_LEFT), (code, text)
            assert "cloth_A" in text and "0.800000 mm" in text
            assert "\u200e" not in (i18n.catalog(code) or {}).get(source, source)
            assert i18n.tr("sample 18.5 mm") == "sample 18.5 mm"
            frames = i18n.tr("{} · {} · {} – {} 帧\n{:g} fps · {:,} 点").format("v01", "cloth", -1, 3, 30, 6)
            if code in i18n.RIGHT_TO_LEFT:
                assert "\u200e-1 – 3\u200e" in frames, (code, frames)
            link = i18n.tr("第 {} 帧 · {}").format(-1, "0001")
            assignment = i18n.tr("{}    ·    UV {}    ·    当前 {:g} 帧 → {}\n确认后将再次核对文件，可一次撤销。").format(
                "cloth_A", "second", -1, "0001")
            assert ("\u200e-1\u200e" in link) == (code in i18n.RIGHT_TO_LEFT), (code, link)
            assert ("\u200e-1 → 0001\u200e" in assignment) == (code in i18n.RIGHT_TO_LEFT), (code, assignment)
            assert "\u200ecloth_A" not in assignment and "\u200esecond" not in assignment
            coverage = i18n.tr("Z ≤ 0 占 {:.3%} · 超 {:g} mm 占 {:.2%}").format(.125, 3, .75)
            assert all(v in coverage for v in ("12.500%", "3 mm", "75.00%")), (code, coverage)
            # Bidi markers must stay outside all format fields, even in
            # hidden reports that the GUI tests may not have populated.
            for key, value in (i18n.catalog(code) or {}).items():
                translated = i18n.tr(key)
                assert translated.replace("\u200e", "").replace("\u200f", "") == value, (code, key)
                assert signature(translated)[0] == signature(value)[0], (code, key)


def check_task_captions():
    from pyrrha_physics import i18n
    source = "已安装 {}，请重新采集并检查后再烘焙。"
    # A node can legitimately have the same name as a translation key.
    name = "创建布料"
    with patch.object(i18n, "_translations", None), patch.object(i18n, "_language", "zh"):
        event = i18n.StatusText(source, name)
        for code in i18n.LANGUAGES:
            i18n._activate(code)
            assert i18n.current_text(event) == i18n.tr(source).format(name)
            assert str(event) == source.format(name) and i18n.current_text(name) == name


def check_launcher():
    from pyrrha_physics.i18n import LANGUAGES
    launcher = Path(__file__).resolve().parents[2] / "Tools" / "Open-Maya.ps1"
    script = launcher.read_text(encoding="utf-8")
    options = re.search(r"ValidateSet\(([^)]+)\)\]\[string\]\$Language", script)
    assert options and re.findall(r'"([^"]+)"', options.group(1)) == list(LANGUAGES)


def check_locales():
    from pyrrha_physics.i18n import language_for_locale
    cases = {
        "zh_CN": "zh", "zh-Hans": "zh", "zh_tw": "zh-TW", "zh_Hant_HK": "zh-TW",
        "zh-HK": "zh-TW", "zh-MO": "zh-TW", "en_US": "en", "ja_JP": "ja",
        "fr_CA": "fr", "es_MX.UTF-8": "es", "pt_BR": "pt", "ar_SA": "ar",
        "ar_EG": "arz", "pcm_NG": "pcm", "pa_PK": "pnb", "pa_Arab": "pnb",
        "zh-Hans-HK": "zh", "zh-Hant-CN": "zh-TW", " PA-arab-PK ": "pnb",
        "pa_IN": None, "fil_PH": "tl", "unknown": None, None: None, 1: None,
    }
    for locale, expected in cases.items():
        assert language_for_locale(locale) == expected, locale


def check_readmes(repo, languages, catalog):
    """Compare structure and runnable examples with the English edition."""
    folder = repo / "Docs" / "Readme"
    # The original Simplified Chinese file uses the region suffix.
    filenames = {"zh": "zh-CN"}
    editions = {code: folder / ("README." + filenames.get(code, code) + ".md")
                for code in languages if code != "en"}
    editions["en"] = repo / "README.md"
    index = folder / "README.md"
    assert set(folder.glob("README.*.md")) == set(editions.values()) - {editions["en"]}
    assert not list(repo.glob("README.*.md"))

    def links(page, text):
        for url in re.findall(r"\]\(([^)]+)\)", text):
            if url.startswith(("https://", "http://")):
                yield url
                continue
            path, _, anchor = url.partition("#")
            target = (page.parent / path).resolve() if path else page.resolve()
            assert target.exists(), (page, url)
            if anchor and target.suffix == ".md":
                headings = re.findall(r"^#+ +(.+)$", target.read_text(encoding="utf-8"), re.M)
                slugs = {re.sub(r"[^\w -]", "", h.strip().lower()).replace(" ", "-") for h in headings}
                assert anchor in slugs, (page, url)
            yield target.relative_to(repo).as_posix() + "#" + anchor

    # These are menu directions that readers follow literally, including
    # the distinction between common samples and interpolated playback.
    captions = (
        "配置", "材质", "约束", "运行", "缓存", "回绑", "输出", "调试",
        "长带预设", "严格收敛", "最多 320 次迭代", "到迭代最多的子步",
        "牵引与松手…", "抓取净距…", "长带分段释放…", "入口截面与目标扫描…",
        "记录子步位置", "比较共同记录的子步", "使用所选点", "恢复整件",
        "间距对象", "间隔内位置", "最小间隙", "比较面", "逐点回读最近序列…",
        "单帧拟合…", "连续拟合与预览…", "连续贴图…",
        "抓取诊断…", "局部加密预览…", "预览配对…", "查看对应…", "局部层序…",
    )

    def edition_signature(code, page):
        text = page.read_text(encoding="utf-8")
        assert "\ufffd" not in text and not re.search(r"\{\d+\}", text), page
        prose = " ".join(text.split())
        translations = catalog(code)
        for key in captions:
            label = translations[key] if translations is not None else key
            assert label in prose, (page, label)
        targets = list(links(page, text))
        assert "Docs/Readme/README.md#" in targets, page
        if page != editions["en"]:
            assert "README.md#" in targets, page
        # Navigation differs between editions. The remaining links, lists,
        # examples and command-line options must stay in sync.
        body = Counter(url for url in targets if not url.startswith(("README.", "Docs/Readme/README.")))
        fences = re.findall(r"^```[^\n]*\n.*?^```$", text, re.M | re.S)
        inline = Counter(re.findall(r"`([^`\n]+)`", text))
        outline = re.findall(r"^(#+|-|\d+\.) ", text, re.M)
        # A translation can describe two parameters with a shared unit.
        symbols = set(re.findall(r"(?<![a-zA-Z/])(?:mm|cm|fps|g/m²|m/s²|Pa|N·m)(?![a-zA-Z/])", text))
        # Preserve quantities even if the prose uses a decimal comma.
        measures = re.findall(r"([0-9]+(?:[.,][0-9]+)?)\s*(mm|cm|fps)(?![a-zA-Z])", prose)
        quantities = Counter((value.replace(",", "."), unit) for value, unit in measures)
        return body, fences, inline, outline, symbols, quantities

    contents = index.read_text(encoding="utf-8")
    navigation = set(links(index, contents))
    english = edition_signature("en", editions["en"])
    for code, page in editions.items():
        assert page.relative_to(repo).as_posix() + "#" in navigation, code
        assert "`" + code + "`" in contents and languages[code] in contents, code
        assert edition_signature(code, page) == english, page


if __name__ == "__main__":
    scripts = Path(sys.argv[1]).resolve() / "scripts"
    sys.path.insert(0, str(scripts))
    check_catalogs(scripts / "pyrrha_physics")
    check_locales()
    check_status_messages()
    check_measurements()
    check_task_captions()
    check_launcher()
    from pyrrha_physics.messages import LANGUAGES, catalog
    check_readmes(Path(__file__).resolve().parents[2], LANGUAGES, catalog)
