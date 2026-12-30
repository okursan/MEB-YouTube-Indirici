"""JSON tabanlı kalıcı uygulama ayarları deposu."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from meb_ytd.domain.models import (
    AppSettings,
    ClipCutMode,
    DownloadMode,
    OutputFormat,
    ThemeMode,
    VideoProfile,
)

_VALID_MODES = {m.value for m in DownloadMode}
_VALID_OUTPUT_FORMATS = {f.value for f in OutputFormat}
_VALID_PROFILES = {p.value for p in VideoProfile}
_VALID_THEMES = {t.value for t in ThemeMode}
_VALID_CLIP_MODES = {c.value for c in ClipCutMode}
_VALID_BROWSERS = {"auto", "edge", "chrome", "firefox", "brave", "opera", "none"}


class SettingsStore:
    """Kullanıcı ayarlarını settings.json dosyasında güvenle saklar."""

    def __init__(self, settings_file: Path, default_output_dir: Path) -> None:
        self.settings_file = settings_file
        self.default_output_dir = default_output_dir

    def load(self) -> AppSettings:
        defaults = AppSettings(output_dir=str(self.default_output_dir))
        if not self.settings_file.exists():
            return defaults

        try:
            raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return defaults
        except (OSError, json.JSONDecodeError):
            return defaults

        valid_fields = asdict(defaults)
        merged: dict[str, object] = {}
        for key, default_val in valid_fields.items():
            val = raw.get(key, default_val)
            if isinstance(default_val, bool):
                merged[key] = val if isinstance(val, bool) else default_val
            elif isinstance(default_val, int):
                merged[key] = val if (isinstance(val, int) and not isinstance(val, bool) and val >= 0) else default_val
            elif isinstance(default_val, str):
                merged[key] = val if isinstance(val, str) else default_val
            else:
                merged[key] = val

        if not str(merged.get("output_dir") or "").strip():
            merged["output_dir"] = str(self.default_output_dir)
        if merged["default_mode"] not in _VALID_MODES:
            merged["default_mode"] = defaults.default_mode
        if merged["default_output_format"] not in _VALID_OUTPUT_FORMATS:
            merged["default_output_format"] = (
                OutputFormat.MP3.value
                if merged["default_mode"] == DownloadMode.MP3.value
                else OutputFormat.MP4.value
            )
        if merged["default_profile"] not in _VALID_PROFILES:
            merged["default_profile"] = defaults.default_profile
        if merged["theme"] not in _VALID_THEMES:
            merged["theme"] = defaults.theme
        if merged["clip_cut_mode"] not in _VALID_CLIP_MODES:
            merged["clip_cut_mode"] = defaults.clip_cut_mode
        if str(merged["browser_cookies"]).lower() not in _VALID_BROWSERS:
            merged["browser_cookies"] = defaults.browser_cookies
        else:
            merged["browser_cookies"] = str(merged["browser_cookies"]).lower()
        if not str(merged.get("filename_template") or "").strip():
            merged["filename_template"] = defaults.filename_template
        merged["proxy_url"] = str(merged.get("proxy_url") or "").strip()
        merged["default_audio_lang"] = str(merged.get("default_audio_lang") or "").strip().lower()
        merged["last_seen_release_notes_version"] = str(
            merged.get("last_seen_release_notes_version") or ""
        ).strip()

        return AppSettings(**merged)  # type: ignore[arg-type]

    def save(self, settings: AppSettings) -> None:
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.settings_file.with_suffix(".json.tmp")
        payload = json.dumps(asdict(settings), ensure_ascii=False, indent=2)
        tmp_path.write_text(payload, encoding="utf-8")
        tmp_path.replace(self.settings_file)
