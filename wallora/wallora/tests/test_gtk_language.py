"""Changing the interface language rebuilds the picker windows in the same process.

These tests need PyGObject with GTK 4 (the gui group of scripts/test.sh).
"""

from __future__ import annotations

import unittest
from unittest import mock

from wallora import gtk_picker

HAVE_GTK = gtk_picker.available()


@unittest.skipUnless(HAVE_GTK, "needs PyGObject with GTK 4")
class LanguageRebuildTests(unittest.TestCase):
    def _picker(self):
        picker = gtk_picker.GtkPicker.__new__(gtk_picker.GtkPicker)
        old = mock.Mock(name="old_window")
        picker.window = old
        picker.app = mock.Mock(name="app")
        picker._settings_window = None
        picker._preview = None
        picker._store_view = None
        picker._store_visible = False
        picker._query = "search text"
        picker._selected = object()
        picker._on_close = mock.Mock()
        picker.reload = mock.Mock()
        picker.open_global_settings = mock.Mock()
        return picker, old

    def test_language_change_is_deferred_to_the_main_loop(self):
        picker, _old = self._picker()
        with mock.patch.object(gtk_picker, "GLib") as glib:
            picker._on_language_changed("en")
        glib.idle_add.assert_called_once_with(picker._rebuild_in_language)

    def test_new_window_is_shown_before_the_old_one_is_destroyed(self):
        picker, old = self._picker()
        new = mock.Mock(name="new_window")
        order: list[str] = []
        old.destroy.side_effect = lambda: order.append("destroy old")
        new.present.side_effect = lambda: order.append("present new")
        picker._create_window = mock.Mock(side_effect=lambda app: (order.append("create new"), new)[1])
        self.assertFalse(picker._rebuild_in_language())
        self.assertEqual(order, ["create new", "present new", "destroy old"])
        self.assertIs(picker.window, new)
        self.assertEqual(picker._query, "")
        picker.reload.assert_called_once()

    def test_open_settings_are_reopened_in_the_new_language(self):
        picker, _old = self._picker()
        settings = mock.Mock()
        settings.window.get_visible.return_value = True
        picker._settings_window = settings
        picker._create_window = mock.Mock(return_value=mock.Mock())
        picker._rebuild_in_language()
        settings.window.destroy.assert_called_once()
        picker.open_global_settings.assert_called_once()
        self.assertIsNone(picker._settings_window)


if __name__ == "__main__":
    unittest.main()
