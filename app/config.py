"""Application configuration – loads config.yml from the app root."""
import json
import os
from pathlib import Path
from typing import Any

import yaml

_CONFIG_PATH = Path(__file__).parent / "config.yml"
_I18N_DIR = Path(__file__).parent / "i18n"

_raw: dict[str, Any] = {}
_translations: dict[str, dict[str, str]] = {}


def _deep_get(d: dict, *keys, default=None):
    for key in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(key, {})
    return d or default


def load_config() -> dict[str, Any]:
    global _raw
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        _raw = yaml.safe_load(f)
    return _raw


def get(key: str, default=None):
    return _raw.get(key, default)


class _Settings:
    """Typed accessor for config values."""

    @property
    def app_name(self) -> str:
        return _raw.get("app_name", "FelixFixIt")

    @property
    def short_name(self) -> str:
        return _raw.get("short_name", "Felix")

    @property
    def museum_name(self) -> str:
        return _raw.get("museum_name", "Museum")

    @property
    def base_url(self) -> str:
        return _raw.get("base_url", "localhost")

    @property
    def default_language(self) -> str:
        return _raw.get("default_language", "nl")

    @property
    def secret_key(self) -> str:
        return _raw.get("secret_key", "dev-secret-key")

    @property
    def admin_username(self) -> str:
        return _deep_get(_raw, "admin", "username", default="admin")

    @property
    def admin_password(self) -> str:
        return _deep_get(_raw, "admin", "password", default="changeme")

    @property
    def smtp(self) -> dict:
        return _raw.get("smtp", {})

    @property
    def email_templates(self) -> dict:
        return _raw.get("email_templates", {})

    @property
    def upload_limits(self) -> dict:
        return _raw.get("upload_limits", {})

    @property
    def max_issue_photos(self) -> int:
        return _deep_get(_raw, "upload_limits", "max_issue_photos", default=3)

    @property
    def max_file_size_bytes(self) -> int:
        mb = _deep_get(_raw, "upload_limits", "max_file_size_mb", default=10)
        return mb * 1024 * 1024

    @property
    def allowed_image_types(self) -> list[str]:
        return _deep_get(
            _raw, "upload_limits", "allowed_image_types",
            default=["image/jpeg", "image/png", "image/webp"]
        )

    @property
    def allowed_audio_types(self) -> list[str]:
        return _deep_get(
            _raw, "upload_limits", "allowed_audio_types",
            default=["audio/webm", "audio/ogg", "audio/mp4"]
        )

    @property
    def paths(self) -> dict:
        return _raw.get("paths", {})

    @property
    def data_dir(self) -> Path:
        return Path(_deep_get(_raw, "paths", "data_dir", default="/data"))

    @property
    def uploads_dir(self) -> Path:
        return Path(_deep_get(_raw, "paths", "uploads_dir", default="/data/uploads"))

    @property
    def games_dir(self) -> Path:
        return Path(_deep_get(_raw, "paths", "games_dir", default="/data/uploads/games"))

    @property
    def issues_dir(self) -> Path:
        return Path(_deep_get(_raw, "paths", "issues_dir", default="/data/uploads/issues"))

    @property
    def exports_dir(self) -> Path:
        return Path(_deep_get(_raw, "paths", "exports_dir", default="/data/exports"))

    @property
    def features(self) -> dict:
        return _raw.get("features", {})

    @property
    def feature_speech(self) -> bool:
        return _deep_get(_raw, "features", "speech_input", default=True)

    @property
    def feature_keep_posted(self) -> bool:
        return _deep_get(_raw, "features", "keep_me_posted", default=True)

    @property
    def branding(self) -> dict:
        return _raw.get("branding", {})

    @property
    def primary_color(self) -> str:
        return _deep_get(_raw, "branding", "primary_color", default="#1e3a5f")

    def as_template_context(self) -> dict:
        return {
            "app_name": self.app_name,
            "short_name": self.short_name,
            "museum_name": self.museum_name,
            "primary_color": self.primary_color,
            "feature_speech": self.feature_speech,
            "feature_keep_posted": self.feature_keep_posted,
            "max_issue_photos": self.max_issue_photos,
        }


settings = _Settings()


# ── i18n ─────────────────────────────────────────────────────────────────────

def load_translations():
    global _translations
    for lang_file in _I18N_DIR.glob("*.json"):
        lang_code = lang_file.stem
        with open(lang_file, "r", encoding="utf-8") as f:
            _translations[lang_code] = json.load(f)


def get_translator(lang: str):
    """Return a t(key, **kwargs) function for the given language."""
    fallback = _translations.get(settings.default_language, {})
    strings = _translations.get(lang, fallback)

    def t(key: str, **kwargs) -> str:
        text = strings.get(key, fallback.get(key, key))
        if kwargs:
            try:
                text = text.format(**kwargs)
            except (KeyError, ValueError):
                pass
        return text

    return t
