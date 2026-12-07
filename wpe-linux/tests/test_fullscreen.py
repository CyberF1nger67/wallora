import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wpe_linux.cli import parse_setting_value
from wpe_linux.config import Config, coerce_wallpaper_value
from wpe_linux.daemon import Daemon  # noqa: F401
from wpe_linux.fullscreen import WindowWatcher


class FullscreenActionTests(unittest.TestCase):
    def test_action_defaults_and_mapping(self):
        self.assertEqual(WindowWatcher.fullscreen_action({"pause_on_fullscreen": True, "fullscreen_action": "unload"}), "unload")
        self.assertEqual(WindowWatcher.fullscreen_action({"pause_on_fullscreen": True, "fullscreen_action": "pause"}), "pause")
        self.assertEqual(WindowWatcher.fullscreen_action({"pause_on_fullscreen": False, "fullscreen_action": "unload"}), "none")
        self.assertEqual(WindowWatcher.fullscreen_action({"pause_on_fullscreen": True, "fullscreen_action": "bogus"}), "none")

    def test_config_rejects_unknown_action(self):
        with self.assertRaises(ValueError):
            coerce_wallpaper_value("fullscreen_action", "kill")
        self.assertEqual(coerce_wallpaper_value("fullscreen_action", "unload"), "unload")

    def test_default_action_is_unload(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(Path(tmp) / "c.json")
            self.assertEqual(config.engine["fullscreen_action"], "unload")
            self.assertEqual(WindowWatcher.fullscreen_action({"pause_on_fullscreen": True}), "unload")

    def test_invalid_stored_action_falls_back_to_unload(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(Path(tmp) / "c.json", {"engine": {"fullscreen_action": "explode"}})
            config.normalise()
            self.assertEqual(config.engine["fullscreen_action"], "unload")


class QueryTests(unittest.TestCase):
    def _daemon(self):
        daemon = Daemon.__new__(Daemon)
        return daemon

    def test_exit_zero_means_fullscreen(self):
        daemon = self._daemon()
        self.assertTrue(WindowWatcher.query_fullscreen("/bin/true", "DP-1"))
        self.assertFalse(WindowWatcher.query_fullscreen("/bin/false", "DP-1"))

    def test_display_name_is_passed_in_environment(self):
        daemon = self._daemon()
        with mock.patch("wpe_linux.fullscreen.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=1)
            WindowWatcher.query_fullscreen("detect --flag", "HDMI-1")
            env = run.call_args.kwargs["env"]
            self.assertEqual(env["WPE_DISPLAY"], "HDMI-1")
            self.assertEqual(run.call_args.args[0], ["detect", "--flag"])

    def test_missing_command_is_not_fullscreen(self):
        daemon = self._daemon()
        self.assertFalse(WindowWatcher.query_fullscreen("/nonexistent/binary", "DP-1"))
        self.assertFalse(WindowWatcher.query_fullscreen("", "DP-1"))


class SetValueTests(unittest.TestCase):
    def test_parse_setting_value(self):
        self.assertIs(parse_setting_value("off"), False)
        self.assertIs(parse_setting_value("True"), True)
        self.assertEqual(parse_setting_value("60"), 60)
        self.assertEqual(parse_setting_value("unload"), "unload")


if __name__ == "__main__":
    unittest.main()
