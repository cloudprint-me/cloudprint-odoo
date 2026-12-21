import json
from functools import lru_cache
from pathlib import Path

LANGUAGES = {
    "ru": "Русский",
    "en": "English",
    "pl": "Polski",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "it": "Italiano",
    "uk": "Українська",
    "lt": "Lietuvių",
    "tr": "Türkçe",
    "ar": "العربية",
    "zh": "简体中文",
    "ja": "日本語",
    "ko": "한국어",
}


def language(code: str | None) -> str | None:
    base = (code or "").replace("-", "_").split("_")[0].lower()
    return base if base in LANGUAGES else None


@lru_cache(maxsize=len(LANGUAGES))
def catalog(code: str) -> dict[str, str]:
    path = Path(__file__).parent / "static" / "locales" / f"{language(code) or 'en'}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def print_language(company) -> str:
    return language(company.sudo().cp_print_lang) or language(company.partner_id.lang) or "en"
