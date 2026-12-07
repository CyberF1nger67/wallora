"""PowerState and WindowWatcher work on their own, without a Daemon."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wpe_linux.config import Config
from wpe_linux.fullscreen import WindowWatcher
from wpe_linux.power import PowerState


class PowerStateTests(unittest.TestCase):
    def _power(self, engine=None):
        config = Config(Path(tempfile.mkdtemp()) / "c.json", {"engine": engine or {}})
        return PowerState(lambda: config)

    def test_paused_combines_lock_idle_and_battery(self):
        power = self._power()
        self.assertFalse(power.paused)
        power.idle = True
        self.assertTrue(power.paused)
        power.idle = False
        power.battery_paused = True
        self.assertTrue(power.paused)

    def test_update_battery_sets_flags_from_state(self):
        power = self._power({"battery_action": "limit_fps"})
        with mock.patch.object(PowerState, "battery_discharging", return_value=True):
            power.update_battery()
        self.assertEqual((power.battery_paused, power.battery_limited), (False, True))

    def test_refresh_reports_change_only_once(self):
        power = self._power({"pause_on_lock": False, "pause_on_idle": 0})
        self.assertFalse(power.refresh())
        with mock.patch.object(PowerState, "screen_locked", return_value=True):
            self.assertTrue(power.refresh())
            self.assertFalse(power.refresh())
        self.assertTrue(power.locked)


class WindowWatcherTests(unittest.TestCase):
    def _watcher(self, engine):
        config = Config(Path(tempfile.mkdtemp()) / "c.json", {"engine": engine})
        config.set_assignment("DP-1", "local:x")
        displays = [SimpleNamespace(name="DP-1", x=0, y=0)]
        return WindowWatcher(lambda: config, lambda: displays, lambda: None), config

    def test_detector_command_reports_fullscreen(self):
        watcher, _ = self._watcher({"fullscreen_check": "/bin/true", "fullscreen_action": "unload"})
        self.assertTrue(watcher.refresh())
        self.assertEqual(watcher.levels, {"DP-1": "fullscreen"})

    def test_change_is_reported_once(self):
        watcher, config = self._watcher({"fullscreen_check": "/bin/true", "fullscreen_action": "unload"})
        self.assertTrue(watcher.refresh())
        self.assertFalse(watcher.refresh())
        config.engine["fullscreen_check"] = "/bin/false"
        self.assertTrue(watcher.refresh())
        self.assertEqual(watcher.levels, {"DP-1": "none"})

    def test_unassigned_display_is_never_checked(self):
        watcher, config = self._watcher({"fullscreen_check": "/bin/true"})
        config.clear_assignment("DP-1")
        watcher.refresh()
        self.assertEqual(watcher.levels, {"DP-1": "none"})


if __name__ == "__main__":
    unittest.main()
