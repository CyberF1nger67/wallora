"""Чистая логика пикера: фильтр, подписи мониторов, текст свойств, режимы."""

import unittest

from wpe_linux.pickerlogic import display_choices, filter_entries, plain_text, property_field
from wpe_linux.settings_schema import detect_mode


class PickerLogicTests(unittest.TestCase):
    def setUp(self):
        self.entries = [
            {"title": "Ocean Waves", "id": "111", "ref": "workshop:111", "tags": ["nature", "blue"]},
            {"title": "Neon City", "id": "222", "ref": "workshop:222", "tags": ["cyberpunk"]},
            {"title": None, "id": None, "ref": "local:x", "tags": []},
        ]

    def test_empty_query_returns_all(self):
        self.assertEqual(len(filter_entries(self.entries, "  ")), 3)

    def test_matches_title_case_insensitive(self):
        result = filter_entries(self.entries, "neon")
        self.assertEqual([e["id"] for e in result], ["222"])

    def test_matches_tags_and_ids(self):
        self.assertEqual(filter_entries(self.entries, "nature")[0]["id"], "111")
        self.assertEqual(filter_entries(self.entries, "222")[0]["id"], "222")

    def test_display_choices_puts_all_first(self):
        displays = [{"name": "DP-1", "primary": True}, {"name": "HDMI-1"}]
        self.assertEqual(display_choices(displays), ["all", "primary", "DP-1", "HDMI-1"])

    def test_display_choices_without_primary(self):
        self.assertEqual(display_choices([{"name": "eDP-1"}]), ["all", "eDP-1"])


if __name__ == "__main__":
    unittest.main()


class PerformanceModeTests(unittest.TestCase):
    def test_detect_mode_matches_presets(self):
        from wpe_linux.config import PRESETS

        for name, values in PRESETS.items():
            self.assertEqual(detect_mode(dict(values)), name)
        self.assertEqual(detect_mode({"fps": 17}), "custom")


class PropertyFieldTests(unittest.TestCase):
    def test_plain_text_strips_html_and_keeps_chinese(self):

        self.assertEqual(plain_text("光标花瓣<br>Cursor petal"), "光标花瓣\nCursor petal")
        self.assertEqual(plain_text("<center><h3><b>Hello</b></h3></center>"), "Hello")
        self.assertEqual(plain_text("Tom &amp; Jerry"), "Tom & Jerry")

    def test_static_text_is_info_not_an_input(self):

        self.assertEqual(property_field({"type": "text", "text": "<b>note</b>"})[0], "info")
        self.assertEqual(property_field({"type": "group"})[0], "info")

    def test_editable_kinds_map_to_controls(self):

        self.assertEqual(property_field({"type": "bool"})[0], "bool")
        self.assertEqual(property_field({"type": "slider", "min": 0, "max": 10})[0], "float")
        self.assertEqual(property_field({"type": "combo", "options": []})[0], "choice")
        self.assertEqual(property_field({"type": "color"})[0], "text")
        self.assertEqual(property_field({"type": "textinput"})[0], "text")

if __name__ == "__main__":
    unittest.main()
