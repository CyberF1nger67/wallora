import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wpe_linux.config import GLOBAL_KEYS, PRESETS, Config, coerce_global_value
from wpe_linux.daemon import Daemon


def make_daemon(engine: dict) -> Daemon:
    daemon = Daemon.__new__(Daemon)
    daemon.config = Config(Path(tempfile.gettempdir()) / "wpe-test.json", {"engine": engine})
    daemon._locked = False
    daemon._idle = False
    return daemon


class PresetTests(unittest.TestCase):
    def test_every_preset_key_is_a_global_setting(self):
        for name, values in PRESETS.items():
            for key in values:
                self.assertIn(key, GLOBAL_KEYS, f"{name}: {key}")
                coerce_global_value(key, values[key])

    def test_coerce_limits(self):
        self.assertEqual(coerce_global_value("battery_fps", 0), 1)
        self.assertEqual(coerce_global_value("pause_on_idle", -5), 0)
        with self.assertRaises(ValueError):
            coerce_global_value("battery_action", "explode")


class BatteryTests(unittest.TestCase):
    def test_mode_falls_back_to_legacy_flag(self):
        self.assertEqual(make_daemon({"pause_on_battery": True})._battery_mode(), "pause")
        self.assertEqual(make_daemon({})._battery_mode(), "none")
        self.assertEqual(make_daemon({"battery_action": "limit_fps", "pause_on_battery": True})._battery_mode(), "limit_fps")

    def test_state_depends_on_mode(self):
        with mock.patch.object(Daemon, "_battery_discharging", return_value=True):
            self.assertEqual(make_daemon({"battery_action": "pause"})._battery_state(), (True, False))
            self.assertEqual(make_daemon({"battery_action": "limit_fps"})._battery_state(), (False, True))
            self.assertEqual(make_daemon({"battery_action": "none"})._battery_state(), (False, False))
        with mock.patch.object(Daemon, "_battery_discharging", return_value=False):
            self.assertEqual(make_daemon({"battery_action": "pause"})._battery_state(), (False, False))


class LockIdleTests(unittest.TestCase):
    def test_lock_via_loginctl(self):
        daemon = make_daemon({"pause_on_lock": True})
        with mock.patch.object(Daemon, "_run_text", return_value="yes"):
            self.assertTrue(daemon._screen_locked())
        with mock.patch.object(Daemon, "_run_text", return_value=""):
            self.assertFalse(daemon._screen_locked())

    def test_lock_disabled(self):
        daemon = make_daemon({"pause_on_lock": False})
        with mock.patch.object(Daemon, "_run_text", return_value="yes"):
            self.assertFalse(daemon._screen_locked())

    def test_idle_threshold(self):
        daemon = make_daemon({"pause_on_idle": 5})
        with mock.patch.object(Daemon, "_run_text", return_value="(uint64 299999,)"):
            self.assertFalse(daemon._user_idle())
        with mock.patch.object(Daemon, "_run_text", return_value="(uint64 300000,)"):
            self.assertTrue(daemon._user_idle())
        self.assertFalse(make_daemon({"pause_on_idle": 0})._user_idle())

    def test_system_paused_combines_states(self):
        daemon = make_daemon({})
        daemon._global_paused = False
        daemon._battery_paused = False
        self.assertFalse(daemon._system_paused())
        daemon._locked = True
        self.assertTrue(daemon._system_paused())


if __name__ == "__main__":
    unittest.main()


class WindowPauseTests(unittest.TestCase):
    def test_window_covers(self):
        self.assertTrue(Daemon._window_covers("any", "normal"))
        self.assertFalse(Daemon._window_covers("any", "none"))
        self.assertFalse(Daemon._window_covers("maximized", "normal"))
        self.assertTrue(Daemon._window_covers("maximized", "maximized"))
        self.assertTrue(Daemon._window_covers("maximized", "fullscreen"))
        self.assertFalse(Daemon._window_covers("none", "fullscreen"))

    def test_window_is_always_pause_never_unload(self):
        # An ordinary window only pauses, even when fullscreen_action is "unload".
        settings = {"pause_on_fullscreen": True, "fullscreen_action": "unload", "pause_on_window": "any"}
        self.assertEqual(Daemon._level_action(settings, "window"), "pause")
        self.assertEqual(Daemon._level_action(settings, "fullscreen"), "unload")
        self.assertEqual(Daemon._level_action(settings, "none"), "none")

    def test_window_action_off_when_window_pause_disabled(self):
        settings = {"pause_on_fullscreen": True, "fullscreen_action": "pause", "pause_on_window": "none"}
        self.assertEqual(Daemon._level_action(settings, "window"), "none")
        self.assertEqual(Daemon._level_action(settings, "fullscreen"), "pause")

    def test_fullscreen_action_none_still_pauses_for_windows(self):
        settings = {"pause_on_fullscreen": False, "pause_on_window": "any"}
        self.assertEqual(Daemon._level_action(settings, "fullscreen"), "none")
        self.assertEqual(Daemon._level_action(settings, "window"), "pause")

    def test_query_windows_matches_displays_by_origin(self):
        from types import SimpleNamespace

        daemon = make_daemon({})
        daemon.displays = [SimpleNamespace(name="DP-1", x=0, y=0), SimpleNamespace(name="HDMI-1", x=1920, y=0)]
        payload = '[{"x":0,"y":0,"width":1920,"height":1080,"level":"maximized"},' \
                  '{"x":1920,"y":0,"width":1920,"height":1080,"level":"none"}]'
        out = "(" + repr(payload) + ",)"
        with mock.patch.object(Daemon, "_run_text", return_value=out):
            self.assertEqual(daemon._query_windows(), {"DP-1": "maximized", "HDMI-1": "none"})
        with mock.patch.object(Daemon, "_run_text", return_value=""):
            self.assertIsNone(daemon._query_windows())

    def test_refresh_uses_window_state(self):
        from types import SimpleNamespace

        daemon = make_daemon({"pause_on_window": "maximized"})
        daemon.displays = [SimpleNamespace(name="DP-1", x=0, y=0)]
        daemon._fullscreen = {}
        daemon.config.set_assignment("DP-1", "local:x")
        with mock.patch.object(Daemon, "_query_windows", return_value={"DP-1": "maximized"}):
            self.assertTrue(daemon._refresh_fullscreen())
            self.assertEqual(daemon._fullscreen["DP-1"], "window")
        with mock.patch.object(Daemon, "_query_windows", return_value={"DP-1": "fullscreen"}):
            daemon.config.engine["fullscreen_action"] = "unload"
            self.assertTrue(daemon._refresh_fullscreen())
            self.assertEqual(daemon._fullscreen["DP-1"], "fullscreen")
        with mock.patch.object(Daemon, "_query_windows", return_value={"DP-1": "normal"}):
            daemon._refresh_fullscreen()
            self.assertEqual(daemon._fullscreen["DP-1"], "none")



class PauseWarmupTests(unittest.TestCase):
    def test_fresh_renderer_is_frozen_only_after_warmup(self):
        from types import SimpleNamespace

        daemon = make_daemon({})
        proc = SimpleNamespace(alive=True, state="running", pause_after=100.0, pause=mock.Mock())
        daemon.processes = {"DP-1": proc}
        daemon._settle_pauses(99.0)
        proc.pause.assert_not_called()
        self.assertEqual(proc.pause_after, 100.0)
        daemon._settle_pauses(100.5)
        proc.pause.assert_called_once()
        self.assertIsNone(proc.pause_after)
