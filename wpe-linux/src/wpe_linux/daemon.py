"""The wpe-linux background daemon.

It keeps one renderer process per monitor, restarts it after crashes, follows
hotplug events, and exposes a small JSON control socket to the CLI.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import __version__, paths
from . import desktop_icons as icons_mod
from . import displays as displays_mod
from . import engine as engine_mod
from . import kde_icons as kde_mod
from . import steam as steam_mod
from .catalog import (
    Catalog,
    CatalogError,
    catalogue_signature,
)
from .config import GLOBAL_KEYS, WALLPAPER_KEYS, Config, PRESETS, coerce_global_value
from .engine import EngineError, EngineProcess, EngineSpec


LOG = logging.getLogger("wpe-linux.daemon")
# Seconds a newly started renderer runs before it is frozen by a pause.
RESUME_WARMUP = 2.0


def _fingerprint_displays(items: list[displays_mod.Display]) -> tuple:
    return tuple(
        (d.name, d.x, d.y, d.width, d.height, d.scale, d.primary) for d in items
    )


class Daemon:
    def __init__(self, config_path: Path | None = None, foreground: bool = True) -> None:
        paths.ensure_runtime_dirs()
        self.foreground = foreground
        self.config = Config.load(config_path)
        self.config_path = self.config.path
        self.steam = steam_mod.discover()
        self.catalog = Catalog(self.steam)
        self.displays: list[displays_mod.Display] = displays_mod.detect()
        self.processes: dict[str, EngineProcess] = {}
        self.specs: dict[str, EngineSpec] = {}
        self.errors: dict[str, str] = {}
        self.stopped = threading.Event()
        self.lock = threading.RLock()
        self.started_at = time.time()
        self._last_display_scan = 0.0
        self._last_steam_scan = 0.0
        self._last_catalog_signature = catalogue_signature(self.steam)
        self._display_signature = _fingerprint_displays(self.displays)
        self._battery_paused = False
        self._battery_limited = False
        self._locked = False
        self._idle = False
        self._global_paused = False
        self._fullscreen: dict[str, str] = {}  # display -> none | window | fullscreen
        self._last_fullscreen_check = 0.0
        self._kde_icons_retry_at = 0.0
        self._niri_watch = None
        self._kwin = None  # KWin window bridge, started only on Plasma
        self._restart_at: dict[str, float] = {}
        self._server = None

    # ------------------------------------------------------------------
    # lifecycle

    def run(self) -> int:
        paths.ensure_runtime_dirs()
        paths.pid_file().write_text(str(os.getpid()) + "\n", encoding="utf-8")
        socket_path = paths.socket_file()
        from .ipc import ControlServer

        def handle_signal(signum, _frame) -> None:
            LOG.info("Received signal %s; shutting down", signum)
            self.request_stop()

        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            try:
                signal.signal(signum, handle_signal)
            except (OSError, ValueError):
                pass

        self._server = ControlServer(self, socket_path)
        self._server.start()
        LOG.info("wpe-linux %s started (socket=%s)", __version__, socket_path)
        if engine_mod.detect_session().is_kde:
            self._start_kwin_bridge()
        try:
            with self.lock:
                self.reconcile("startup")
            self._ensure_desktop_icons()
            while not self.stopped.is_set():
                try:
                    self.tick()
                except Exception:
                    LOG.exception("Unhandled error in main loop")
                self.stopped.wait(1.0)
        finally:
            self.shutdown()
        return 0

    def shutdown(self) -> None:
        if self.stopped.is_set():
            return
        self.stopped.set()
        if self._niri_watch is not None:
            self._niri_watch.stop()
        if self._kwin is not None:
            self._kwin.stop()
            self._kwin = None
        if self._server is not None:
            try:
                self._server.stop()
            except Exception:
                LOG.exception("Failed to stop control server")
            self._server = None
        with self.lock:
            for name in list(self.processes):
                try:
                    self.processes[name].stop()
                except Exception:
                    LOG.exception("Failed to stop renderer for %s", name)
            self.processes.clear()
            self.specs.clear()
            self._sweep_strays("shutdown", keep=set())
            self._wait_for_renderers_gone(5.0)
        try:
            paths.pid_file().unlink()
        except OSError:
            pass
        try:
            paths.socket_file().unlink()
        except OSError:
            pass
        LOG.info("wpe-linux stopped")

    def _renderers_alive(self) -> bool:
        """True while any renderer or X11 helper process of ours still exists."""
        binary = paths.find_engine_binary(self.config.engine.get("binary"))
        helper = paths.find_x11_helper()
        for path in (binary, helper):
            if path is not None and engine_mod._renderer_groups(path):
                return True
        return False

    def _wait_for_renderers_gone(self, timeout: float) -> None:
        """Kill leftover renderers until none is left, so 'stop' really stops everything."""
        deadline = time.monotonic() + timeout
        while True:
            self._sweep_strays("shutdown-retry", keep=set())
            if not self._renderers_alive():
                return
            if time.monotonic() >= deadline:
                LOG.warning("Renderer processes still alive after shutdown; giving up")
                return
            time.sleep(0.2)

    def request_stop(self, *_) -> None:
        self.stopped.set()

    # ------------------------------------------------------------------
    # refresh

    def _refresh_steam(self, force: bool = False) -> bool:
        now = time.monotonic()
        if not force and now - self._last_steam_scan < 15:
            return False
        self._last_steam_scan = now
        state = steam_mod.discover()
        changed = (
            set(state.installed) != set(self.steam.installed)
            or state.subscription_count != self.steam.subscription_count
            or state.engine != self.steam.engine
        )
        self.steam = state
        signature = catalogue_signature(state)
        # Re-reading every project.json costs real time on a big library, so the
        # catalogue is rebuilt only when Steam's state or the folders moved.
        if force or changed or signature != self._last_catalog_signature:
            self.catalog.refresh(state)
        self._last_catalog_signature = signature
        return changed

    def _refresh_displays(self, force: bool = False) -> bool:
        now = time.monotonic()
        if not force and now - self._last_display_scan < 5:
            return False
        self._last_display_scan = now
        current = displays_mod.detect()
        signature = _fingerprint_displays(current)
        if signature != self._display_signature or force:
            self.displays = current
            self._display_signature = signature
            return True
        self.displays = current
        return False

    # ------------------------------------------------------------------
    # reconciliation

    def _battery_mode(self) -> str:
        """What to do on battery power: none, pause or limit_fps."""
        mode = self.config.engine.get("battery_action")
        if mode in {"none", "pause", "limit_fps"}:
            return mode
        # Older configs only have the boolean pause_on_battery.
        return "pause" if self.config.engine.get("pause_on_battery") else "none"

    def _battery_discharging(self) -> bool:
        batteries: list[tuple[bool, bool]] = []
        base = Path("/sys/class/power_supply")
        if not base.is_dir():
            return False
        for entry in base.iterdir():
            try:
                kind = (entry / "type").read_text().strip()
            except OSError:
                continue
            if kind != "Battery":
                continue
            try:
                status = (entry / "status").read_text().strip().lower()
            except OSError:
                status = ""
            try:
                online = (entry / "online").read_text().strip() == "1"
            except OSError:
                online = False
            batteries.append((status in {"discharging", "not charging"}, online))
        if not batteries:
            return False
        return all(discharging or not online for discharging, online in batteries)

    def _battery_state(self) -> tuple[bool, bool]:
        """(paused, fps_limited) because the machine runs on battery."""
        mode = self._battery_mode()
        if mode == "none":
            return False, False
        on_battery = self._battery_discharging()
        return (mode == "pause" and on_battery, mode == "limit_fps" and on_battery)


    @staticmethod
    def _run_text(argv: list[str]) -> str:
        if not argv or shutil.which(argv[0]) is None:
            return ""
        try:
            result = subprocess.run(
                argv, timeout=2, capture_output=True, text=True, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return result.stdout.strip() if result.returncode == 0 else ""

    def _screen_locked(self) -> bool:
        if not self.config.engine.get("pause_on_lock", True):
            return False
        session = os.environ.get("XDG_SESSION_ID")
        argv = ["loginctl", "show-session"] + ([session] if session else []) + ["-p", "LockedHint", "--value"]
        if self._run_text(argv).lower() == "yes":
            return True
        out = self._run_text([
            "gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
            "--object-path", "/org/gnome/ScreenSaver",
            "--method", "org.gnome.ScreenSaver.GetActive",
        ])
        return "true" in out.lower()

    def _user_idle(self) -> bool:
        try:
            minutes = int(self.config.engine.get("pause_on_idle") or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            return False
        out = self._run_text([
            "gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
            "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
            "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime",
        ]) or self._run_text(["xprintidle"])
        # gdbus prints "(uint64 12345,)": the idle time is the last number.
        numbers = re.findall(r"\d+", out)
        return bool(numbers) and int(numbers[-1]) >= minutes * 60_000

    def _refresh_system_pause(self) -> bool:
        """Poll screen lock and idle state. True if either changed."""
        locked, idle = self._screen_locked(), self._user_idle()
        changed = (locked, idle) != (self._locked, self._idle)
        self._locked, self._idle = locked, idle
        return changed

    def _system_paused(self) -> bool:
        return self._global_paused or self._battery_paused or self._locked or self._idle

    @staticmethod
    def _fullscreen_action(settings: dict) -> str:
        """What to do while another window is fullscreen on this monitor."""
        if not settings.get("pause_on_fullscreen", True):
            return "none"
        action = str(settings.get("fullscreen_action") or "unload")
        return action if action in {"pause", "unload"} else "none"

    def _query_fullscreen(self, command: str, display: str) -> bool:
        """Run the user's fullscreen detector; exit status 0 means 'fullscreen'.

        The command gets the monitor name in WPE_DISPLAY so one script can
        answer for each output.
        """
        try:
            argv = shlex.split(command)
        except ValueError:
            return False
        if not argv:
            return False
        env = os.environ.copy()
        env["WPE_DISPLAY"] = display
        try:
            result = subprocess.run(
                argv, env=env, timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    @staticmethod
    def _window_action(settings: dict) -> str:
        """Action while an ordinary (not fullscreen) window is open: always pause, never unload."""
        return "pause" if settings.get("pause_on_window") in {"maximized", "any"} else "none"

    @staticmethod
    def _level_action(settings: dict, level: str) -> str:
        """Action for a monitor's cover level: fullscreen uses fullscreen_action, a window only pauses."""
        if level == "fullscreen":
            return Daemon._fullscreen_action(settings)
        if level == "window":
            return Daemon._window_action(settings)
        return "none"

    @staticmethod
    def _window_covers(mode: str, level: str) -> bool:
        if mode == "any":
            return level in {"normal", "maximized", "fullscreen"}
        if mode == "maximized":
            return level in {"maximized", "fullscreen"}
        return False

    def _start_kwin_bridge(self) -> None:
        """Start the KWin script that reports window state on Plasma.

        Without it the daemon cannot see windows on KDE at all, so pause and
        unload never trigger.  A failure is logged with its reason and the
        daemon keeps running without window detection.
        """
        from .kwin_bridge import KWinBridge

        bridge = KWinBridge()
        if bridge.start():
            self._kwin = bridge
            LOG.info("KWin window detection is active: pause and unload follow windows on KDE")
        else:
            LOG.warning(
                "KWin window detection is unavailable on this Plasma session; "
                "pause and unload on fullscreen will not trigger. Check python3-dbus and "
                "python3-gobject (see `wpe-linux doctor`)."
            )

    def _niri_event(self) -> None:
        """Niri reported a change: check window state on the next loop iteration."""
        self._last_fullscreen_check = 0.0

    def _query_niri_windows(self) -> dict[str, str] | None:
        """Which monitors show an open window on Niri.

        Uses the IPC event stream when it is connected and has delivered the
        initial state; otherwise falls back to polling ``niri msg``.
        Returns {display name: none|normal|fullscreen}, or None when unavailable.
        """
        names = [display.name for display in self.displays]
        if self._niri_watch is None and os.environ.get("NIRI_SOCKET"):
            from .niri_stream import NiriWatcher

            self._niri_watch = NiriWatcher(on_change=self._niri_event)
            self._niri_watch.start()
        if self._niri_watch is not None and self._niri_watch.ready:
            return self._niri_watch.levels(names)
        if shutil.which("niri") is None:
            return None
        workspaces = self._run_text(["niri", "msg", "--json", "workspaces"])
        windows = self._run_text(["niri", "msg", "--json", "windows"])
        outputs = self._run_text(["niri", "msg", "--json", "outputs"])
        if not workspaces:
            return None
        return displays_mod.niri_window_levels(workspaces, windows, names, outputs)

    def _query_windows(self) -> dict[str, str] | None:
        """Which windows are open per monitor: {display name: none|normal|maximized|fullscreen}.

        Niri is asked over its IPC, Plasma through the KWin bridge, and other
        desktops through the GNOME Shell extension.  None means no source is
        available for this session.
        """
        session = engine_mod.detect_session()
        if session.is_niri:
            return self._query_niri_windows()
        if session.is_kde:
            if self._kwin is None or not self._kwin.running:
                return None
            from .kwin_bridge import window_levels

            return window_levels([display.name for display in self.displays])
        out = self._run_text([
            "gdbus", "call", "--session", "--dest", "org.wpe_linux.Windows",
            "--object-path", "/org/wpe_linux/Windows",
            "--method", "org.wpe_linux.Windows.GetState",
        ])
        if not out:
            return None
        try:
            data = json.loads(ast.literal_eval(out)[0])
        except (ValueError, SyntaxError, IndexError, TypeError):
            return None
        if not isinstance(data, list):
            return None
        result: dict[str, str] = {}
        for display in self.displays:
            match = next(
                (m for m in data if isinstance(m, dict) and (m.get("x"), m.get("y")) == (display.x, display.y)),
                None,
            )
            if match is None and len(data) == 1 and len(self.displays) == 1 and isinstance(data[0], dict):
                match = data[0]
            result[display.name] = str(match.get("level") or "none") if match else "none"
        return result

    def _refresh_fullscreen(self) -> bool:
        """Poll window state for monitors that need it. True if anything changed.

        Each monitor gets a level: "fullscreen" (a window covers the whole
        monitor), "window" (an ordinary window is open) or "none".
        """
        command = str(self.config.engine.get("fullscreen_check") or "")
        mode = str(self.config.engine.get("pause_on_window") or "none")
        needs_windows = mode in {"maximized", "any"} or any(
            self._fullscreen_action(self.config.effective(d.name)) != "none" for d in self.displays
        )
        windows = self._query_windows() if needs_windows else None
        current: dict[str, str] = {}
        for display in self.displays:
            settings = self.config.effective(display.name)
            fs_action = self._fullscreen_action(settings)
            window_action = self._window_action(settings)
            if not self.config.assignment(display.name) or (fs_action == "none" and window_action == "none"):
                current[display.name] = "none"
                continue
            level = "none"
            if fs_action != "none" and command and self._query_fullscreen(command, display.name):
                level = "fullscreen"
            elif windows is not None:
                state = windows.get(display.name, "none")
                if state == "fullscreen" and fs_action != "none":
                    level = "fullscreen"
                elif self._window_covers(mode, state):
                    level = "window"
            current[display.name] = level
        changed = current != self._fullscreen
        self._fullscreen = current
        return changed

    def _kde_wallpaper_wanted(self, kde_icons: bool | None = None) -> bool:
        """Plasma's own wallpaper must be transparent while wpe draws on any monitor.

        Otherwise Plasma paints its wallpaper over ours, or shows it through the
        gaps, so the desktop looks like two wallpapers.  The icons option needs
        the same thing.  ``kde_icons`` overrides the saved option, for a change
        that is not stored yet.
        """
        icons = self.config.engine.get("kde_icons") if kde_icons is None else kde_icons
        if icons:
            return True
        return any(self.config.assignment(name) for name in self.config.displays)

    def _ensure_kde_icons(self) -> None:
        """Keep Plasma's wallpaper transparent exactly while wpe needs it to be.

        Plasma may not accept requests right after login, so a failure is retried
        every 15 seconds.  When nothing needs it any more, the saved Plasma
        wallpaper is restored.
        """
        if not engine_mod.detect_session().is_kde:
            return
        wanted = self._kde_wallpaper_wanted()
        if wanted == ("kde_backup" in self.config.data):
            return
        now = time.monotonic()
        if now < self._kde_icons_retry_at:
            return
        self._kde_icons_retry_at = now + 15.0
        error = self._apply_kde_icons(wanted)
        if error:
            LOG.info("KDE wallpaper handling is waiting for plasmashell: %s", error)
            return
        self.config.save()
        LOG.info("KDE Plasma wallpaper %s", "hidden" if wanted else "restored")
        self.reconcile("KDE Plasma wallpaper changed")

    def _apply_kde_icons(self, enable: bool) -> str | None:
        """Turn the KDE icons workaround on or off. Returns an error text or None."""
        if not engine_mod.detect_session().is_kde:
            return "Это работает только в KDE Plasma." if enable else None
        backup = self.config.data.get("kde_backup")
        backup = backup if isinstance(backup, dict) else {}
        if enable:
            merged = kde_mod.make_transparent(backup)
            if merged is None:
                return (
                    "Не удалось связаться с plasmashell (нужна команда gdbus и запущенный Plasma). "
                    "Настройка не применена."
                )
            self.config.data["kde_backup"] = merged
            return None
        if backup and not kde_mod.restore(backup):
            return "Не удалось вернуть обои Plasma; настройки сохранены, повторите позже."
        self.config.data.pop("kde_backup", None)
        return None

    def _ensure_desktop_icons(self) -> dict | None:
        """Make sure a GNOME desktop-icons extension is active (if wanted)."""
        if not self.config.engine.get("desktop_icons", True):
            return None
        try:
            if not engine_mod.detect_session().is_gnome:
                return None
            result = icons_mod.ensure_enabled()
        except Exception:
            LOG.exception("Cannot check the desktop icons extension")
            return None
        if result.get("action") == "enabled":
            LOG.info("Enabled desktop icons extension %s", result.get("target"))
        elif result.get("action") == "missing":
            LOG.warning("No desktop icons extension is enabled; run `wpe-linux icons`")
        return result

    def _sweep_strays(self, reason: str, keep: set[int] | None = None) -> None:
        """Kill renderer processes that no tracked EngineProcess owns.

        Tracked renderers are kept by process group; everything else running
        from the renderer directory is an old instance and gets terminated.
        """
        binary = None
        for spec in list(self.specs.values()):
            if spec.command:
                binary = Path(spec.command[0])
                break
        if binary is None:
            binary = paths.find_engine_binary(self.config.engine.get("binary"))
        if binary is None:
            return
        if keep is None:
            keep = set()
            roots: set[int] = set()
            for proc in self.processes.values():
                keep |= proc.owned_groups
                roots |= proc.owned_groups
            # Children of our renderers (even in their own session) are ours too.
            keep |= engine_mod.descendant_groups(roots)
        try:
            killed = engine_mod.kill_stray_renderers(binary, keep)
            helper = paths.find_x11_helper()
            if helper is not None:
                killed += engine_mod.kill_stray_renderers(helper, keep)
        except Exception:
            LOG.exception("Failed to clean up stray processes")
            return
        if killed:
            LOG.warning("Killed %d stray process group(s) (%s): %s", len(killed), reason, killed)

    def reconcile(self, reason: str = "") -> None:
        self._refresh_steam()
        self._refresh_displays()
        if reason:
            LOG.debug("reconcile: %s", reason)
        active_names = {d.name for d in self.displays}
        # Stop renderers for outputs that disappeared (they will restart on
        # reconnection because the assignment remains in the config).
        for name in list(self.processes):
            if name not in active_names:
                LOG.info("Display %s disconnected; stopping its renderer", name)
                self.processes.pop(name).stop()
                self.specs.pop(name, None)
                self.errors.pop(name, None)

        # Whatever changed, no renderer that is not tracked may keep running.
        self._sweep_strays(reason or "reconcile")

        if not self.config.data.get("enabled", True):
            for process in self.processes.values():
                process.pause()
            return

        self._battery_paused, self._battery_limited = self._battery_state()
        should_pause = self._system_paused()

        for display in self.displays:
            name = display.name
            ref = self.config.assignment(name)
            if not ref:
                existing = self.processes.pop(name, None)
                if existing:
                    existing.stop()
                self.specs.pop(name, None)
                self.errors.pop(name, None)
                continue
            try:
                wallpaper = self.catalog.resolve(ref)
                settings = self.config.effective(name)
                if self._battery_limited:
                    limit = int(self.config.engine.get("battery_fps") or 15)
                    settings["fps"] = min(int(settings.get("fps") or 30), max(1, limit))
                spec = engine_mod.build_spec(wallpaper, display, settings, self.config, self.steam)
            except (CatalogError, EngineError) as exc:
                if self.catalog.is_updating(ref) and self.processes.get(name) is not None:
                    # Steam is rewriting this Workshop item; the renderer already
                    # running keeps the picture.  It is rebuilt when the files return.
                    continue
                self.errors[name] = str(exc)
                existing = self.processes.pop(name, None)
                if existing:
                    existing.stop()
                self.specs.pop(name, None)
                continue
            self.errors.pop(name, None)
            level = self._fullscreen.get(name, "none")
            action = self._level_action(settings, level)
            if self.processes.get(name) is None or self.processes[name].spec.fingerprint != spec.fingerprint:
                LOG.info("display %s: wallpaper %r (%s) at %s", name, wallpaper.title, wallpaper.ref, reason or "reconcile")
            if action == "unload":
                # Free the renderer's GPU memory entirely while a fullscreen
                # window covers this monitor; it starts again when that ends.
                existing = self.processes.pop(name, None)
                if existing:
                    existing.stop()
                self.specs[name] = spec
                continue
            display_pause = should_pause or action == "pause"
            existing = self.processes.get(name)
            if existing is not None and existing.alive and existing.spec.fingerprint == spec.fingerprint:
                if not display_pause:
                    existing.pause_after = None
                    if existing.state == "paused":
                        existing.resume()
                elif existing.pause_after is None and existing.state != "paused":
                    existing.pause()
                self.specs[name] = spec
                continue
            if existing is not None and existing.alive and existing.spec.fingerprint != spec.fingerprint:
                existing.stop()
            if existing is not None and not existing.alive:
                existing.restarts += 1
                existing.stop()
            if existing is not None and existing.restarts >= 6:
                self.errors[name] = (
                    f"Renderer repeatedly crashed for {name}; last exit "
                    f"{existing.last_exit}. Log: {existing.spec.log_path}\n"
                    f"{existing.tail_log(20)}"
                )
                if existing is not None:
                    existing.stop()
                self.processes.pop(name, None)
                self.specs.pop(name, None)
                continue
            process = existing if existing is not None else EngineProcess(spec)
            process.spec = spec
            try:
                process.start()
            except EngineError as exc:
                self.errors[name] = str(exc)
                self.processes[name] = process
                self.specs[name] = spec
                continue
            self.processes[name] = process
            self.specs[name] = spec
            if display_pause:
                # Let the renderer draw a frame first; freezing it before that
                # leaves the monitor blank until the pause ends.
                process.pause_after = time.monotonic() + RESUME_WARMUP

    def _settle_pauses(self, now: float) -> None:
        """Freeze renderers whose warm-up after a (re)start has passed."""
        for process in self.processes.values():
            if process.pause_after is not None and process.alive and now >= process.pause_after:
                process.pause_after = None
                process.pause()

    def tick(self) -> None:
        with self.lock:
            if self.stopped.is_set():
                return
            self._ensure_kde_icons()
            # Restart crashed renderers with exponential backoff.
            now = time.monotonic()
            for name, process in list(self.processes.items()):
                if process.poll() is not None:
                    if process.restarts >= 6:
                        self.errors[name] = (
                            f"Renderer stopped repeatedly for {name}. "
                            f"Log: {process.spec.log_path}\n{process.tail_log(20)}"
                        )
                        continue
                    delay = min(30.0, 2.0 ** max(1, process.restarts))
                    last = self._restart_at.get(name, 0.0)
                    if now - last >= delay:
                        self._restart_at[name] = now
                        process.restarts += 1
                        try:
                            process.start()
                            # Restore the pause the monitor needs, not only the system-wide one.
                            level = self._fullscreen.get(name, "none")
                            action = self._level_action(self.config.effective(name), level)
                            if self._system_paused() or action == "pause":
                                process.pause_after = now + RESUME_WARMUP
                        except EngineError as exc:
                            self.errors[name] = str(exc)
                elif process.restarts and time.time() - process.started_at > 120:
                    # Stable for two minutes: forget earlier crashes.
                    process.restarts = 0
                    self._restart_at.pop(name, None)
                    self.errors.pop(name, None)
            self._settle_pauses(now)
            if self._refresh_displays():
                self.reconcile("display configuration changed")
            if self._refresh_steam():
                self.reconcile("Steam library changed")
            new_sig = catalogue_signature(self.steam)
            if new_sig != self._last_catalog_signature:
                self._last_catalog_signature = new_sig
                self.catalog.refresh(self.steam)
                self.reconcile("Workshop content changed")
            if self._battery_state() != (self._battery_paused, self._battery_limited):
                self.reconcile("battery state changed")
            if now - self._last_fullscreen_check >= 2.0:
                self._last_fullscreen_check = now
                fullscreen_changed = self._refresh_fullscreen()
                system_changed = self._refresh_system_pause()
                if fullscreen_changed or system_changed:
                    self.reconcile("fullscreen or screen state changed")

    # ------------------------------------------------------------------
    # commands

    def _selected_displays(self, display: str | None) -> list[displays_mod.Display]:
        if not self.displays:
            self.displays = displays_mod.detect()
        if not self.displays:
            raise EngineError("No connected displays were detected.")
        if display in (None, "", "all", "*"):
            return list(self.displays)
        match = displays_mod.match_display(self.displays, display)
        if match is None:
            names = ", ".join(d.name for d in self.displays)
            raise EngineError(f"Unknown display {display!r}. Connected: {names}")
        return [match]

    def apply(self, display: str | None, ref: str, overrides: dict | None = None) -> dict:
        with self.lock:
            self._refresh_displays(force=True)
            targets = self._selected_displays(display)
            entry = self.catalog.resolve(ref)
            if not entry.supported:
                raise EngineError(
                    f"{entry.title!r} is a {entry.type!r} wallpaper. "
                    "The native renderer supports scene, video and web wallpapers."
                )
            # Validate that the engine can actually start before persisting.
            for target in targets:
                settings = self.config.effective(target.name)
                if overrides:
                    for key, value in overrides.items():
                        if value is not None:
                            settings[key] = value
                engine_mod.build_spec(entry, target, settings, self.config, self.steam)
            # Overrides belong to the wallpaper, not the monitor, so they are
            # stored under the wallpaper and follow it to any display.
            if overrides:
                self.config.update_wallpaper_settings(entry.ref, overrides)
            for target in targets:
                LOG.info("assign %s -> %s (apply)", target.name, entry.ref)
                self.config.set_assignment(target.name, entry.ref)
                self.errors.pop(target.name, None)
                self._restart_at.pop(target.name, None)
                # Do not kill the running renderer here: reconcile() compares
                # the new spec with the running one.  Identical wallpaper and
                # settings -> left untouched (no reopening); different ->
                # the old renderer is stopped and the new one started.
                proc = self.processes.get(target.name)
                if proc is not None:
                    proc.restarts = 0
            self.reconcile("apply")
            return {
                "applied": entry.to_dict(),
                "displays": [t.name for t in targets],
                "errors": {t.name: self.errors.get(t.name) for t in targets if t.name in self.errors},
            }

    def clear(self, display: str | None) -> dict:
        with self.lock:
            targets = self._selected_displays(display)
            for target in targets:
                self.config.clear_assignment(target.name)
                proc = self.processes.pop(target.name, None)
                if proc:
                    proc.stop()
                self.specs.pop(target.name, None)
                self.errors.pop(target.name, None)
            return {"cleared": [t.name for t in targets]}

    def _deletable_dir(self, entry) -> Path:
        """The wallpaper's project folder, if it is one we are allowed to delete.

        Only Workshop items and the user's own Wallpaper Engine projects can be
        removed. Built-in wallpapers and anything outside those folders are refused.
        """
        if entry.source == "default":
            raise EngineError("Встроенные обои Wallpaper Engine нельзя удалить.")
        target = Path(entry.project_dir).resolve()
        if entry.source == "workshop":
            roots = [Path(p).resolve() for p in self.steam.workshop_dirs]
        elif entry.source == "local":
            roots = [Path(self.steam.engine.user_projects).resolve()]
        else:
            roots = []
        if not any(root in target.parents for root in roots):
            raise EngineError("Удалять можно только обои из Workshop или ваши собственные проекты.")
        if not target.is_dir() or not (target / "project.json").is_file():
            raise EngineError("Папка обоев не найдена или это не проект Wallpaper Engine.")
        return target

    def delete_wallpaper(self, ref: str, confirm: bool = False) -> dict:
        """Delete a wallpaper's files. Without confirm=True this only describes what would go."""
        try:
            entry = self.catalog.resolve(ref)
        except CatalogError as exc:
            raise EngineError(str(exc)) from exc
        target = self._deletable_dir(entry)
        with self.lock:
            displays = [name for name in self.config.displays if self.config.assignment(name) == entry.ref]
        steam_note = ""
        if entry.source == "workshop" and entry.item_id:
            steam_note = (
                "Steam может скачать обои снова, пока вы подписаны на них. "
                f"Отпишитесь на странице steam://url/CommunityFilePage/{entry.item_id}"
            )
        plan = {
            "ref": entry.ref,
            "title": entry.title,
            "path": str(target),
            "displays": displays,
            "steam_note": steam_note,
        }
        if not confirm:
            return {**plan, "deleted": False}
        with self.lock:
            for name in displays:
                self.config.clear_assignment(name)
            wallpapers = self.config.data.get("wallpapers")
            if isinstance(wallpapers, dict):
                wallpapers.pop(entry.ref, None)
            self.config.save()
            self.reconcile("wallpaper deleted")
        try:
            shutil.rmtree(target)
        except OSError as exc:
            raise EngineError(f"Не удалось удалить {target}: {exc}") from exc
        if entry.source == "workshop" and entry.item_id:
            self.catalog.forget(entry.item_id)
        self.catalog.refresh(self.steam)
        LOG.info("Deleted wallpaper %s (%s)", entry.ref, target)
        return {**plan, "deleted": True}

    def pause(self) -> dict:
        with self.lock:
            self._global_paused = True
            for process in self.processes.values():
                process.pause()
        return {"paused": True}

    def resume(self) -> dict:
        with self.lock:
            self._global_paused = False
            for process in self.processes.values():
                process.resume()
        return {"paused": False}

    def set_setting(self, key: str, value, display: str | None = None) -> dict:
        from .config import CHOICES

        if key == "kde_icons" and not display:
            return self.set_global_settings({key: value})
        if key in CHOICES and value not in CHOICES[key]:
            raise EngineError(f"{key} must be one of {', '.join(sorted(CHOICES[key]))}")
        with self.lock:
            if display and display not in {"all", "*"}:
                target = displays_mod.match_display(self.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                entry = self.config.display(target.name)
                entry[key] = value
                self.config.save()
                changed = [target.name]
            else:
                self.config.engine[key] = value
                self.config.save()
                changed = [d.name for d in self.displays]
            self.reconcile("setting changed")
            return {"key": key, "value": value, "displays": changed}

    def apply_preset(self, preset: str, display: str | None = None) -> dict:
        if preset not in PRESETS:
            raise EngineError(f"Unknown preset {preset!r}")
        with self.lock:
            if display and display not in {"all", "*"}:
                target = displays_mod.match_display(self.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                self.config.apply_preset(preset, target.name)
            else:
                self.config.apply_preset(preset)
            self.reconcile("preset changed")
            return {"preset": preset, "values": PRESETS[preset]}

    def get_wallpaper_settings(self, ref: str) -> dict:
        entry = self.catalog.resolve(ref)
        defaults = {key: self.config.engine.get(key) for key in WALLPAPER_KEYS if key != "properties"}
        return {
            "ref": entry.ref,
            "title": entry.title,
            "type": entry.type,
            "settings": self.config.wallpaper_settings(entry.ref),
            "defaults": defaults,
            "properties": entry.properties,
            "assigned": [d.name for d in self.displays if self.config.assignment(d.name) == entry.ref],
        }

    def get_global_settings(self) -> dict:
        settings = {key: self.config.engine.get(key) for key in sorted(GLOBAL_KEYS)}
        settings["battery_action"] = self._battery_mode()
        return {"settings": settings}

    def set_global_settings(self, values: dict) -> dict:
        with self.lock:
            applied = {}
            for key, value in (values or {}).items():
                if key not in GLOBAL_KEYS:
                    raise EngineError(f"Unknown setting {key!r}")
                applied[key] = coerce_global_value(key, value)
            if "kde_icons" in applied and applied["kde_icons"] != bool(self.config.engine.get("kde_icons")):
                error = self._apply_kde_icons(self._kde_wallpaper_wanted(kde_icons=bool(applied["kde_icons"])))
                if error:
                    raise EngineError(error)
            self.config.engine.update(applied)
            self.config.save()
            self.reconcile("global settings changed")
            if applied.get("desktop_icons"):
                self._ensure_desktop_icons()
            return {"settings": applied}

    def set_wallpaper_settings(self, ref: str, values: dict | None, reset: bool = False) -> dict:
        with self.lock:
            entry = self.catalog.resolve(ref)
            previous = self.config.wallpaper_settings(entry.ref)
            if reset:
                self.config.clear_wallpaper_settings(entry.ref)
            else:
                self.config.update_wallpaper_settings(entry.ref, values or {})
            assigned = [d for d in self.displays if self.config.assignment(d.name) == entry.ref]
            try:
                for target in assigned:
                    engine_mod.build_spec(
                        entry, target, self.config.effective(target.name), self.config, self.steam
                    )
            except EngineError:
                # Roll back so an invalid value never reaches the renderer.
                if reset:
                    self.config.update_wallpaper_settings(entry.ref, previous)
                else:
                    self.config.clear_wallpaper_settings(entry.ref)
                    if previous:
                        self.config.update_wallpaper_settings(entry.ref, previous)
                raise
            self.reconcile("wallpaper settings changed")
            return {
                "ref": entry.ref,
                "settings": self.config.wallpaper_settings(entry.ref),
                "displays": [d.name for d in assigned],
            }

    def set_property(self, display: str, key: str, value: str) -> dict:
        with self.lock:
            target = displays_mod.match_display(self.displays, display)
            if target is None:
                raise EngineError(f"Unknown display {display!r}")
            entry = self.config.display(target.name)
            properties = entry.setdefault("properties", {})
            if not isinstance(properties, dict):
                properties = {}
                entry["properties"] = properties
            properties[key] = value
            self.config.save()
            self.reconcile("property changed")
            return {"display": target.name, "property": key, "value": value}

    def rescan(self) -> dict:
        """Re-read Steam's Workshop folder and refresh the library without stopping renderers."""
        with self.lock:
            self._refresh_steam(force=True)
            self.catalog.refresh(self.steam)
            self._last_catalog_signature = catalogue_signature(self.steam)
            self.reconcile("Steam rescan")
            return {"rescanned": True, "installed": len(self.steam.installed)}

    def reload(self) -> dict:
        with self.lock:
            self.config = Config.load(self.config_path)
            self._refresh_steam(force=True)
            self._refresh_displays(force=True)
            for proc in self.processes.values():
                proc.stop()
            self.processes.clear()
            self.specs.clear()
            self.errors.clear()
            self.reconcile("reload")
            return {"reloaded": True, "displays": len(self.displays)}

    def restart(self, display: str | None = None) -> dict:
        with self.lock:
            if display:
                target = displays_mod.match_display(self.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                names = [target.name]
            else:
                names = list(self.processes)
            for name in names:
                proc = self.processes.pop(name, None)
                if proc:
                    proc.stop()
                self._restart_at.pop(name, None)
            self.reconcile("manual restart")
            return {"restarted": names}

    def open_downloads(self) -> dict:
        if shutil.which("steam"):
            try:
                import subprocess

                subprocess.Popen(
                    ["steam", "steam://open/downloads"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return {"opened": True, "missing": len(self.steam.missing)}
            except OSError as exc:
                raise EngineError(str(exc)) from exc
        raise EngineError("The steam command was not found")

    # ------------------------------------------------------------------
    # status

    def status(self) -> dict:
        with self.lock:
            for process in self.processes.values():
                process.poll()
            display_status = []
            for display in self.displays:
                name = display.name
                process = self.processes.get(name)
                ref = self.config.assignment(name)
                entry = self.catalog.by_ref.get(ref) if ref else None
                if entry is None and ref:
                    try:
                        entry = self.catalog.resolve(ref)
                    except CatalogError:
                        entry = None
                settings = self.config.effective(name)
                level = self._fullscreen.get(name, "none")
                display_status.append(
                    {
                        "display": display.to_dict(),
                        "assignment": ref,
                        "wallpaper": entry.to_dict() if entry else None,
                        "process": process.status() if process else None,
                        "error": self.errors.get(name),
                        # Why the wallpaper is or is not running: what the window
                        # detector sees and what the settings say to do about it.
                        "window": {
                            "level": level,
                            "action": self._level_action(settings, level),
                            "pause_on_fullscreen": bool(settings.get("pause_on_fullscreen", True)),
                            "fullscreen_action": settings.get("fullscreen_action"),
                            "pause_on_window": settings.get("pause_on_window"),
                        },
                    }
                )
            try:
                resolved = engine_mod.resolve_engine(self.config, self.steam)
                engine_status = {
                    "binary": str(resolved.binary),
                    "assets": str(resolved.assets),
                    "warnings": resolved.warnings,
                }
            except EngineError as exc:
                engine_status = {"binary": None, "assets": None, "warnings": [str(exc)]}
            try:
                backend = engine_mod.choose_backend(requested=self.config.engine.get("backend", "auto"))
            except EngineError as exc:
                backend = f"error: {exc}"
            return {
                "version": __version__,
                "pid": os.getpid(),
                "uptime": round(time.time() - self.started_at, 1),
                "config": str(self.config_path),
                "socket": str(paths.socket_file()),
                "session": engine_mod.detect_session().__dict__,
                "backend": backend,
                "paused": self._global_paused,
                "battery_paused": self._battery_paused,
                "battery_fps_limited": self._battery_limited,
                "screen_locked": self._locked,
                "user_idle": self._idle,
                "fullscreen": dict(self._fullscreen),
                "engine": engine_status,
                "steam": self.steam.to_dict(),
                "catalog": {
                    "total": len(self.catalog.entries),
                    "supported": sum(1 for e in self.catalog.entries if e.supported),
                    "by_type": {
                        kind: sum(1 for e in self.catalog.entries if e.type == kind)
                        for kind in ("scene", "video", "web", "application", "unknown")
                    },
                    "errors": self.catalog.errors[-10:],
                },
                "displays": display_status,
                "processes": {name: proc.status() for name, proc in self.processes.items()},
                "errors": self.errors,
                "warnings": self.steam.warnings,
            }

    def list_wallpapers(self, **filters) -> list[dict]:
        return [entry.to_dict() for entry in self.catalog.list(**filters)]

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
            backend = engine_mod.choose_backend(requested=self.config.engine.get("backend", "auto"))
            add("backend", True, f"Selected compositor backend: {backend}")
        except EngineError as exc:
            backend = ""
            add("backend", False, str(exc), "Install the GNOME extension / enable XWayland")

        try:
            resolved = engine_mod.resolve_engine(self.config, self.steam)
            add("engine", True, f"Renderer: {resolved.binary}")
            add(
                "assets",
                (resolved.assets / "shaders").is_dir(),
                f"Wallpaper Engine assets: {resolved.assets}",
                "Install Wallpaper Engine from Steam or set engine.assets_dir",
            )
        except EngineError as exc:
            resolved = None
            add("engine", False, str(exc), "Run ./scripts/install.sh")

        if self.steam.engine:
            add("steam_engine", True, f"Steam install: {self.steam.engine.root}")
        else:
            add(
                "steam_engine",
                False,
                "Wallpaper Engine was not found in any Steam library",
                "Install Wallpaper Engine from Steam",
            )
        add(
            "workshop",
            bool(self.steam.workshop_dirs),
            f"Workshop directories: {', '.join(str(p) for p in self.steam.workshop_dirs) or 'none'}",
            "Launch Steam and subscribe to Workshop items",
        )
        add(
            "workshop_content",
            self.steam.installed_count > 0,
            f"{self.steam.installed_count} Workshop item(s) installed, "
            f"{self.steam.subscription_count} subscription(s), {len(self.steam.missing)} missing",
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
                        "sudo dnf install python3-dbus python3-gobject, then restart wpe-linux",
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
        if not self.displays:
            add(
                "displays",
                False,
                "No connected displays were detected",
                "Install wayland-utils (Wayland) or xrandr/kscreen (X11) and check WAYLAND_DISPLAY",
            )
        if session.is_kde and backend == engine_mod.BACKEND_LAYER and self.config.engine.get("desktop_icons", True):
            on = bool(self.config.engine.get("kde_icons"))
            add(
                "kde_icons",
                on or None,
                "Значки рабочего стола KDE: "
                + ("обход включён (слой background, прозрачные обои Plasma)" if on else "обои закрывают значки Plasma"),
                "" if on else "Выполните `wpe-linux kde-icons on`",
            )
        if backend == engine_mod.BACKEND_X11_DESKTOP:
            helper = paths.find_x11_helper()
            add(
                "x11_helper",
                helper is not None,
                f"XWayland desktop helper: {helper or 'not built'}",
                "Run ./scripts/install.sh",
            )
            data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
            extension = data_home / "gnome-shell/extensions/wpe-linux@local/extension.js"
            if self.config.engine.get("desktop_icons", True) and session.is_gnome:
                icons = icons_mod.status()
                if icons["tool"]:
                    names = ", ".join(item["uuid"] for item in icons["providers"]) or "не установлено"
                    add(
                        "desktop_icons_provider",
                        icons["enabled"],
                        f"Расширение значков рабочего стола: {names}"
                        + (" (включено)" if icons["enabled"] else " (выключено)"),
                        "Выполните `wpe-linux icons` (включит установленное или подскажет, что поставить)",
                    )
            if self.config.engine.get("desktop_icons", True):
                add(
                    "gnome_extension",
                    extension.is_file() or not session.is_gnome,
                    f"GNOME Shell extension: {'installed' if extension.is_file() else ('not required' if not session.is_gnome else 'missing')}",
                    "Run ./scripts/install.sh and log out/in, then enable 'Wallpaper Engine for Linux'",
                )
            else:
                add(
                    "gnome_extension",
                    None,
                    "GNOME Shell extension: not needed (desktop_icons is off)",
                )
        config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        unit = config_home / "systemd/user/wpe-linux.service"
        add(
            "autostart",
            unit.is_file() or bool(os.environ.get("WPE_SERVICE")),
            f"Systemd user unit: {'installed' if unit.is_file() else ('managed by the current service' if os.environ.get('WPE_SERVICE') else 'missing')}",
            "Run ./scripts/install.sh",
        )
        add(
            "audio",
            bool(shutil.which("pactl") or shutil.which("wpctl")),
            "PulseAudio/PipeWire control tools: "
            + (shutil.which("pactl") or shutil.which("wpctl") or "not found"),
            "Install pulseaudio-utils or wireplumber",
        )
        for warning in self.steam.warnings:
            add("steam_warning", None, warning)
        return checks
