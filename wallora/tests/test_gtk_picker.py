"""GTK 4 picker: thumbnails, theme and the main window behaviour.

Window tests need GTK 4 and a display (X11 or Wayland); without them they are skipped.
"""

from __future__ import annotations

import itertools
import os
import tempfile
import time
import unittest
from pathlib import Path

from wallora import gtk_picker, theme

_APP_IDS = itertools.count(1)


def next_app_id() -> str:
    return f"{gtk_picker.APP_ID}.test{next(_APP_IDS)}"

from wallora.pickerlogic import GB, MB

HAVE_GTK = gtk_picker.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def write_jpeg(path: Path, size: tuple[int, int]) -> None:
    from PIL import Image

    Image.new("RGB", size, (40, 120, 200)).save(path, "JPEG", quality=80)


@unittest.skipUnless(HAVE_GTK, "needs PyGObject with GTK 4")
class ThumbnailTests(unittest.TestCase):
    def test_cover_pixbuf_has_exact_size_for_wide_and_tall_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wide = Path(tmp) / "wide.jpg"
            tall = Path(tmp) / "tall.jpg"
            write_jpeg(wide, (1920, 1080))
            write_jpeg(tall, (600, 1600))
            for path in (wide, tall):
                pixbuf = gtk_picker.cover_pixbuf(str(path), (234, 130))
                self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (234, 130))


@unittest.skipUnless(HAVE_GTK, "needs PyGObject with GTK 4")
class ThemeTests(unittest.TestCase):
    def test_css_uses_the_shared_palette(self) -> None:
        css = gtk_picker.css_text()
        for colour in (theme.BG, theme.TEXT, theme.ACCENT, theme.DANGER, theme.BORDER):
            self.assertIn(colour, css)
        self.assertIn(f"min-height: {theme.CONTROL_H}px", css)


class FakeRequest:
    """Replaces requests to the daemon: replies with a list and remembers apply commands."""

    def __init__(self, entries: list[dict]) -> None:
        self.entries = entries
        self.applied: list[dict] = []

    def __call__(self, command: str, **payload) -> dict:
        if command == "list":
            return {"wallpapers": self.entries, "missing": [], "steam": {}}
        if command == "displays":
            return [{"name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1080,
                     "scale": 1, "primary": True}]
        if command == "apply":
            self.applied.append(payload)
            return {"displays": [payload["display"]], "errors": {}}
        return {}


def pump_until(condition, timeout: float = 5.0) -> bool:
    from gi.repository import GLib

    context = GLib.MainContext.default()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        while context.pending():
            context.iteration(False)
        if condition():
            return True
        time.sleep(0.01)
    return False


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class WindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        entries = []
        # title, size in bytes, days since download
        sample = [("Rain", 50 * MB, 2), ("Forest", 2 * GB, 100), ("Night city", 300 * MB, 1)]
        for index, (title, size, days_ago) in enumerate(sample):
            preview = root / f"{index}.jpg"
            write_jpeg(preview, (640, 360))
            entries.append({
                "ref": f"workshop:{index}", "id": str(index), "source": "workshop",
                "title": title, "type": "video", "preview": str(preview), "tags": ["nature"],
                "audio": False, "supported": True,
                "size": size, "downloaded": time.time() - days_ago * 86400,
            })
        self.request = FakeRequest(entries)
        self.picker = gtk_picker.GtkPicker(
            self.request, app_id=next_app_id())
        self.picker.app.register(None)
        self.picker._on_activate(self.picker.app)
        self.addCleanup(self._close)

    def _close(self) -> None:
        self.picker.window.destroy()

    def _cards(self) -> list:
        cards = []
        child = self.picker.flow.get_child_at_index(0)
        index = 0
        while child is not None:
            cards.append(child)
            index += 1
            child = self.picker.flow.get_child_at_index(index)
        return cards

    def _visible_titles(self) -> list[str]:
        return [c.entry["title"] for c in self._cards() if self.picker._filter_card(c)]

    def test_library_loads_cards_and_status(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.assertTrue(pump_until(lambda: "Обоев: 3" in self.picker.status.get_text()))

    def test_search_filters_visible_cards(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.picker.search.set_text("forest")
        self.assertTrue(pump_until(lambda: self._visible_titles() == ["Forest"]))

    def test_size_and_date_filters_narrow_the_grid_and_show_the_count(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.picker._size_buttons["large"].set_active(True)
        self.assertEqual(self._visible_titles(), ["Forest"])
        self.assertEqual(self.picker.filter_badge.get_text(), "1")
        self.assertTrue(self.picker.filter_badge.get_visible())
        self.assertIn("Показано: 1 из 3", self.picker.status.get_text())
        self.picker._date_buttons["week"].set_active(True)  # Forest was downloaded 100 days ago
        self.assertEqual(self._visible_titles(), [])
        self.assertEqual(self.picker.filter_badge.get_text(), "2")
        self.assertEqual(self.picker.status.get_text(), "Нет обоев под выбранные фильтры")

    def test_reset_clears_both_filters_and_hides_the_badge(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.picker._size_buttons["small"].set_active(True)
        self.picker._date_buttons["month"].set_active(True)
        self.assertEqual(self._visible_titles(), ["Rain"])
        self.picker.reset_filters()
        self.assertEqual(sorted(self._visible_titles()), ["Forest", "Night city", "Rain"])
        self.assertFalse(self.picker.filter_badge.get_visible())
        self.assertFalse(self.picker.filter_reset.get_sensitive())
        self.assertTrue(self.picker._size_buttons["any"].get_active())
        self.assertTrue(self.picker._date_buttons["any"].get_active())
        self.assertIn("Обоев: 3", self.picker.status.get_text())

    def test_sort_reorders_the_cards_without_touching_the_filter_badge(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.picker._sort_buttons["newest"].set_active(True)
        self.assertTrue(pump_until(lambda: [c.entry["title"] for c in self._cards()] == ["Night city", "Rain", "Forest"]))
        self.picker._sort_buttons["smallest"].set_active(True)
        self.assertTrue(pump_until(lambda: [c.entry["title"] for c in self._cards()] == ["Rain", "Night city", "Forest"]))
        self.assertFalse(self.picker.filter_badge.get_visible())
        self.assertFalse(self.picker.filter_reset.get_sensitive())

    def test_selecting_a_card_enables_apply_and_applies_it(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.assertFalse(self.picker.apply_button.get_sensitive())
        self.picker.flow.select_child(self._cards()[1])
        self.assertTrue(pump_until(lambda: self.picker.apply_button.get_sensitive()))
        self.picker.apply_selected()
        self.assertTrue(pump_until(lambda: bool(self.request.applied)))
        self.assertEqual(self.request.applied[0]["ref"], "workshop:1")
        self.assertEqual(self.request.applied[0]["display"], "all")
        self.assertTrue(pump_until(lambda: self.picker.status.get_text().startswith("Применено")))


if __name__ == "__main__":
    unittest.main()
