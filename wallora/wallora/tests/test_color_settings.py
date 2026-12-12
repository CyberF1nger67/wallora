"""Color settings: registry, neutral defaults and the renderer flags they produce."""

from __future__ import annotations

import unittest
from unittest import mock

from wallora import config, engine, i18n
from wallora.options import OPTIONS, coerce_option

COLOR_KEYS = ("color_scheme", "color_temperature", "brightness", "contrast", "saturation")


class ColorRegistryTest(unittest.TestCase):
    def test_color_settings_are_wallpaper_settings_with_display_overrides(self):
        for key in COLOR_KEYS:
            self.assertIn(key, config.WALLPAPER_KEYS)
            self.assertIn(key, config.DISPLAY_OVERRIDES)

    def test_defaults_are_neutral(self):
        engine_defaults = config.DEFAULTS["engine"]
        self.assertEqual(engine_defaults["color_scheme"], "default")
        for key in ("color_temperature", "brightness", "contrast", "saturation"):
            self.assertEqual(engine_defaults[key], 0)

    def test_sliders_are_clamped_to_plus_minus_100(self):
        self.assertEqual(coerce_option(OPTIONS["brightness"], 500), 100)
        self.assertEqual(coerce_option(OPTIONS["contrast"], -500), -100)
        self.assertEqual(coerce_option(OPTIONS["color_temperature"], "-30"), -30)

    def test_scheme_must_be_known(self):
        with self.assertRaises(ValueError):
            coerce_option(OPTIONS["color_scheme"], "neon")

    def test_every_color_label_is_translated(self):
        i18n.set_language("en")
        try:
            for key in COLOR_KEYS:
                self.assertNotEqual(i18n.tr(OPTIONS[key].label), OPTIONS[key].label, key)
        finally:
            i18n.set_language("ru")


class ColorFlagsTest(unittest.TestCase):
    def test_neutral_values_add_nothing(self):
        with mock.patch.object(engine, "_engine_supports", return_value=True):
            flags, warnings = engine._color_adjustments(
                engine.Path("/x"), {key: config.DEFAULTS["engine"][key] for key in COLOR_KEYS})
        self.assertEqual(flags, [])
        self.assertEqual(warnings, [])

    def test_changed_values_become_flags_with_equals_form(self):
        with mock.patch.object(engine, "_engine_supports", return_value=True):
            flags, _ = engine._color_adjustments(
                engine.Path("/x"),
                {"color_scheme": "sepia", "color_temperature": -20, "brightness": 0,
                 "contrast": 15, "saturation": "-40"})
        self.assertEqual(flags, [
            "--color-scheme=sepia", "--color-temperature=-20", "--contrast=15", "--saturation=-40",
        ])

    def test_old_engine_gets_a_warning_and_no_flags(self):
        with mock.patch.object(engine, "_engine_supports", return_value=False):
            flags, warnings = engine._color_adjustments(
                engine.Path("/x"), {"color_scheme": "grayscale", "brightness": 10})
        self.assertEqual(flags, [])
        self.assertEqual(len(warnings), 2)
        self.assertTrue(all("Rebuild the engine" in w for w in warnings))

    def test_zero_is_a_real_value_not_a_missing_one(self):
        self.assertEqual(engine._color_int(0, -100, 100), 0)
        self.assertEqual(engine._color_int(None, -100, 100), 0)
        self.assertEqual(engine._color_int("junk", -100, 100), 0)
        self.assertEqual(engine._color_int(250, -100, 100), 100)


if __name__ == "__main__":
    unittest.main()
