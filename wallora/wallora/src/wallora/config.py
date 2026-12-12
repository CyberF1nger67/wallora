"""Persistent user configuration.

Only assignments and preferences live here.  Wallpaper files stay in Steam's
library and Workshop directories.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from . import paths
from .i18n import normalise_language
from .options import (
    BOOLEAN_KEYS,
    CHOICES,
    DISPLAY_OVERRIDES,
    GLOBAL_EXTRA_KEYS,
    GLOBAL_KEYS,
    OPTIONS,
    WALLPAPER_KEYS,
    coerce_option,
)


__all__ = [
    "BOOLEAN_KEYS",
    "CHOICES",
    "Config",
    "DISPLAY_OVERRIDES",
    "GLOBAL_EXTRA_KEYS",
    "GLOBAL_KEYS",
    "OPTIONS",
    "PICKER_CHOICES",
    "PRESETS",
    "WALLPAPER_KEYS",
    "coerce_global_value",
    "coerce_option",
    "coerce_wallpaper_value",
]


# Picker: GTK 4 only. An old "tk" value in the config is replaced with "auto".
PICKER_CHOICES = ("auto", "gtk")

DEFAULTS: dict[str, Any] = {
    "version": 2,
    "enabled": True,
    "engine": {
        "binary": None,
        "assets_dir": None,
        "backend": "auto",
        "fps": 30,
        "scaling": "fill",
        "clamping": "clamp",
        "volume": 80,
        "muted": False,
        "audio_reactive": True,
        "automute": True,
        "hwdec": "auto",
        "render_scale": 1.0,
        "transcode_video": True,
        "texture_quality": "full",
        "texture_filter": "default",
        "pause_on_fullscreen": True,
        "fullscreen_pause_only_active": True,
        "pause_on_battery": False,
        "battery_action": None,
        "battery_fps": 15,
        "pause_on_lock": True,
        "pause_on_idle": 0,
        "low_priority": False,
        "pause_on_window": "none",
        "kde_icons": True,
        "fullscreen_action": "unload",
        "fullscreen_check": "",
        "desktop_icons": True,
        "color_scheme": "default",
        "color_temperature": 0,
        "brightness": 0,
        "contrast": 0,
        "saturation": 0,
        "interactive": True,
        "parallax": True,
        "particles": True,
        "layer": "auto",
        "extra_args": [],
        "env": {},
    },
    "ui": {
        # Picker: auto or gtk (GTK 4 is the only picker).
        "picker": "auto",
        # Interface language, changed only by the daemon (set-language).
        "language": "ru",
    },
    "displays": {},
    "wallpapers": {},
}

def coerce_global_value(key: str, value: Any) -> Any:
    """Validate one global setting (engine-wide, applies to every wallpaper)."""
    if key not in GLOBAL_KEYS:
        raise ValueError(f"Unknown setting {key!r}")
    return coerce_option(OPTIONS[key], value)


def coerce_wallpaper_value(key: str, value: Any) -> Any:
    """Validate one per-wallpaper setting and convert it to its stored type."""
    if key not in WALLPAPER_KEYS:
        raise ValueError(f"Unknown wallpaper setting {key!r}")
    return coerce_option(OPTIONS[key], value)


PRESETS = {
    "performance": {
        "render_scale": 0.75,
        "transcode_video": True,
        "texture_quality": "half",
        "texture_filter": "default",
        "fps": 30,
        "muted": True,
        "audio_reactive": False,
        "parallax": False,
        "interactive": False,
        "pause_on_fullscreen": True,
        "hwdec": "auto",
        "particles": False,
        "battery_action": "limit_fps",
        "battery_fps": 15,
        "pause_on_lock": True,
        "pause_on_idle": 10,
        "low_priority": True,
        "pause_on_window": "maximized",
    },
    "balanced": {
        "render_scale": 1.0,
        "transcode_video": True,
        "texture_quality": "full",
        "texture_filter": "default",
        "fps": 30,
        "muted": False,
        "audio_reactive": True,
        "parallax": True,
        "interactive": True,
        "pause_on_fullscreen": True,
        "hwdec": "auto",
        "particles": True,
        "battery_action": "limit_fps",
        "battery_fps": 20,
        "pause_on_lock": True,
        "pause_on_idle": 0,
        "low_priority": True,
        "pause_on_window": "maximized",
    },
    "quality": {
        "render_scale": 1.0,
        "transcode_video": False,
        "texture_quality": "full",
        "texture_filter": "default",
        "fps": 60,
        "muted": False,
        "audio_reactive": True,
        "parallax": True,
        "interactive": True,
        "pause_on_fullscreen": True,
        "hwdec": "auto",
        "particles": True,
        "battery_action": "none",
        "battery_fps": 30,
        "pause_on_lock": False,
        "pause_on_idle": 0,
        "low_priority": False,
        "pause_on_window": "none",
    },
}


def _deep_merge(base: dict, overlay: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _migrate(data: dict) -> dict:
    """Bring a stored config up to the current version, before defaults are merged.

    Version 1 wrote the old default "pause" into every file, so the user never
    chose it. Such files move to the current default once; an explicit choice
    stored by a version-2 file is kept.
    """
    version = data.get("version")
    if not isinstance(version, int) or version < 2:
        engine = data.get("engine")
        if isinstance(engine, dict) and engine.get("fullscreen_action") == "pause":
            engine["fullscreen_action"] = DEFAULTS["engine"]["fullscreen_action"]
    data["version"] = 2
    return data


def _import_legacy_language(config: "Config") -> None:
    """Versions before this one kept the language in CONFIG_DIR/language.

    Moved into config.json once, then the file is removed. Only the daemon calls
    this (through Config.load with create=True), so the picker never writes it.
    """
    legacy = config.path.parent / "language"
    try:
        code = legacy.read_text(encoding="utf-8").strip()
    except OSError:
        return
    config.data.setdefault("ui", {})["language"] = normalise_language(code)
    config.save()
    try:
        legacy.unlink()
    except OSError:
        pass


class Config:
    def __init__(self, path: Path | None = None, data: dict | None = None) -> None:
        self.path = Path(path) if path else paths.config_file()
        data = _migrate(dict(data or {}))
        self.data = _deep_merge(DEFAULTS, data)

    @classmethod
    def load(cls, path: Path | None = None, create: bool = True) -> "Config":
        target = Path(path) if path else paths.config_file()
        data: dict = {}
        if target.is_file():
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = raw
            except (OSError, ValueError):
                # Keep a broken file for debugging but continue with defaults.
                try:
                    target.with_suffix(".broken.json").write_bytes(target.read_bytes())
                except OSError:
                    pass
        has_language = isinstance(data.get("ui"), dict) and "language" in data["ui"]
        config = cls(target, data)
        config.normalise()
        if create and not has_language:
            _import_legacy_language(config)
        if create and not target.exists():
            config.save()
        return config

    def normalise(self) -> None:
        self.data = _deep_merge(DEFAULTS, self.data)
        engine = self.data.setdefault("engine", {})
        engine["fps"] = max(1, min(480, int(engine.get("fps") or 30)))
        engine["volume"] = max(0, min(100, int(engine.get("volume") or 0)))
        engine["scaling"] = str(engine.get("scaling") or "fill")
        engine["clamping"] = str(engine.get("clamping") or "clamp")
        engine["hwdec"] = str(engine.get("hwdec") or "auto")
        if engine.get("fullscreen_action") not in CHOICES["fullscreen_action"]:
            engine["fullscreen_action"] = "unload"
        engine["fullscreen_check"] = str(engine.get("fullscreen_check") or "")
        engine["desktop_icons"] = bool(engine.get("desktop_icons", True))
        for key in BOOLEAN_KEYS:
            if key in engine:
                engine[key] = bool(engine[key])
        if not isinstance(engine.get("extra_args"), list):
            engine["extra_args"] = []
        if not isinstance(engine.get("env"), dict):
            engine["env"] = {}
        ui = self.data.setdefault("ui", {})
        if not isinstance(ui, dict):
            ui = self.data["ui"] = {}
        ui["picker"] = str(ui.get("picker") or "auto").lower()
        if ui["picker"] not in PICKER_CHOICES:
            ui["picker"] = "auto"
        ui["language"] = normalise_language(ui.get("language"))
        wallpapers = self.data.setdefault("wallpapers", {})
        if not isinstance(wallpapers, dict):
            self.data["wallpapers"] = {}
        for ref, values in list(self.data["wallpapers"].items()):
            if not isinstance(values, dict):
                del self.data["wallpapers"][ref]
        displays = self.data.setdefault("displays", {})
        if not isinstance(displays, dict):
            self.data["displays"] = {}
            displays = self.data["displays"]
        for name, value in list(displays.items()):
            if not isinstance(value, dict):
                displays[name] = {"wallpaper": str(value)}
                continue
            if "fps" in value and value["fps"] is not None:
                value["fps"] = max(1, min(480, int(value["fps"])))
            if "volume" in value and value["volume"] is not None:
                value["volume"] = max(0, min(100, int(value["volume"])))
            if "properties" in value and not isinstance(value["properties"], dict):
                value["properties"] = {}

    def save(self) -> None:
        self.normalise()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
        fd, temporary = tempfile.mkstemp(prefix=".config-", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            try:
                os.unlink(temporary)
            except OSError:
                pass

    @property
    def engine(self) -> dict:
        return self.data.setdefault("engine", {})

    @property
    def displays(self) -> dict:
        return self.data.setdefault("displays", {})

    def display(self, name: str) -> dict:
        value = self.displays.get(name)
        if not isinstance(value, dict):
            value = {}
            self.displays[name] = value
        return value

    def assignment(self, name: str) -> str | None:
        value = self.displays.get(name, {})
        if isinstance(value, dict):
            wallpaper = value.get("wallpaper")
            return str(wallpaper) if wallpaper else None
        return str(value) if value else None

    def set_assignment(self, name: str, ref: str, overrides: dict | None = None) -> None:
        entry = self.display(name)
        entry["wallpaper"] = ref
        if overrides:
            for key, value in overrides.items():
                if value is not None and key in DISPLAY_OVERRIDES:
                    entry[key] = value
        self.save()

    def clear_assignment(self, name: str) -> None:
        entry = self.display(name)
        entry.pop("wallpaper", None)
        self.save()

    def set_property(self, name: str, key: str, value) -> None:
        entry = self.display(name)
        properties = entry.get("properties")
        if not isinstance(properties, dict):
            properties = {}
            entry["properties"] = properties
        properties[str(key)] = value
        self.save()

    @property
    def wallpapers(self) -> dict:
        return self.data.setdefault("wallpapers", {})

    def wallpaper_settings(self, ref: str) -> dict:
        """Per-wallpaper settings as stored (only keys the user changed)."""
        stored = self.wallpapers.get(ref)
        return copy.deepcopy(stored) if isinstance(stored, dict) else {}

    def update_wallpaper_settings(self, ref: str, values: dict | None) -> None:
        """Store settings for one wallpaper; a None value resets that key."""
        entry = self.wallpapers.get(ref)
        if not isinstance(entry, dict):
            entry = {}
            self.wallpapers[ref] = entry
        for key, value in (values or {}).items():
            if key not in WALLPAPER_KEYS:
                continue
            if value is None:
                entry.pop(key, None)
                continue
            if key == "properties":
                current = entry.get("properties") if isinstance(entry.get("properties"), dict) else {}
                entry["properties"] = {**current, **coerce_wallpaper_value(key, value)}
            else:
                entry[key] = coerce_wallpaper_value(key, value)
        if not entry:
            self.wallpapers.pop(ref, None)
        self.save()

    def clear_wallpaper_settings(self, ref: str) -> None:
        self.wallpapers.pop(ref, None)
        self.save()

    def effective(self, name: str) -> dict:
        settings = copy.deepcopy(self.engine)
        assignments = self.displays.get(name, {})
        if isinstance(assignments, dict):
            for key in DISPLAY_OVERRIDES:
                if key in assignments and assignments[key] is not None:
                    settings[key] = assignments[key]
        settings["wallpaper"] = self.assignment(name)
        per_wallpaper = self.wallpapers.get(settings["wallpaper"] or "")
        if isinstance(per_wallpaper, dict):
            for key, value in per_wallpaper.items():
                if key == "properties":
                    merged = dict(settings.get("properties") or {})
                    merged.update(value)
                    settings["properties"] = merged
                elif key in WALLPAPER_KEYS:
                    settings[key] = value
        settings["display"] = name
        # The icons layer is only valid once Plasma's wallpaper has been made transparent
        # (its previous settings are kept in kde_backup).  Until then the renderer stays
        # on the bottom layer, so the wallpaper is never hidden under Plasma's own one.
        settings["kde_icons"] = bool(settings.get("kde_icons")) and bool(self.data.get("kde_backup"))
        settings["display"] = name
        return settings

    def apply_preset(self, preset: str, display: str | None = None) -> dict:
        if preset not in PRESETS:
            raise ValueError(f"Unknown preset {preset!r}; choose {', '.join(PRESETS)}")
        values = PRESETS[preset]
        if display:
            entry = self.display(display)
            entry.update(values)
        else:
            self.engine.update(values)
        self.save()
        return values

    def snapshot(self) -> dict:
        return copy.deepcopy(self.data)
