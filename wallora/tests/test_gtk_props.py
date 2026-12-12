"""GTK 4 wallpaper properties editor: loading, controls and saving.

Daemon replies are replaced; we check which fields appear and what goes to set-wallpaper-settings.
GTK 4 and a display are required; without them the tests are skipped.
"""

from __future__ import annotations

import itertools
import os
import tempfile
import unittest
from pathlib import Path

from wallora import gtk_common, gtk_picker

_APP_IDS = itertools.count(1)


def next_app_id() -> str:
    return f"{gtk_picker.APP_ID}.test{next(_APP_IDS)}"

from tests.test_gtk_picker import FakeRequest, pump_until, write_jpeg

HAVE_GTK = gtk_common.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))

PROPERTIES = {
    "speed": {"type": "slider", "text": "Скорость", "value": 1.5, "min": 0.0, "max": 5.0, "step": 0.1},
    "count": {"type": "slider", "text": "Число", "value": 10, "min": 1, "max": 50, "step": 1},
    "tint": {"type": "color", "text": "Цвет", "value": "0.1 0.2 0.3"},
    "fancy": {"type": "bool", "text": "Эффекты", "value": True},
    "mode": {"type": "combo", "text": "Режим", "value": "b",
             "options": [{"value": "a", "label": "Первый"}, {"value": "b", "label": "Второй"}]},
    "heading": {"type": "group", "text": "<b>Раздел</b> описания"},
}


class PropsRequest(FakeRequest):
    def __init__(self, entries, properties):
        super().__init__(entries)
        self.properties = properties
        self.saved: list[dict] = []

    def __call__(self, command: str, **payload) -> dict:
        if command == "wallpaper-settings":
            return {"properties": self.properties, "settings": {"properties": {"speed": 2.5}}}
        if command == "set-wallpaper-settings":
            self.saved.append(payload)
            return {"displays": []}
        return super().__call__(command, **payload)


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class PropsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        preview = Path(self.tmp.name) / "p.jpg"
        write_jpeg(preview, (640, 360))
        self.entry = {"ref": "workshop:7", "id": "7", "source": "workshop", "title": "Rain",
                      "type": "scene", "preview": str(preview), "tags": [], "audio": False,
                      "supported": True}
        self.request = PropsRequest([self.entry], PROPERTIES)
        self.picker = gtk_picker.GtkPicker(
            self.request, app_id=next_app_id())
        self.picker.app.register(None)
        self.picker._on_activate(self.picker.app)
        self.addCleanup(self.picker.window.destroy)
        self.assertTrue(pump_until(lambda: self.picker.flow.get_child_at_index(0) is not None))

    def _select_first(self) -> None:
        self.picker.flow.select_child(self.picker.flow.get_child_at_index(0))

    def test_selecting_wallpaper_builds_controls_from_properties(self) -> None:
        self._select_first()
        self.assertTrue(pump_until(lambda: self.picker._props_form is not None))
        form = self.picker._props_form
        keys = [field[0] for field in form._fields]
        self.assertEqual(keys, ["speed", "count", "tint", "fancy", "mode"])  # group becomes the label
        values = form.values()
        self.assertEqual(values["speed"], 2.5)  # a saved value takes precedence over the default
        self.assertEqual(values["fancy"], True)
        self.assertEqual(values["mode"], "b")

    def test_save_sends_edited_values_to_daemon(self) -> None:
        self._select_first()
        self.assertTrue(pump_until(lambda: self.picker._props_form is not None))
        self.picker._props_form.set_value("count", 33)
        self.picker._props_form.set_value("fancy", False)
        self.picker._props_form.set_value("mode", "a")
        self.picker.save_props()
        self.assertTrue(pump_until(lambda: bool(self.request.saved)))
        sent = self.request.saved[0]
        self.assertEqual(sent["ref"], "workshop:7")
        self.assertEqual(sent["values"]["properties"]["count"], 33)
        self.assertFalse(sent["values"]["properties"]["fancy"])
        self.assertEqual(sent["values"]["properties"]["mode"], "a")
        self.assertTrue(pump_until(lambda: "Свойства сохранены" in self.picker.status.get_text()))

    def test_bad_number_is_reported_and_not_sent(self) -> None:
        self._select_first()
        self.assertTrue(pump_until(lambda: self.picker._props_form is not None))
        self.picker._props_form.set_value("count", "много")
        self.picker.save_props()
        self.assertEqual(self.request.saved, [])
        self.assertIn("Проверьте значения свойств", self.picker.status.get_text())

    def test_wallpaper_without_properties_says_so(self) -> None:
        self.request.properties = {}
        self._select_first()
        self.assertTrue(pump_until(lambda: "нет настраиваемых свойств" in self._props_text()))
        self.assertIsNone(self.picker._props_form)

    def test_save_button_follows_selection(self) -> None:
        self.assertFalse(self.picker.save_props_button.get_sensitive())
        self._select_first()
        self.assertTrue(pump_until(lambda: self.picker.save_props_button.get_sensitive()))

    def _props_text(self) -> str:
        texts = []
        child = self.picker._props_box.get_first_child()
        while child is not None:
            if hasattr(child, "get_text"):
                texts.append(child.get_text())
            child = child.get_next_sibling()
        return " | ".join(texts)


if __name__ == "__main__":
    unittest.main()
