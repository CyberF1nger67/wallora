"""GTK 4 global settings window: modes, field values, saving and the Steam page.

Daemon replies are replaced. GTK 4 and a display are required; without them the tests are skipped.
"""

from __future__ import annotations

import os
import unittest

from wallora import gtk_common
from wallora.config import PRESETS
from wallora.settings_schema import GROUPS, MODE_LABELS

HAVE_GTK = gtk_common.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def pump_until(condition, timeout: float = 5.0) -> bool:
    from tests.test_gtk_store import pump_until as _pump

    return _pump(condition, timeout)


class SettingsRequest:
    def __init__(self) -> None:
        self.saved: list[dict] = []

    def __call__(self, command: str, **payload) -> dict:
        if command == "set-global":
            self.saved.append(payload["values"])
            return {"ok": True}
        return {}


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class GlobalSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        from wallora.gtk_dialogs import GlobalSettingsWindow

        self.request = SettingsRequest()
        self.saved_results: list[dict] = []
        self.current = dict(PRESETS["balanced"])
        self.window = GlobalSettingsWindow(
            None, self.request, self.current, self.saved_results.append, on_steam_key=lambda: None,
        )
        self.window.window.present()
        self.addCleanup(self.window.window.destroy)

    def _form(self):
        return self.window._form

    def test_opens_on_mode_page_with_detected_mode(self) -> None:
        self.assertEqual(self.window._mode_dropdown.get_selected(), 1)  # "Balanced"
        self.assertEqual(self.window._stack.get_visible_child_name(), "mode")
        self.assertEqual(self.window._nav.get_selected_row().page, "mode")

    def test_every_group_has_a_page_with_its_fields(self) -> None:
        fields = {key for key, *_rest in [f for _t, rows in GROUPS for f in rows]}
        form_keys = {field[0] for field in self._form()._fields}
        self.assertEqual(form_keys, fields)
        self.assertEqual(self.window._stack.get_child_by_name("Качество и память") is not None, True)

    def test_selecting_a_mode_fills_preset_values(self) -> None:
        performance_index = [code for code, _label in MODE_LABELS].index("performance")
        self.window._mode_dropdown.set_selected(performance_index)
        values = self._form().values()
        for key, value in PRESETS["performance"].items():
            if key in values:
                self.assertEqual(values[key], value, key)

    def test_save_sends_set_global_and_closes(self) -> None:
        self.window.save()
        self.assertTrue(pump_until(lambda: bool(self.saved_results)))
        self.assertEqual(self.request.saved[0]["fps"], PRESETS["balanced"]["fps"])
        self.assertEqual(self.saved_results[0], {"ok": True})

    def test_bad_number_is_shown_and_not_sent(self) -> None:
        fps = next(w for k, _kind, w, _e, _g in self._form()._fields if k == "fps")
        fps.set_text("много")
        self.window.save()
        self.assertEqual(self.request.saved, [])
        self.assertIn("Проверьте значения", self.window._error.get_text())

    def test_daemon_error_is_shown_in_footer(self) -> None:
        def failing(command, **payload):
            raise SystemExit("демон недоступен")

        self.window._request = failing
        self.window.save()
        self.assertEqual(self.window._error.get_text(), "демон недоступен")
        self.assertEqual(self.saved_results, [])

    def test_steam_page_has_key_box(self) -> None:
        steam = self.window._stack.get_child_by_name("steam")
        self.assertIsNotNone(steam)

        def find(widget, cls):
            child = widget.get_first_child()
            while child is not None:
                if isinstance(child, cls):
                    return child
                found = find(child, cls)
                if found is not None:
                    return found
                child = child.get_next_sibling()
            return None

        from wallora.gtk_dialogs import SteamKeyBox

        self.assertIsNotNone(find(steam, SteamKeyBox))


if __name__ == "__main__":
    unittest.main()
