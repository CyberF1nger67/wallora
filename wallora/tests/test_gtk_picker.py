"""GTK 4 picker: thumbnails, theme and the main window behaviour.

Window tests need GTK 4 and a display (X11 or Wayland); without them they are skipped.
"""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from wallora import gtk_picker, theme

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
        for index, title in enumerate(["Rain", "Forest", "Night city"]):
            preview = root / f"{index}.jpg"
            write_jpeg(preview, (640, 360))
            entries.append({
                "ref": f"workshop:{index}", "id": str(index), "source": "workshop",
                "title": title, "type": "video", "preview": str(preview), "tags": ["nature"],
                "audio": False, "supported": True,
            })
        self.request = FakeRequest(entries)
        self.picker = gtk_picker.GtkPicker(self.request)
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
