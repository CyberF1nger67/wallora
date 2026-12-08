"""Configuration persistence and effective per-display settings."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from wpe_linux.config import Config, PRESETS


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_defaults_and_creation(self) -> None:
        config = Config.load(self.path)
        self.assertTrue(self.path.is_file())
        self.assertEqual(config.engine["fps"], 30)
        self.assertEqual(config.engine["scaling"], "fill")
        self.assertEqual(config.engine["layer"], "auto")

    def test_assignment_and_overrides(self) -> None:
        config = Config.load(self.path)
        config.set_assignment("DP-1", "workshop:123", {"fps": 45, "muted": True})
        config.save()
        reloaded = Config.load(self.path)
        self.assertEqual(reloaded.assignment("DP-1"), "workshop:123")
        settings = reloaded.effective("DP-1")
        self.assertEqual(settings["fps"], 45)
        self.assertTrue(settings["muted"])
        # Global settings are unaffected by a display override.
        self.assertEqual(reloaded.engine["fps"], 30)

    def test_properties(self) -> None:
        config = Config.load(self.path)
        config.set_property("DP-1", "schemecolor", "1 0 0")
        config.save()
        reloaded = Config.load(self.path)
        self.assertEqual(reloaded.effective("DP-1")["properties"], {"schemecolor": "1 0 0"})

    def test_presets(self) -> None:
        config = Config.load(self.path)
        config.apply_preset("performance")
        self.assertEqual(config.engine["fps"], PRESETS["performance"]["fps"])
        self.assertTrue(config.engine["muted"])

    def test_legacy_string_assignment(self) -> None:
        self.path.write_text(json.dumps({"displays": {"DP-1": "workshop:5"}}), encoding="utf-8")
        config = Config.load(self.path)
        self.assertEqual(config.assignment("DP-1"), "workshop:5")
        self.assertEqual(config.effective("DP-1")["wallpaper"], "workshop:5")

    def test_corrupt_file_is_kept(self) -> None:
        self.path.write_text("{not json", encoding="utf-8")
        config = Config.load(self.path)
        self.assertTrue((self.path.parent / "config.broken.json").is_file())
        self.assertEqual(config.engine["fps"], 30)


if __name__ == "__main__":
    unittest.main()
