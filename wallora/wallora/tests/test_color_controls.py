"""Colour controls in the GTK forms: sliders for the numeric adjustments, toggle buttons for the scheme.

Values stay what the rest of the program expects: integers for the sliders and option codes
for the scheme. The pure checks run everywhere; the widget checks need GTK 4 and a display
and are skipped without them, like the other GTK tests.
"""

from __future__ import annotations

import os
import unittest

from wallora import gtk_common, gtk_forms
from wallora.options import OPTIONS

HAVE_GTK = gtk_common.available()
HAVE_DISPLAY = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
SLIDERS = ("color_temperature", "brightness", "contrast", "saturation")


class ColorControlRegistryTest(unittest.TestCase):
    def test_slider_keys_are_the_symmetric_colour_ranges(self):
        self.assertEqual(gtk_forms.SLIDER_KEYS, frozenset(SLIDERS))
        for key in SLIDERS:
            self.assertEqual((OPTIONS[key].lo, OPTIONS[key].hi), (-100, 100), key)

    def test_scheme_is_the_button_choice(self):
        self.assertEqual(gtk_forms.CHOICE_BUTTON_KEYS, frozenset({"color_scheme"}))
        self.assertEqual(OPTIONS["color_scheme"].kind, "choice")

    def test_caption_shows_sign_and_neutral_zero(self):
        self.assertEqual(gtk_forms._signed(None, 0.0), "0")
        self.assertEqual(gtk_forms._signed(None, 0.4), "0")
        self.assertEqual(gtk_forms._signed(None, 12.4), "+12")
        self.assertEqual(gtk_forms._signed(None, -35.0), "-35")
        self.assertEqual(gtk_forms._signed(None, -100.0), "-100")


@unittest.skipUnless(HAVE_GTK and HAVE_DISPLAY, "needs GTK 4 and a display")
class ColorControlWidgetTest(unittest.TestCase):
    def _int_form(self, key, value, stacked=False):
        from wallora.gtk_common import Gtk
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        form = gtk_forms.GtkFieldForm(stacked=stacked)
        form.add(box, key, OPTIONS[key].label, "int", (OPTIONS[key].lo, OPTIONS[key].hi), value)
        return form

    def _choice_form(self, key, value, stacked=False):
        from wallora.gtk_common import Gtk
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        form = gtk_forms.GtkFieldForm(stacked=stacked)
        form.add(box, key, OPTIONS[key].label, "choice", list(OPTIONS[key].choice_labels), value)
        return form

    def test_colour_field_is_a_scale_and_round_trips_as_int(self):
        from wallora.gtk_common import Gtk
        for key in SLIDERS:
            for stacked in (True, False):
                form = self._int_form(key, -37, stacked)
                self.assertIsInstance(form._fields[0][2], Gtk.Scale, key)
                self.assertEqual(form.values()[key], -37)

    def test_set_value_moves_the_slider(self):
        form = self._int_form("brightness", 0)
        form.set_value("brightness", 64)
        self.assertEqual(form.values()["brightness"], 64)
        form.set_value("brightness", -100)
        self.assertEqual(form.values()["brightness"], -100)

    def test_non_colour_int_keeps_its_entry(self):
        from wallora.gtk_common import Gtk
        form = self._int_form("volume", 50)
        self.assertNotIsInstance(form._fields[0][2], Gtk.Scale)
        self.assertEqual(form.values()["volume"], 50)

    def test_scheme_is_a_grid_of_one_pressed_toggle_per_option(self):
        from wallora.gtk_common import Gtk
        form = self._choice_form("color_scheme", "sepia")
        grid = form._fields[0][2]
        self.assertIsInstance(grid, Gtk.Grid)
        buttons = list(gtk_forms._buttons(grid))
        self.assertEqual(len(buttons), len(OPTIONS["color_scheme"].choices))
        self.assertTrue(all(isinstance(b, Gtk.ToggleButton) for b in buttons))
        self.assertEqual(sum(b.get_active() for b in buttons), 1)
        self.assertEqual(form.values()["color_scheme"], "sepia")

    def test_pressing_another_scheme_releases_the_previous_one(self):
        form = self._choice_form("color_scheme", "default")
        form.set_value("color_scheme", "invert")
        self.assertEqual(form.values()["color_scheme"], "invert")
        grid = form._fields[0][2]
        self.assertEqual(sum(b.get_active() for b in gtk_forms._buttons(grid)), 1)


if __name__ == "__main__":
    unittest.main()
