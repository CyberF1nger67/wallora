"""Power and session state: battery, screen lock and user idle.

The daemon polls these.  Each flag says whether the renderers should be paused
or slowed down for that reason; the daemon combines them into one decision.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

from .config import Config
from .shell import run_text

POWER_SUPPLY = Path("/sys/class/power_supply")


class PowerState:
    def __init__(self, config: Callable[[], Config]) -> None:
        self._config = config
        self.battery_paused = False
        self.battery_limited = False
        self.locked = False
        self.idle = False

    @property
    def paused(self) -> bool:
        """True if screen lock, idle or battery (with action "pause") asks for a pause."""
        return self.battery_paused or self.locked or self.idle

    # battery -----------------------------------------------------------

    def battery_mode(self) -> str:
        """What to do on battery power: none, pause or limit_fps."""
        engine = self._config().engine
        mode = engine.get("battery_action")
        if mode in {"none", "pause", "limit_fps"}:
            return mode
        # Older configs only have the boolean pause_on_battery.
        return "pause" if engine.get("pause_on_battery") else "none"

    @staticmethod
    def battery_discharging(base: Path = POWER_SUPPLY) -> bool:
        batteries: list[tuple[bool, bool]] = []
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

    def battery_state(self) -> tuple[bool, bool]:
        """(paused, fps_limited) because the machine runs on battery."""
        mode = self.battery_mode()
        if mode == "none":
            return False, False
        on_battery = self.battery_discharging()
        return (mode == "pause" and on_battery, mode == "limit_fps" and on_battery)

    def update_battery(self) -> None:
        self.battery_paused, self.battery_limited = self.battery_state()

    # screen lock and idle ----------------------------------------------

    def screen_locked(self) -> bool:
        if not self._config().engine.get("pause_on_lock", True):
            return False
        session = os.environ.get("XDG_SESSION_ID")
        argv = ["loginctl", "show-session"] + ([session] if session else []) + ["-p", "LockedHint", "--value"]
        if run_text(argv).lower() == "yes":
            return True
        out = run_text([
            "gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
            "--object-path", "/org/gnome/ScreenSaver",
            "--method", "org.gnome.ScreenSaver.GetActive",
        ])
        return "true" in out.lower()

    def user_idle(self) -> bool:
        try:
            minutes = int(self._config().engine.get("pause_on_idle") or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            return False
        out = run_text([
            "gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
            "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
            "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime",
        ]) or run_text(["xprintidle"])
        # gdbus prints "(uint64 12345,)": the idle time is the last number.
        numbers = re.findall(r"\d+", out)
        return bool(numbers) and int(numbers[-1]) >= minutes * 60_000

    def refresh(self) -> bool:
        """Poll screen lock and idle state. True if either changed."""
        locked, idle = self.screen_locked(), self.user_idle()
        changed = (locked, idle) != (self.locked, self.idle)
        self.locked, self.idle = locked, idle
        return changed
