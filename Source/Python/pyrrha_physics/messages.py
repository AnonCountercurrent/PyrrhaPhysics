"""Physics Manager language registry. Only registered catalogs can be imported."""
from importlib import import_module

from .locales.en import MESSAGES as ENGLISH


# Keep the original optionVar values and menu order. Names are autonyms.
LANGUAGES = {
    "en": "English",
    "ja": "日本語",
    "zh": "简体中文",
    "zh-TW": "繁體中文",
    "hi": "हिन्दी",
    "es": "Español",
    "ar": "العربية",
    "fr": "Français",
    "bn": "বাংলা",
    "pt": "Português",
    "ru": "Русский",
    "id": "Bahasa Indonesia",
    "ur": "اردو",
    "de": "Deutsch",
    "pcm": "Naijá",
    "arz": "العربية المصرية",
    "mr": "मराठी",
    "vi": "Tiếng Việt",
    "te": "తెలుగు",
    "ha": "Hausa",
    "tr": "Türkçe",
    "pnb": "پنجابی (شاہ مکھی)",
    "sw": "Kiswahili",
    "tl": "Tagalog",
}
RIGHT_TO_LEFT = {"ar", "arz", "ur", "pnb"}


def language_for_locale(locale):
    """Resolve a Maya locale or preference, preserving script and region."""
    if not isinstance(locale, str):
        return None
    parts = locale.strip().lower().replace("_", "-").split(".", 1)[0].split("-")
    language, variants = parts[0], parts[1:]
    if language == "zh":
        if "hans" in variants:
            return "zh"
        if any(part in variants for part in ("hant", "tw", "hk", "mo")):
            return "zh-TW"
    if language == "ar" and "eg" in variants:
        return "arz"
    if language == "pa" and ("arab" in variants or "pk" in variants):
        return "pnb"
    if language == "fil":
        return "tl"
    return language if language in LANGUAGES else None


def catalog(code):
    """Use Python's module cache. Simplified Chinese is the source text."""
    if code not in LANGUAGES:
        raise ValueError("Unsupported panel language")
    if code == "zh":
        return None
    module = code.lower().replace("-", "_")
    return import_module(".locales." + module, __package__).MESSAGES
