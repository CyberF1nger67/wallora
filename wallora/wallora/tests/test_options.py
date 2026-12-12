"""The settings registry must keep the key sets and validation it replaced."""

import unittest

from wallora import config
from wallora.options import OPTIONS, coerce_option


class RegistryKeySetsTest(unittest.TestCase):
    def test_wallpaper_keys(self):
        self.assertEqual(
            config.WALLPAPER_KEYS,
            {
                "fps", "scaling", "clamping", "hwdec", "volume", "muted", "audio_reactive",
                "automute", "interactive", "parallax", "particles", "pause_on_fullscreen",
                "fullscreen_pause_only_active", "fullscreen_action", "layer", "properties",
                "color_scheme", "color_temperature", "brightness", "contrast", "saturation",
            },
        )

    def test_global_extra_keys(self):
        self.assertEqual(
            config.GLOBAL_EXTRA_KEYS,
            {
                "pause_on_battery", "battery_action", "battery_fps", "pause_on_lock",
                "pause_on_idle", "low_priority", "pause_on_window", "kde_icons",
                "desktop_icons", "backend", "fullscreen_check", "render_scale",
                "transcode_video", "texture_quality", "texture_filter",
            },
        )

    def test_global_keys_are_wallpaper_minus_properties_plus_extras(self):
        self.assertEqual(
            config.GLOBAL_KEYS,
            (config.WALLPAPER_KEYS - {"properties"}) | config.GLOBAL_EXTRA_KEYS,
        )

    def test_display_overrides_include_wallpaper_and_display_only_keys(self):
        self.assertTrue(config.WALLPAPER_KEYS <= config.DISPLAY_OVERRIDES)
        self.assertTrue({"pause_on_battery", "enabled", "extra_args", "env"} <= config.DISPLAY_OVERRIDES)
        self.assertFalse({"battery_fps", "backend", "render_scale"} & config.DISPLAY_OVERRIDES)

    def test_choices_are_derived_from_choice_options(self):
        expected = {name for name, opt in OPTIONS.items() if opt.kind == "choice"}
        self.assertEqual(set(config.CHOICES), expected)
        self.assertEqual(config.CHOICES["backend"], {"auto", "layer-shell", "x11-desktop", "x11-root"})

    def test_every_key_in_scopes_is_registered(self):
        for key in config.GLOBAL_KEYS | config.DISPLAY_OVERRIDES:
            if key in {"enabled", "extra_args", "env"}:
                continue
            self.assertIn(key, OPTIONS)


class CoercionTest(unittest.TestCase):
    def test_int_is_clamped(self):
        self.assertEqual(config.coerce_wallpaper_value("fps", "999"), 480)
        self.assertEqual(config.coerce_global_value("battery_fps", 0), 1)
        self.assertEqual(config.coerce_global_value("pause_on_idle", -5), 0)

    def test_scale_is_rejected_outside_range(self):
        self.assertEqual(config.coerce_global_value("render_scale", "0.5"), 0.5)
        with self.assertRaisesRegex(ValueError, "render_scale must be between 0.25 and 1.0"):
            config.coerce_global_value("render_scale", 2)

    def test_choice_error_lists_sorted_values(self):
        with self.assertRaisesRegex(ValueError, "backend must be one of auto, layer-shell, x11-desktop, x11-root"):
            config.coerce_global_value("backend", "wayland")

    def test_wallpaper_rejects_global_only_key_and_vice_versa(self):
        with self.assertRaises(ValueError):
            config.coerce_wallpaper_value("battery_fps", 10)
        with self.assertRaises(ValueError):
            config.coerce_global_value("properties", {})

    def test_text_is_stripped(self):
        self.assertEqual(config.coerce_global_value("fullscreen_check", "  /x/check.sh  "), "/x/check.sh")

    def test_object_drops_none_and_stringifies(self):
        result = coerce_option(OPTIONS["properties"], {"a": 1, "b": None, "c": 2.5, "d": "s"})
        self.assertEqual(result, {"a": 1, "c": 2.5, "d": "s"})


if __name__ == "__main__":
    unittest.main()


class SettingsSchemaTest(unittest.TestCase):
    """The settings page is built from the registry; labels must match it."""

    def setUp(self):
        from wallora import settings_schema

        self.schema = settings_schema

    def test_every_row_matches_registry(self):
        kinds = {"scale": "float", "int": "int", "choice": "choice", "bool": "bool", "text": "text"}
        for _title, rows in self.schema.GROUPS:
            for key, label, kind, extra in rows:
                option = OPTIONS[key]
                self.assertEqual(kind, kinds[option.kind], key)
                self.assertTrue(label, key)
                if option.kind == "choice":
                    self.assertEqual({code for code, _ in extra}, set(option.choices), key)

    def test_every_choice_option_has_labels(self):
        for name, option in OPTIONS.items():
            if option.kind == "choice":
                self.assertIn(name, self.schema.CHOICE_LABELS)

    def test_layout_keys_have_labels_and_are_unique(self):
        keys = [k for _title, ks in self.schema.LAYOUT for k in ks]
        self.assertEqual(len(keys), len(set(keys)))
        for key in keys:
            self.assertIn(key, self.schema.FIELD_LABELS)
            self.assertIn(key, OPTIONS)

    def test_scale_row_keeps_step(self):
        rows = {key: extra for _t, rs in self.schema.GROUPS for key, _l, _k, extra in rs}
        self.assertEqual(rows["render_scale"], (0.25, 1.0, 0.05, False))
