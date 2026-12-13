"""Daemon status report, wallpaper listing and diagnostics."""

from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path
from . import __version__, paths
from . import desktop_icons as icons_mod
from . import engine as engine_mod
from .catalog import CatalogError
from .engine import EngineError
from .fullscreen import WindowWatcher
from .shell import run_text

LOG = logging.getLogger("wallora.daemon")


class StatusService:
    """Service: methods run on the daemon core, held as self.core."""

    def __init__(self, core) -> None:
        self.core = core

    def status(self) -> dict:
        with self.core.lock:
            for process in self.core.processes.values():
                process.poll()
            display_status = []
            for display in self.core.displays:
                name = display.name
                process = self.core.processes.get(name)
                ref = self.core.config.assignment(name)
                entry = self.core.catalog.by_ref.get(ref) if ref else None
                if entry is None and ref:
                    try:
                        entry = self.core.catalog.resolve(ref)
                    except CatalogError:
                        entry = None
                settings = self.core.config.effective(name)
                level = self.core.windows.levels.get(name, "none")
                display_status.append(
                    {
                        "display": display.to_dict(),
                        "assignment": ref,
                        "wallpaper": entry.to_dict() if entry else None,
                        "process": process.status() if process else None,
                        "error": self.core.errors.get(name),
                        # Why the wallpaper is or is not running: what the window
                        # detector sees and what the settings say to do about it.
                        "window": {
                            "level": level,
                            "action": WindowWatcher.level_action(settings, level),
                            "pause_on_fullscreen": bool(settings.get("pause_on_fullscreen", True)),
                            "fullscreen_action": settings.get("fullscreen_action"),
                            "pause_on_window": settings.get("pause_on_window"),
                        },
                    }
                )
            try:
                resolved = engine_mod.resolve_engine(self.core.config, self.core.steam)
                engine_status = {
                    "binary": str(resolved.binary),
                    "assets": str(resolved.assets),
                    "warnings": resolved.warnings,
                }
            except EngineError as exc:
                engine_status = {"binary": None, "assets": None, "warnings": [str(exc)]}
            try:
                backend = engine_mod.choose_backend(requested=self.core.config.engine.get("backend", "auto"))
            except EngineError as exc:
                backend = f"error: {exc}"
            return {
                "version": __version__,
                "pid": os.getpid(),
                "uptime": round(time.time() - self.core.started_at, 1),
                "config": str(self.core.config_path),
                "socket": str(paths.socket_file()),
                "session": engine_mod.detect_session().__dict__,
                "backend": backend,
                "paused": self.core._global_paused,
                "battery_paused": self.core.power.battery_paused,
                "battery_fps_limited": self.core.power.battery_limited,
                "screen_locked": self.core.power.locked,
                "user_idle": self.core.power.idle,
                "fullscreen": dict(self.core.windows.levels),
                "engine": engine_status,
                "steam": self.core.steam.to_dict(),
                "catalog": {
                    "total": len(self.core.catalog.entries),
                    "supported": sum(1 for e in self.core.catalog.entries if e.supported),
                    "by_type": {
                        kind: sum(1 for e in self.core.catalog.entries if e.type == kind)
                        for kind in ("scene", "video", "web", "application", "unknown")
                    },
                    "errors": self.core.catalog.errors[-10:],
                },
                "displays": display_status,
                "processes": {name: proc.status() for name, proc in self.core.processes.items()},
                "errors": self.core.errors,
                "warnings": self.core.steam.warnings,
            }

    def list_wallpapers(self, **filters) -> list[dict]:
        return [entry.to_dict() for entry in self.core.catalog.list(**filters)]

    def doctor(self) -> list[dict]:
        checks: list[dict] = []

        def add(check_id: str, ok: bool | None, detail: str, fix: str = "") -> None:
            checks.append({"id": check_id, "ok": ok, "detail": detail, "fix": fix})

        session = engine_mod.detect_session()
        add(
            "session",
            True,
            f"XDG_SESSION_TYPE={session.session_type}, desktop={session.desktop or 'unknown'}",
        )
        try:
            backend = engine_mod.choose_backend(requested=self.core.config.engine.get("backend", "auto"))
            add("backend", True, f"Selected compositor backend: {backend}")
        except EngineError as exc:
            backend = ""
            add("backend", False, str(exc), "Install the GNOME extension / enable XWayland")

        try:
            resolved = engine_mod.resolve_engine(self.core.config, self.core.steam)
            add("engine", True, f"Renderer: {resolved.binary}")
            add(
                "assets",
                (resolved.assets / "shaders").is_dir(),
                f"Wallpaper Engine assets: {resolved.assets}",
                "Install Wallpaper Engine from Steam or set engine.assets_dir",
            )
        except EngineError as exc:
            resolved = None
            add("engine", False, str(exc), "Run ./install.sh")

        if self.core.steam.engine:
            add("steam_engine", True, f"Steam install: {self.core.steam.engine.root}")
        else:
            add(
                "steam_engine",
                False,
                "Wallpaper Engine was not found in any Steam library",
                "Install Wallpaper Engine from Steam",
            )
        add(
            "workshop",
            bool(self.core.steam.workshop_dirs),
            f"Workshop directories: {', '.join(str(p) for p in self.core.steam.workshop_dirs) or 'none'}",
            "Launch Steam and subscribe to Workshop items",
        )
        add(
            "workshop_content",
            self.core.steam.installed_count > 0,
            f"{self.core.steam.installed_count} Workshop item(s) installed, "
            f"{self.core.steam.subscription_count} subscription(s), {len(self.core.steam.missing)} missing",
            "Open Steam -> Downloads to finish Workshop downloads",
        )
        protocols = engine_mod.wayland_protocols()
        if session.wayland:
            layer_available = "zwlr_layer_shell_v1" in protocols
            if session.is_gnome:
                add(
                    "layer_shell",
                    None,
                    "wlr-layer-shell is not used on GNOME; the XWayland desktop backend is active",
                )
            elif layer_available:
                add("layer_shell", True, "wlr-layer-shell: available")
            elif not protocols:
                add(
                    "layer_shell",
                    None,
                    "wayland-info is not installed, so the compositor's globals cannot be inspected",
                    "sudo dnf install wayland-utils (the layer-shell backend is assumed for KWin/Niri)",
                )
            else:
                add(
                    "layer_shell",
                    False,
                    "wlr-layer-shell: not available on this compositor",
                    "Use KWin, Niri or another wlroots compositor; GNOME needs the XWayland backend",
                )
            if engine_mod.detect_session().is_kde:
                from .kwin_bridge import KWinBridge

                if KWinBridge.available():
                    add("kwin_windows", True, "KWin window detection: dbus and busctl are available")
                else:
                    add(
                        "kwin_windows",
                        False,
                        "KWin window detection is unavailable; pause and unload on KDE will not trigger",
                        "sudo dnf install python3-dbus python3-gobject, then restart wallora",
                    )
            fullscreen = "zwlr_foreign_toplevel_management_v1" in protocols
            add(
                "fullscreen_pause",
                True if fullscreen else (None if protocols else None),
                "wlr-foreign-toplevel-management: "
                + (
                    "available"
                    if fullscreen
                    else (
                        "not available; automatic fullscreen pause is disabled"
                        if protocols
                        else "unknown (install wayland-utils to verify)"
                    )
                ),
                "" if fullscreen else "This is a compositor limitation; FPS limiting still works",
            )
        if not self.core.displays:
            add(
                "displays",
                False,
                "No connected displays were detected",
                "Install wayland-utils (Wayland) or xrandr/kscreen (X11) and check WAYLAND_DISPLAY",
            )
        if session.is_kde and backend == engine_mod.BACKEND_LAYER and self.core.config.engine.get("desktop_icons", True):
            on = bool(self.core.config.engine.get("kde_icons"))
            add(
                "kde_icons",
                on or None,
                "Значки рабочего стола KDE: "
                + ("обход включён (слой background, прозрачные обои Plasma)" if on else "обои закрывают значки Plasma"),
                "" if on else "Выполните `wallora kde-icons on`",
            )
        if backend == engine_mod.BACKEND_X11_DESKTOP:
            helper = paths.find_x11_helper()
            add(
                "x11_helper",
                helper is not None,
                f"XWayland desktop helper: {helper or 'not built'}",
                "Run ./install.sh",
            )
            data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
            if session.is_cinnamon:
                cinnamon = data_home / "cinnamon/extensions/wallora@local/extension.js"
                enabled = "wallora@local" in run_text(
                    ["gsettings", "get", "org.cinnamon", "enabled-extensions"]
                )
                add(
                    "cinnamon_extension",
                    cinnamon.is_file() and enabled,
                    "Cinnamon extension: "
                    + ("installed and enabled" if cinnamon.is_file() and enabled
                       else ("installed but not enabled" if cinnamon.is_file() else "missing")),
                    "Run ./install.sh, then log out and back in (Cinnamon on Wayland reads extensions at login)",
                )
            extension = data_home / "gnome-shell/extensions/wallora@local/extension.js"
            if self.core.config.engine.get("desktop_icons", True) and session.is_gnome:
                icons = icons_mod.status()
                if icons["tool"]:
                    names = ", ".join(item["uuid"] for item in icons["providers"]) or "не установлено"
                    add(
                        "desktop_icons_provider",
                        icons["enabled"],
                        f"Расширение значков рабочего стола: {names}"
                        + (" (включено)" if icons["enabled"] else " (выключено)"),
                        "Выполните `wallora icons` (включит установленное или подскажет, что поставить)",
                    )
            if self.core.config.engine.get("desktop_icons", True):
                add(
                    "gnome_extension",
                    extension.is_file() or not session.is_gnome,
                    f"GNOME Shell extension: {'installed' if extension.is_file() else ('not required' if not session.is_gnome else 'missing')}",
                    "Run ./install.sh and log out/in, then enable 'Wallpaper Engine for Linux'",
                )
            else:
                add(
                    "gnome_extension",
                    None,
                    "GNOME Shell extension: not needed (desktop_icons is off)",
                )
        config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        unit = config_home / "systemd/user/wallora.service"
        add(
            "autostart",
            unit.is_file() or bool(os.environ.get("WPE_SERVICE")),
            f"Systemd user unit: {'installed' if unit.is_file() else ('managed by the current service' if os.environ.get('WPE_SERVICE') else 'missing')}",
            "Run ./install.sh",
        )
        add(
            "audio",
            bool(shutil.which("pactl") or shutil.which("wpctl")),
            "PulseAudio/PipeWire control tools: "
            + (shutil.which("pactl") or shutil.which("wpctl") or "not found"),
            "Install pulseaudio-utils or wireplumber",
        )
        for warning in self.core.steam.warnings:
            add("steam_warning", None, warning)
        return checks
