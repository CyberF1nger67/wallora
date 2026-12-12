"""The wallora background daemon.

It keeps one renderer process per monitor, restarts it after crashes, follows
hotplug events, and exposes a small JSON control socket to the CLI.
"""

from __future__ import annotations

import logging
import os
import signal
import threading
import time
from pathlib import Path

from . import __version__, paths
from . import restack
from . import displays as displays_mod
from . import engine as engine_mod
from .daemon_status import StatusService
from .library_commands import LibraryService
from .playback_commands import PlaybackService
from .retirement import RetirementService
from .scanning import ScanService, _fingerprint_displays
from .settings_commands import SettingsService
from .desktop_integration import DesktopIntegration
from . import steam as steam_mod
from .catalog import Catalog, CatalogError, catalogue_signature
from .config import Config
from .engine import EngineError, EngineProcess, EngineSpec
from .fullscreen import WindowWatcher
from .power import PowerState


LOG = logging.getLogger("wallora.daemon")
# Seconds a newly started renderer runs before it is frozen by a pause.
RESUME_WARMUP = 2.0


class Daemon:
    """The daemon core: shared state, reconciliation and lifecycle.

    Commands live in the services built by wire_services(); the core holds them and
    they reach the shared state through self.core.
    """

    # Recreating renderer surfaces (see remap_renderers): sleep, unlock and shell start.
    # Class-level defaults, so a daemon built without __init__ (tests) still works.
    _wall_mark: float | None = None
    _mono_mark: float | None = None
    _was_locked = False
    _shell_pids: frozenset[int] | None = None
    _last_shell_remap = 0.0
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
        self._global_paused = False
        self._last_fullscreen_check = 0.0
        self.power = PowerState(lambda: self.config)
        self.windows = WindowWatcher(lambda: self.config, lambda: self.displays, self._niri_event)
        self._restart_at: dict[str, float] = {}
        self._server = None
        self.wire_services()

    def wire_services(self) -> None:
        """Build the services and the desktop integration.

        __init__ calls this. A Daemon made without __init__ (in tests) calls it too.
        """
        self.status = StatusService(self)
        self.scanner = ScanService(self)
        self.retirement = RetirementService()
        self.playback = PlaybackService(self)
        self.library = LibraryService(self)
        self.settings = SettingsService(self)
        self.desktop = DesktopIntegration(
            lambda: self.config,
            lambda reason: self.reconcile(reason),
            apply_kde=lambda enable: self._apply_kde_icons(enable),
            kde_wanted=lambda kde_icons=None: self._kde_wallpaper_wanted(kde_icons),
        )
        self._command_services = (self.status, self.library, self.playback, self.settings)

    def command(self, name: str):
        """The bound method behind an IPC command: a public method of one of the services."""
        if not name.startswith("_"):
            for service in self._command_services:
                method = getattr(service, name, None)
                if method is not None:
                    return method
        raise AttributeError(f"no command {name!r}")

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
        LOG.info("wallora %s started (socket=%s)", __version__, socket_path)
        if engine_mod.detect_session().is_kde:
            self.windows.start_kwin()
        try:
            with self.lock:
                self.reconcile("startup")
            self._ensure_desktop_icons()
            while not self.stopped.is_set():
                try:
                    self.tick()
                except Exception:  # deliberate: one failed tick must not stop the daemon
                    LOG.exception("Unhandled error in main loop")
                self.stopped.wait(1.0)
        finally:
            self.shutdown()
        return 0

    def shutdown(self) -> None:
        if self.stopped.is_set():
            return
        self.stopped.set()
        self.windows.stop()
        if self._server is not None:
            try:
                self._server.stop()
            except Exception:  # deliberate: shutdown continues whatever a stop fails with
                LOG.exception("Failed to stop control server")
            self._server = None
        with self.lock:
            for name in list(self.processes):
                try:
                    self.processes[name].stop()
                except Exception:  # deliberate: stop every renderer even if one fails
                    LOG.exception("Failed to stop renderer for %s", name)
            self.processes.clear()
            self.specs.clear()
            self._sweep_strays("shutdown", keep=set())
        # Waiting for renderers to exit can take seconds. The loop has stopped and the
        # control server is down, so nothing else needs the lock while we wait.
        self.retirement._wait_retired(10.0)
        self._wait_for_renderers_gone(5.0)
        try:
            paths.pid_file().unlink()
        except OSError:
            pass
        try:
            paths.socket_file().unlink()
        except OSError:
            pass
        LOG.info("wallora stopped")

    def remap_renderers(self, reason: str) -> None:
        """Recreate every renderer surface so it is the newest one in its layer again.

        A desktop shell that creates its wallpaper surface after the renderer, or
        recreates its surfaces on unlock or resume, is otherwise stacked above the
        renderer.  Must be called with self.lock held.
        """
        LOG.info("Recreating renderer surfaces: %s", reason)
        for name in list(self.processes):
            self.retirement._retire(self.processes.pop(name))
        self.reconcile(reason)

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
    # reconciliation

    def _system_paused(self) -> bool:
        return self._global_paused or self.power.paused

    def _niri_event(self) -> None:
        """Niri reported a change: check window state on the next loop iteration."""
        self._last_fullscreen_check = 0.0

    def _kde_wallpaper_wanted(self, kde_icons: bool | None = None) -> bool:
        return self.desktop.kde_wallpaper_wanted(kde_icons)

    def _ensure_kde_icons(self) -> None:
        self.desktop.ensure_kde_icons()

    def _apply_kde_icons(self, enable: bool) -> str | None:
        return self.desktop.apply_kde_icons(enable)

    def _ensure_desktop_icons(self) -> dict | None:
        return self.desktop.ensure_desktop_icons()

    @property
    def _kde_icons_retry_at(self) -> float:
        return self.desktop._kde_retry_at

    @_kde_icons_retry_at.setter
    def _kde_icons_retry_at(self, value: float) -> None:
        self.desktop._kde_retry_at = value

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
        except Exception:  # deliberate: cleanup is best effort and must not break startup
            LOG.exception("Failed to clean up stray processes")
            return
        if killed:
            LOG.warning("Killed %d stray process group(s) (%s): %s", len(killed), reason, killed)

    def reconcile(self, reason: str = "") -> None:
        self.scanner._refresh_steam()
        self.scanner._refresh_displays()
        if reason:
            LOG.debug("reconcile: %s", reason)
        active_names = {d.name for d in self.displays}
        # Stop renderers for outputs that disappeared (they will restart on
        # reconnection because the assignment remains in the config).
        for name in list(self.processes):
            if name not in active_names:
                LOG.info("Display %s disconnected; stopping its renderer", name)
                self.retirement._retire(self.processes.pop(name))
                self.specs.pop(name, None)
                self.errors.pop(name, None)

        # Whatever changed, no renderer that is not tracked may keep running.
        self._sweep_strays(reason or "reconcile")

        if not self.config.data.get("enabled", True):
            for process in self.processes.values():
                process.pause()
            return

        self.power.update_battery()
        should_pause = self._system_paused()

        for display in self.displays:
            self._reconcile_display(display, should_pause, reason)

    def _reconcile_display(self, display, should_pause: bool, reason: str) -> None:
        """Bring one output in line with its assignment: start, update, pause or stop its renderer."""
        name = display.name
        ref = self.config.assignment(name)
        if not ref:
            existing = self.processes.pop(name, None)
            if existing:
                self.retirement._retire(existing)
            self.specs.pop(name, None)
            self.errors.pop(name, None)
            return
        try:
            wallpaper = self.catalog.resolve(ref)
            settings = self.config.effective(name)
            if self.power.battery_limited:
                limit = engine_mod.int_setting(self.config.engine.get("battery_fps"), 15, "battery_fps", 1, 480)
                settings["fps"] = min(engine_mod.int_setting(settings.get("fps"), 30, "fps", 1, 480), limit)
            spec = engine_mod.build_spec(wallpaper, display, settings, self.config, self.steam)
        except (CatalogError, EngineError) as exc:
            if self.catalog.is_updating(ref) and self.processes.get(name) is not None:
                # Steam is rewriting this Workshop item; the renderer already
                # running keeps the picture.  It is rebuilt when the files return.
                return
            self.errors[name] = str(exc)
            existing = self.processes.pop(name, None)
            if existing:
                self.retirement._retire(existing)
            self.specs.pop(name, None)
            return
        self.errors.pop(name, None)
        level = self.windows.levels.get(name, "none")
        action = WindowWatcher.level_action(settings, level)
        if self.processes.get(name) is None or self.processes[name].spec.fingerprint != spec.fingerprint:
            LOG.info("display %s: wallpaper %r (%s) at %s", name, wallpaper.title, wallpaper.ref, reason or "reconcile")
        if action == "unload":
            # Free the renderer's GPU memory entirely while a fullscreen
            # window covers this monitor; it starts again when that ends.
            existing = self.processes.pop(name, None)
            if existing:
                self.retirement._retire(existing)
            self.specs[name] = spec
            return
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
            return
        # A renderer that must change is replaced by a new object, never restarted
        # in place: the stopped one may still be shutting down in the background.
        restarts = 0
        if existing is not None:
            restarts = existing.restarts + (0 if existing.alive else 1)
            self.processes.pop(name, None)
            if restarts >= 6:
                existing.stop()  # rare path: the error message needs the final exit code
            else:
                self.retirement._retire(existing)
        if existing is not None and restarts >= 6:
            self.errors[name] = (
                f"Renderer repeatedly crashed for {name}; last exit "
                f"{existing.last_exit}. Log: {existing.spec.log_path}\n"
                f"{existing.tail_log(20)}"
            )
            self.specs.pop(name, None)
            return
        process = EngineProcess(spec)
        process.restarts = restarts
        try:
            process.start()
        except EngineError as exc:
            self.errors[name] = str(exc)
            self.processes[name] = process
            self.specs[name] = spec
            return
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
        scans = self.scanner._collect_scans()
        with self.lock:
            if self.stopped.is_set():
                return
            self._ensure_kde_icons()
            wall_now, mono_now = time.time(), time.monotonic()
            if self._wall_mark is not None and restack.slept_between(
                self._wall_mark, self._mono_mark, wall_now, mono_now
            ):
                self.remap_renderers("resumed from sleep")
            self._wall_mark, self._mono_mark = wall_now, mono_now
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
                            level = self.windows.levels.get(name, "none")
                            action = WindowWatcher.level_action(self.config.effective(name), level)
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
            if self.scanner._refresh_displays(current=scans.get("displays")):
                self.reconcile("display configuration changed")
            if self.scanner._refresh_steam(state=scans.get("steam"), catalog=scans.get("catalog")):
                self.reconcile("Steam library changed")
            new_sig = catalogue_signature(self.steam)
            if new_sig != self._last_catalog_signature:
                self._last_catalog_signature = new_sig
                self.catalog.refresh(self.steam)
                self.reconcile("Workshop content changed")
            if self.power.battery_state() != (self.power.battery_paused, self.power.battery_limited):
                self.reconcile("battery state changed")
            if now - self._last_fullscreen_check >= 2.0:
                self._last_fullscreen_check = now
                fullscreen_changed = self.windows.refresh()
                system_changed = self.power.refresh()
                was_locked, self._was_locked = self._was_locked, self.power.locked
                shells = restack.shell_pids()
                new_shell = self._shell_pids is not None and bool(shells - self._shell_pids)
                self._shell_pids = shells
                if was_locked and not self.power.locked:
                    self.remap_renderers("screen unlocked")
                elif new_shell and now - self._last_shell_remap >= 20.0:
                    self._last_shell_remap = now
                    self.remap_renderers("desktop shell started")
                elif fullscreen_changed or system_changed:
                    self.reconcile("fullscreen or screen state changed")

