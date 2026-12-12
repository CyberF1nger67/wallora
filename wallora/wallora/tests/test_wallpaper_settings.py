import tempfile
import unittest
from pathlib import Path

from wallora.config import Config, coerce_wallpaper_value


class WallpaperSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.config = Config(self.path)
        self.config.save()

    def tearDown(self):
        self.tmp.cleanup()

    def test_coerce_clamps_and_types(self):
        self.assertEqual(coerce_wallpaper_value("fps", "999"), 480)
        self.assertEqual(coerce_wallpaper_value("volume", -5), 0)
        self.assertIs(coerce_wallpaper_value("muted", "false"), False)
        self.assertIs(coerce_wallpaper_value("parallax", 1), True)

    def test_coerce_rejects_unknown_choice_and_key(self):
        with self.assertRaises(ValueError):
            coerce_wallpaper_value("scaling", "zoom")
        with self.assertRaises(ValueError):
            coerce_wallpaper_value("backend", "x11")

    def test_settings_follow_wallpaper_to_display(self):
        self.config.update_wallpaper_settings("workshop:1", {"fps": 60, "volume": 20})
        self.config.set_assignment("DP-1", "workshop:1")
        self.config.set_assignment("HDMI-1", "workshop:1")
        for display in ("DP-1", "HDMI-1"):
            settings = self.config.effective(display)
            self.assertEqual(settings["fps"], 60)
            self.assertEqual(settings["volume"], 20)

    def test_other_wallpaper_keeps_global_defaults(self):
        self.config.update_wallpaper_settings("workshop:1", {"fps": 60})
        self.config.set_assignment("DP-1", "workshop:2")
        self.assertEqual(self.config.effective("DP-1")["fps"], self.config.engine["fps"])

    def test_none_resets_one_key_and_empty_entry_is_removed(self):
        self.config.update_wallpaper_settings("workshop:1", {"fps": 60, "muted": True})
        self.config.update_wallpaper_settings("workshop:1", {"fps": None})
        self.assertEqual(self.config.wallpaper_settings("workshop:1"), {"muted": True})
        self.config.update_wallpaper_settings("workshop:1", {"muted": None})
        self.assertNotIn("workshop:1", self.config.wallpapers)

    def test_properties_merge_and_persist(self):
        self.config.update_wallpaper_settings("workshop:1", {"properties": {"speed": 2}})
        self.config.update_wallpaper_settings("workshop:1", {"properties": {"color": "1 0 0"}})
        reloaded = Config.load(self.path)
        self.assertEqual(reloaded.wallpaper_settings("workshop:1")["properties"], {"speed": 2, "color": "1 0 0"})

    def test_unknown_keys_are_ignored_on_update(self):
        self.config.update_wallpaper_settings("workshop:1", {"fps": 30, "backend": "x11"})
        self.assertEqual(self.config.wallpaper_settings("workshop:1"), {"fps": 30})


if __name__ == "__main__":
    unittest.main()


class GlobalSettingsTests(unittest.TestCase):
    def test_global_values_are_validated(self):
        from wallora.config import coerce_global_value

        self.assertEqual(coerce_global_value("fps", "60"), 60)
        self.assertIs(coerce_global_value("desktop_icons", "off"), False)
        self.assertEqual(coerce_global_value("backend", "x11-desktop"), "x11-desktop")
        self.assertEqual(coerce_global_value("fullscreen_check", "  /x/check.sh  "), "/x/check.sh")
        with self.assertRaises(ValueError):
            coerce_global_value("backend", "wayland")
        with self.assertRaises(ValueError):
            coerce_global_value("fullscreen_action", "explode")
        with self.assertRaises(ValueError):
            coerce_global_value("unknown_key", 1)

    def test_wallpaper_inherits_when_value_reset_to_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(Path(tmp) / "c.json")
            config.engine["fps"] = 30
            config.save()
            config.update_wallpaper_settings("workshop:1", {"fps": 60})
            config.set_assignment("DP-1", "workshop:1")
            self.assertEqual(config.effective("DP-1")["fps"], 60)
            config.update_wallpaper_settings("workshop:1", {"fps": None})
            config.engine["fps"] = 45
            config.save()
            self.assertEqual(config.effective("DP-1")["fps"], 45)


class DaemonWallpaperSettingsTests(unittest.TestCase):
    """Regression: the wallpaper-settings command failed with NameError due to an import."""

    def test_get_wallpaper_settings_returns_properties_and_assignment(self):
        import json
        import threading
        from types import SimpleNamespace

        from wallora.catalog import Wallpaper
        from wallora.daemon import Daemon

        with tempfile.TemporaryDirectory() as tmp:
            daemon = Daemon.__new__(Daemon)
            daemon.wire_services()
            daemon.config = Config(Path(tmp) / "c.json")
            daemon.config.save()
            wallpaper = Wallpaper(
                ref="workshop:42", source="workshop", path=Path("/x"), title="Test", type="scene",
                properties={"speed": {"type": "slider", "min": 0, "max": 10, "value": 3}},
            )

            class Catalog:
                def resolve(self, ref):
                    return wallpaper

            daemon.catalog = Catalog()
            daemon.displays = [SimpleNamespace(name="DP-1")]
            daemon.steam = None
            daemon.lock = threading.RLock()
            daemon.config.set_assignment("DP-1", "workshop:42")
            info = daemon.settings.get_wallpaper_settings("workshop:42")
            json.dumps(info)
            self.assertIn("speed", info["properties"])
            self.assertEqual(info["assigned"], ["DP-1"])
            self.assertIn("fps", info["defaults"])
