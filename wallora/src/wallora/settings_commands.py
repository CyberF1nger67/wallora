"""Per-display and per-wallpaper settings, presets and Workshop properties."""

from __future__ import annotations

from . import displays as displays_mod
from . import engine as engine_mod
from .config import GLOBAL_KEYS, WALLPAPER_KEYS, PRESETS, coerce_global_value
from .engine import EngineError


class SettingsService:
    """Service: its methods run on the daemon core, held as self.core."""

    def __init__(self, core) -> None:
        self.core = core

    def set_setting(self, key: str, value, display: str | None = None) -> dict:
        from .config import CHOICES

        if key == "kde_icons" and not display:
            return self.set_global_settings({key: value})
        if key in CHOICES and value not in CHOICES[key]:
            raise EngineError(f"{key} must be one of {', '.join(sorted(CHOICES[key]))}")
        with self.core.lock:
            if display and display not in {"all", "*"}:
                target = displays_mod.match_display(self.core.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                entry = self.core.config.display(target.name)
                entry[key] = value
                self.core.config.save()
                changed = [target.name]
            else:
                self.core.config.engine[key] = value
                self.core.config.save()
                changed = [d.name for d in self.core.displays]
            self.core.reconcile("setting changed")
            return {"key": key, "value": value, "displays": changed}


    def set_language(self, language: str) -> dict:
        from .i18n import LANGUAGES, normalise_language

        code = str(language or "").strip().lower()
        if code not in LANGUAGES:
            raise EngineError(f"Unknown language {language!r}")
        with self.core.lock:
            self.core.config.data["ui"]["language"] = normalise_language(code)
            self.core.config.save()
            return {"language": self.core.config.data["ui"]["language"]}

    def apply_preset(self, preset: str, display: str | None = None) -> dict:
        if preset not in PRESETS:
            raise EngineError(f"Unknown preset {preset!r}")
        with self.core.lock:
            if display and display not in {"all", "*"}:
                target = displays_mod.match_display(self.core.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                self.core.config.apply_preset(preset, target.name)
            else:
                self.core.config.apply_preset(preset)
            self.core.reconcile("preset changed")
            return {"preset": preset, "values": PRESETS[preset]}


    def get_wallpaper_settings(self, ref: str) -> dict:
        entry = self.core.catalog.resolve(ref)
        defaults = {key: self.core.config.engine.get(key) for key in WALLPAPER_KEYS if key != "properties"}
        return {
            "ref": entry.ref,
            "title": entry.title,
            "type": entry.type,
            "settings": self.core.config.wallpaper_settings(entry.ref),
            "defaults": defaults,
            "properties": entry.properties,
            "assigned": [d.name for d in self.core.displays if self.core.config.assignment(d.name) == entry.ref],
        }


    def get_global_settings(self) -> dict:
        settings = {key: self.core.config.engine.get(key) for key in sorted(GLOBAL_KEYS)}
        settings["battery_action"] = self.core.power.battery_mode()
        return {"settings": settings}


    def set_global_settings(self, values: dict) -> dict:
        with self.core.lock:
            applied = {}
            for key, value in (values or {}).items():
                if key not in GLOBAL_KEYS:
                    raise EngineError(f"Unknown setting {key!r}")
                applied[key] = coerce_global_value(key, value)
            if "kde_icons" in applied and applied["kde_icons"] != bool(self.core.config.engine.get("kde_icons")):
                error = self.core._apply_kde_icons(self.core._kde_wallpaper_wanted(kde_icons=bool(applied["kde_icons"])))
                if error:
                    raise EngineError(error)
            self.core.config.engine.update(applied)
            self.core.config.save()
            self.core.reconcile("global settings changed")
            if applied.get("desktop_icons"):
                self.core._ensure_desktop_icons()
            return {"settings": applied}


    def set_wallpaper_settings(self, ref: str, values: dict | None, reset: bool = False) -> dict:
        with self.core.lock:
            entry = self.core.catalog.resolve(ref)
            previous = self.core.config.wallpaper_settings(entry.ref)
            if reset:
                self.core.config.clear_wallpaper_settings(entry.ref)
            else:
                self.core.config.update_wallpaper_settings(entry.ref, values or {})
            assigned = [d for d in self.core.displays if self.core.config.assignment(d.name) == entry.ref]
            try:
                for target in assigned:
                    engine_mod.build_spec(
                        entry, target, self.core.config.effective(target.name), self.core.config, self.core.steam
                    )
            except EngineError:
                # Roll back so an invalid value never reaches the renderer.
                if reset:
                    self.core.config.update_wallpaper_settings(entry.ref, previous)
                else:
                    self.core.config.clear_wallpaper_settings(entry.ref)
                    if previous:
                        self.core.config.update_wallpaper_settings(entry.ref, previous)
                raise
            self.core.reconcile("wallpaper settings changed")
            return {
                "ref": entry.ref,
                "settings": self.core.config.wallpaper_settings(entry.ref),
                "displays": [d.name for d in assigned],
            }


    def set_property(self, display: str, key: str, value: str) -> dict:
        with self.core.lock:
            target = displays_mod.match_display(self.core.displays, display)
            if target is None:
                raise EngineError(f"Unknown display {display!r}")
            entry = self.core.config.display(target.name)
            properties = entry.setdefault("properties", {})
            if not isinstance(properties, dict):
                properties = {}
                entry["properties"] = properties
            properties[key] = value
            self.core.config.save()
            self.core.reconcile("property changed")
            return {"display": target.name, "property": key, "value": value}
