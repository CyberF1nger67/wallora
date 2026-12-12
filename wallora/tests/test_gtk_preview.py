"""GTK 4 fullscreen preview: keys, wrapping, sync with the grid and applying.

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

from wallora.gtk_preview import PreviewWindow
from tests.test_gtk_picker import FakeRequest, pump_until, write_jpeg

HAVE_GTK = gtk_common.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def key(name: str):
    from gi.repository import Gdk

    return getattr(Gdk, f"KEY_{name}")


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class PreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        entries = []
        for index, title in enumerate(["Rain", "Forest", "Night city"]):
            preview = root / f"{index}.jpg"
            write_jpeg(preview, (640, 360))
            entries.append({"ref": f"workshop:{index}", "id": str(index), "source": "workshop",
                            "title": title, "type": "video", "preview": str(preview),
                            "tags": [], "audio": False, "supported": True})
        self.request = FakeRequest(entries)
        self.picker = gtk_picker.GtkPicker(
            self.request, app_id=next_app_id())
        self.picker.app.register(None)
        self.picker._on_activate(self.picker.app)
        self.addCleanup(self._cleanup)
        self.assertTrue(pump_until(lambda: self.picker.flow.get_child_at_index(2) is not None))

    def _cleanup(self) -> None:
        if self.picker._preview is not None:
            self.picker._preview.window.destroy()
        self.picker.window.destroy()

    def _select(self, index: int) -> None:
        self.picker.flow.select_child(self.picker.flow.get_child_at_index(index))
        self.assertTrue(pump_until(lambda: self.picker._selected is not None))

    def _open(self, index: int = 0) -> PreviewWindow:
        self._select(index)
        self.picker.open_preview()
        self.assertIsNotNone(self.picker._preview)
        return self.picker._preview

    def test_space_opens_and_escape_closes(self) -> None:
        preview = self._open(1)
        self.assertEqual(preview.index, 1)
        self.assertTrue(preview._on_key(None, key("Escape"), 0, 0))
        self.assertTrue(pump_until(lambda: preview._closed))

    def test_opening_again_replaces_the_old_window(self) -> None:
        first = self._open(0)
        self.picker.open_preview()
        self.assertTrue(first._closed)
        self.assertIsNot(self.picker._preview, first)

    def test_arrows_wrap_and_move_grid_selection(self) -> None:
        preview = self._open(0)
        preview._on_key(None, key("Left"), 0, 0)  # 0 → last
        self.assertEqual(preview.index, 2)
        self.assertEqual(self.picker._selected["title"], "Night city")
        preview._on_key(None, key("Right"), 0, 0)  # last → 0
        self.assertEqual(preview.index, 0)
        self.assertEqual(self.picker._selected["title"], "Rain")

    def test_enter_applies_current_entry(self) -> None:
        preview = self._open(0)
        preview._on_key(None, key("Right"), 0, 0)
        preview._on_key(None, key("Return"), 0, 0)
        self.assertTrue(pump_until(lambda: bool(self.request.applied)))
        self.assertEqual(self.request.applied[0]["ref"], "workshop:1")
        self.assertIsNone(self.picker._preview)

    def test_space_is_ignored_while_typing_in_search(self) -> None:
        self._select(0)
        self.picker.window.set_focus(self.picker.search)
        self.assertTrue(pump_until(lambda: isinstance(self.picker.window.get_focus(), gtk_common.Gtk.Editable)))
        self.assertFalse(self.picker._on_key(None, key("space"), 0, 0))
        self.assertIsNone(self.picker._preview)

    def test_arrows_hidden_for_single_wallpaper(self) -> None:
        single = PreviewWindow(self.picker.window, [self.request.entries[0]], 0,
                               on_apply=lambda _i: None, on_move=lambda _i: None)
        single.show()
        self.addCleanup(single.window.destroy)
        self.assertFalse(single._prev.get_visible())
        self.assertFalse(single._next.get_visible())

    def test_missing_file_shows_fallback_text(self) -> None:
        entry = dict(self.request.entries[0], preview="/nonexistent/x.jpg")
        window = PreviewWindow(self.picker.window, [entry], 0,
                               on_apply=lambda _i: None, on_move=lambda _i: None)
        window.show()
        self.addCleanup(window.window.destroy)
        self.assertTrue(window._fallback.get_visible())
        self.assertEqual(window._fallback.get_text(), "Превью недоступно")

    def test_preview_loads_picture_in_background(self) -> None:
        preview = self._open(0)
        self.assertTrue(pump_until(lambda: preview._picture.get_paintable() is not None))


if __name__ == "__main__":
    unittest.main()
