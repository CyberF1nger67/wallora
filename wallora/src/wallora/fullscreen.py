"""Which windows cover each monitor, and what the renderer should do about it.

Each monitor gets a level: "fullscreen" (a window covers the whole monitor),
"window" (an ordinary window is open) or "none".  The level comes from the
first source that knows the session: Niri IPC, the KWin bridge on Plasma, the
org.wallora.Windows service (exported by the GNOME Shell extension or the
Cinnamon extension), or the user's own detector command.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import shlex
import shutil
import subprocess
from collections.abc import Callable

from . import displays as displays_mod
from . import engine as engine_mod
from .config import Config
from .shell import run_text

LOG = logging.getLogger("wallora.windows")


class WindowWatcher:
    def __init__(
        self,
        config: Callable[[], Config],
        displays: Callable[[], list],
        on_niri_event: Callable[[], None],
    ) -> None:
        self._config = config
        self._displays = displays
        self._on_niri_event = on_niri_event
        self.levels: dict[str, str] = {}  # display -> none | window | fullscreen
        self._niri_watch = None
        self._kwin = None  # KWin window bridge, started only on Plasma

    # lifecycle ---------------------------------------------------------

    def start_kwin(self) -> None:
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
                "python3-gobject (see `wallora doctor`)."
            )

    def stop(self) -> None:
        if self._niri_watch is not None:
            self._niri_watch.stop()
        if self._kwin is not None:
            self._kwin.stop()
            self._kwin = None

    # policy (pure) -----------------------------------------------------

    @staticmethod
    def fullscreen_action(settings: dict) -> str:
        """What to do while another window is fullscreen on this monitor."""
        if not settings.get("pause_on_fullscreen", True):
            return "none"
        action = str(settings.get("fullscreen_action") or "unload")
        return action if action in {"pause", "unload"} else "none"

    @staticmethod
    def window_action(settings: dict) -> str:
        """Action while an ordinary (not fullscreen) window is open: always pause, never unload."""
        return "pause" if settings.get("pause_on_window") in {"maximized", "any"} else "none"

    @staticmethod
    def level_action(settings: dict, level: str) -> str:
        """Action for a monitor's cover level: fullscreen uses fullscreen_action, a window only pauses."""
        if level == "fullscreen":
            return WindowWatcher.fullscreen_action(settings)
        if level == "window":
            return WindowWatcher.window_action(settings)
        return "none"

    @staticmethod
    def window_covers(mode: str, level: str) -> bool:
        if mode == "any":
            return level in {"normal", "maximized", "fullscreen"}
        if mode == "maximized":
            return level in {"maximized", "fullscreen"}
        return False

    # sources -----------------------------------------------------------

    @staticmethod
    def query_fullscreen(command: str, display: str) -> bool:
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

    def _niri_levels(self) -> dict[str, str] | None:
        """Which monitors show an open window on Niri.

        Uses the IPC event stream when it is connected and has delivered the
        initial state; otherwise falls back to polling ``niri msg``.
        Returns {display name: none|normal|fullscreen}, or None when unavailable.
        """
        names = [display.name for display in self._displays()]
        if self._niri_watch is None and os.environ.get("NIRI_SOCKET"):
            from .niri_stream import NiriWatcher

            self._niri_watch = NiriWatcher(on_change=self._on_niri_event)
            self._niri_watch.start()
        if self._niri_watch is not None and self._niri_watch.ready:
            return self._niri_watch.levels(names)
        if shutil.which("niri") is None:
            return None
        workspaces = run_text(["niri", "msg", "--json", "workspaces"])
        windows = run_text(["niri", "msg", "--json", "windows"])
        outputs = run_text(["niri", "msg", "--json", "outputs"])
        if not workspaces:
            return None
        return displays_mod.niri_window_levels(workspaces, windows, names, outputs)

    def query_windows(self) -> dict[str, str] | None:
        """Which windows are open per monitor: {display name: none|normal|maximized|fullscreen}.

        Niri is asked over its IPC, Plasma through the KWin bridge, and other
        desktops (GNOME, Cinnamon) through the org.wallora.Windows service.  None means no source is
        available for this session.
        """
        session = engine_mod.detect_session()
        if session.is_niri:
            return self._niri_levels()
        if session.is_kde:
            if self._kwin is None or not self._kwin.running:
                return None
            from .kwin_bridge import window_levels

            return window_levels([display.name for display in self._displays()])
        out = run_text([
            "gdbus", "call", "--session", "--dest", "org.wallora.Windows",
            "--object-path", "/org/wallora/Windows",
            "--method", "org.wallora.Windows.GetState",
        ])
        if not out:
            return None
        try:
            data = json.loads(ast.literal_eval(out)[0])
        except (ValueError, SyntaxError, IndexError, TypeError):
            return None
        if not isinstance(data, list):
            return None
        displays = self._displays()
        result: dict[str, str] = {}
        for display in displays:
            match = next(
                (m for m in data if isinstance(m, dict) and (m.get("x"), m.get("y")) == (display.x, display.y)),
                None,
            )
            if match is None and len(data) == 1 and len(displays) == 1 and isinstance(data[0], dict):
                match = data[0]
            result[display.name] = str(match.get("level") or "none") if match else "none"
        return result

    # refresh -----------------------------------------------------------

    def refresh(self) -> bool:
        """Poll window state for monitors that need it. True if anything changed."""
        config = self._config()
        displays = self._displays()
        command = str(config.engine.get("fullscreen_check") or "")
        mode = str(config.engine.get("pause_on_window") or "none")
        needs_windows = mode in {"maximized", "any"} or any(
            self.fullscreen_action(config.effective(d.name)) != "none" for d in displays
        )
        if self._kwin is not None:
            self._kwin.check_alive()  # before reading windows: a dropped script must not leave an old snapshot in use
        windows = self.query_windows() if needs_windows else None
        current: dict[str, str] = {}
        for display in displays:
            settings = config.effective(display.name)
            fs_action = self.fullscreen_action(settings)
            window_action = self.window_action(settings)
            if not config.assignment(display.name) or (fs_action == "none" and window_action == "none"):
                current[display.name] = "none"
                continue
            level = "none"
            if fs_action != "none" and command and self.query_fullscreen(command, display.name):
                level = "fullscreen"
            elif windows is not None:
                state = windows.get(display.name, "none")
                if state == "fullscreen" and fs_action != "none":
                    level = "fullscreen"
                elif self.window_covers(mode, state):
                    level = "window"
            current[display.name] = level
        changed = current != self.levels
        self.levels = current
        return changed
