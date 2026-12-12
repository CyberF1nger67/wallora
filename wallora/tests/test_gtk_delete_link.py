"""Deletion via Gtk.AlertDialog (the dialog is replaced) and "Download by link".

The dialog is not opened: GtkPicker.alert_factory is replaced with a recording fake,
and the user's answer is set in the test. GTK 4 and a display are required; without them the tests are skipped.
"""

from __future__ import annotations

import itertools
import os
import unittest
from unittest import mock

from wallora import gtk_common, gtk_picker

_APP_IDS = itertools.count(1)


def next_app_id() -> str:
    return f"{gtk_picker.APP_ID}.test{next(_APP_IDS)}"

from tests.test_gtk_picker import FakeRequest, pump_until, write_jpeg

HAVE_GTK = gtk_common.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


class FakeAlert:
    """Records the dialog setting and answers as the test instructs."""

    created: list["FakeAlert"] = []

    def __init__(self) -> None:
        self.message = self.detail = None
        self.buttons: list[str] = []
        self.cancel = self.default = None
        self._callback = None
        self._choice: int | None = None
        self._closed = False
        FakeAlert.created.append(self)

    def set_message(self, text): self.message = text
    def set_detail(self, text): self.detail = text
    def set_buttons(self, buttons): self.buttons = list(buttons)
    def set_cancel_button(self, index): self.cancel = index
    def set_default_button(self, index): self.default = index

    def choose(self, parent, cancellable, callback):
        self.parent = parent
        self._callback = callback

    def choose_finish(self, _result):
        from gi.repository import GLib

        if self._closed:
            raise GLib.Error("closed")
        return self._choice

    def answer(self, choice: int) -> None:
        self._choice = choice
        self._callback(self, None)

    def close_without_answer(self) -> None:
        self._closed = True
        self._callback(self, None)


class DeleteRequest(FakeRequest):
    def __init__(self, entries):
        super().__init__(entries)
        self.deletes: list[dict] = []

    def __call__(self, command, **payload):
        if command == "delete":
            self.deletes.append(payload)
            if payload.get("confirm"):
                return {"ok": True}
            return {"path": "/home/u/wallpapers/rain", "displays": ["DP-1"], "steam_note": "Steam может вернуть файлы."}
        return super().__call__(command, **payload)


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class DeleteAndLinkTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile
        from pathlib import Path

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        preview = Path(self.tmp.name) / "a.jpg"
        write_jpeg(preview, (640, 360))
        self.entries = [{"ref": "workshop:9", "id": "9", "source": "workshop", "title": "Rain",
                         "type": "video", "preview": str(preview), "tags": [], "audio": False,
                         "supported": True}]
        self.request = DeleteRequest(self.entries)
        self.picker = gtk_picker.GtkPicker(
            self.request, app_id=next_app_id())
        self.picker.app.register(None)
        self.picker._on_activate(self.picker.app)
        self.addCleanup(self.picker.window.destroy)
        FakeAlert.created.clear()
        self.picker.alert_factory = FakeAlert
        self.assertTrue(pump_until(lambda: self.picker.flow.get_child_at_index(0) is not None))
        self.picker.flow.select_child(self.picker.flow.get_child_at_index(0))
        self.assertTrue(pump_until(lambda: self.picker._selected is not None))

    def _confirm_calls(self):
        return [call for call in self.request.deletes if call.get("confirm")]

    def test_dialog_shows_title_plan_and_two_buttons(self) -> None:
        self.picker.delete_selected()
        self.assertEqual(len(FakeAlert.created), 1)
        alert = FakeAlert.created[0]
        self.assertIn("Удалить «Rain» с диска?", alert.message)
        self.assertEqual(alert.buttons, ["Отмена", "Удалить"])
        self.assertEqual((alert.cancel, alert.default), (0, 0))
        self.assertIn("/home/u/wallpapers/rain", alert.detail)
        self.assertIn("Сейчас показывается на: DP-1", alert.detail)
        self.assertIn("Steam может вернуть файлы.", alert.detail)
        self.assertEqual(self.request.deletes[0], {"ref": "workshop:9", "confirm": False})
        self.assertEqual(self._confirm_calls(), [])  # nothing is deleted until the answer comes in

    def test_cancel_does_not_delete(self) -> None:
        self.picker.delete_selected()
        FakeAlert.created[-1].answer(0)
        self.assertEqual(self._confirm_calls(), [])

    def test_delete_confirmed_sends_confirm_and_reloads(self) -> None:
        self.picker.delete_selected()
        FakeAlert.created[-1].answer(1)
        self.assertTrue(pump_until(lambda: bool(self._confirm_calls())))
        self.assertEqual(self._confirm_calls()[0], {"ref": "workshop:9", "confirm": True})
        self.assertTrue(pump_until(lambda: self.picker.status.get_text().startswith("Удалено")))

    def test_dialog_closed_without_answer_does_nothing(self) -> None:
        self.picker.delete_selected()
        FakeAlert.created[-1].close_without_answer()
        self.assertEqual(self._confirm_calls(), [])
        self.assertEqual(len(self.request.deletes), 1)

    def test_link_window_requires_text(self) -> None:
        self.picker.download_by_link()
        window = self.picker._link_window
        window.submit()
        self.assertIn("Вставьте ссылку", window.note.get_text())
        self.assertTrue(window.get_visible())

    def test_link_submits_to_steam_in_background(self) -> None:
        self.picker.download_by_link()
        window = self.picker._link_window
        window.entry.set_text("https://steamcommunity.com/sharedfiles/filedetails/?id=123")
        with mock.patch("wallora.workshop.open_workshop_item", return_value=(True, "Открываю Steam")) as opener:
            window.submit()
            self.assertTrue(pump_until(lambda: self.picker.status.get_text() == "Открываю Steam"))
        opener.assert_called_once_with("https://steamcommunity.com/sharedfiles/filedetails/?id=123")
        self.assertFalse(window.get_visible())


if __name__ == "__main__":
    unittest.main()
