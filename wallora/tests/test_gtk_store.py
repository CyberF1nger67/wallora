"""GTK 4 Workshop store: empty states, cards, equal chips, paging and downloads.

Network and Steam are replaced: Steam requests, the installed list and opening Workshop.
GTK 4 and a display are required (X11 or Wayland); without them the tests are skipped.
"""

from __future__ import annotations

import os
import time
import unittest
from unittest import mock

from wallora import gtk_common, gtk_store, theme
from wallora import workshop_store as store

HAVE_GTK = gtk_common.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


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


def fake_items(count: int) -> list[dict]:
    return [
        {"id": str(1000 + i), "title": f"Wallpaper {i}", "subscriptions": 10 * i,
         "tags": ["Nature", "Space"], "preview": None, "type": "video"}
        for i in range(count)
    ]


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class StoreViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.statuses: list[str] = []
        self.installed_calls = 0
        self.patches = [
            mock.patch.object(store, "api_key", return_value="0" * 32),
            mock.patch.object(store, "fetch_page", side_effect=self._fetch),
            mock.patch.object(store, "fetch_preview", return_value=None),
            mock.patch.object(store, "installed_item_ids", return_value=set()),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.pages: dict[int, list[dict]] = {1: fake_items(gtk_store.PAGE_SIZE)}
        self.window = gtk_common.Gtk.Window()
        self.view = gtk_store.StoreView(self.statuses.append, self._on_installed)
        self.window.set_child(self.view.root)
        self.window.present()
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.view.discard)

    def _fetch(self, key, search, sort, page, **filters):
        self.last_filters = filters
        return self.pages.get(page, [])

    def _on_installed(self) -> None:
        self.installed_calls += 1

    def _cards(self) -> list:
        return list(self.view._cards.values())

    def test_without_key_shows_empty_state_with_settings_hint(self) -> None:
        with mock.patch.object(store, "api_key", return_value=None):
            self.view.reload()
            self.assertTrue(pump_until(lambda: self.view.stack.get_visible_child_name() == "empty"))
        self.assertIn("Нужен ключ", self.view.empty_title.get_text())
        self.assertFalse(self.view.next_button.get_sensitive())

    def test_results_render_cards_with_download_buttons(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == gtk_store.PAGE_SIZE))
        self.assertEqual(self.view.stack.get_visible_child_name(), "items")
        self.assertTrue(all(card.button.get_label() == "Скачать" for card in self._cards()))
        self.assertTrue(pump_until(lambda: self.view.next_button.get_sensitive()))
        self.assertFalse(self.view.prev_button.get_sensitive())

    def test_last_page_disables_next(self) -> None:
        self.pages[1] = fake_items(3)
        self.view.reload()
        self.assertTrue(pump_until(lambda: len(self._cards()) == 3))
        self.assertFalse(self.view.next_button.get_sensitive())

    def test_typed_page_number_jumps_to_that_page(self) -> None:
        self.pages[5] = fake_items(4)
        self.assertTrue(pump_until(lambda: len(self._cards()) == gtk_store.PAGE_SIZE))
        self.view.page_entry.set_text("5")
        self.view.page_entry.emit("activate")
        self.assertTrue(pump_until(lambda: len(self._cards()) == 4))
        self.assertEqual(self.view._page, 5)
        self.assertEqual(self.view.page_entry.get_text(), "5")
        self.assertTrue(self.view.prev_button.get_sensitive())

    def test_invalid_page_number_restores_current_page(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) == gtk_store.PAGE_SIZE))
        for text in ("abc", "0", "-3", "1"):
            self.view.page_entry.set_text(text)
            self.view.page_entry.emit("activate")
            self.assertEqual(self.view._page, 1)
            self.assertEqual(self.view.page_entry.get_text(), "1")

    def test_pager_arrows_and_field_share_size(self) -> None:
        sizes = {self.view.prev_button.get_size_request(), self.view.next_button.get_size_request()}
        self.assertEqual(sizes, {(theme.CONTROL_H, theme.CONTROL_H)})
        self.assertEqual(self.view.page_entry.get_size_request()[1], theme.CONTROL_H)

    def test_pager_is_centred_with_key_button_at_end(self) -> None:
        self.assertIsInstance(self.view.root.get_last_child(), gtk_common.Gtk.CenterBox)

    def test_chip_groups_share_width_and_control_height(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) > 0))
        type_buttons = [b for _k, b in self.view._type_buttons]
        widths = {b.get_size_request()[0] for b in type_buttons}
        heights = {b.get_size_request()[1] for b in type_buttons}
        self.assertEqual(len(widths), 1)
        self.assertEqual(heights, {theme.CONTROL_H})
        genre_buttons = list(self.view._genre_buttons.values())
        self.assertEqual(len({b.get_size_request()[0] for b in genre_buttons}), 1)
        self.assertEqual({b.get_size_request()[1] for b in genre_buttons}, {theme.CONTROL_H})

    def test_type_chip_is_sent_as_filter(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) > 0))
        scene = next(b for k, b in self.view._type_buttons if k == "scene")
        scene.set_active(True)
        self.assertTrue(pump_until(lambda: getattr(self, "last_filters", {}).get("type_tag") == "Scene"))

    def test_genre_and_mature_filters_are_sent(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) > 0))
        self.view._genre_buttons["Nature"].set_active(True)
        self.view.mature.set_active(True)
        self.assertTrue(pump_until(
            lambda: self.last_filters.get("genres") == ["Nature"] and self.last_filters.get("exclude_mature")
        ))

    def test_reset_clears_filters_with_one_reload(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) > 0))
        self.view._genre_buttons["Nature"].set_active(True)
        self.assertTrue(pump_until(lambda: self.last_filters.get("genres") == ["Nature"]))
        self.view._reset_filters()
        self.assertTrue(pump_until(lambda: self.last_filters.get("genres") == []))
        self.assertIsNone(self.last_filters.get("type_tag"))

    def test_download_marks_card_pending_then_installed(self) -> None:
        self.assertTrue(pump_until(lambda: len(self._cards()) > 0))
        first = self._cards()[0]
        mock.patch.object(gtk_store, "INSTALL_CHECK_SECONDS", 1).start()
        self.addCleanup(mock.patch.stopall)
        with mock.patch("wallora.workshop.open_workshop_item", return_value=(True, "Открываю Steam")):
            first.button.emit("clicked")
            self.assertTrue(pump_until(lambda: first.pending))
        self.assertIn("Открываю Steam", self.statuses)
        self.assertEqual(first.status.get_text(), "Скачивается в Steam…")
        with mock.patch.object(store, "installed_item_ids", return_value={first.item["id"]}):
            self.assertTrue(pump_until(lambda: first.installed, timeout=8))
        self.assertEqual(first.button.get_label(), "В библиотеке")
        self.assertFalse(first.button.get_sensitive())
        self.assertEqual(self.installed_calls, 1)


if __name__ == "__main__":
    unittest.main()
