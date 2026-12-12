"""GTK dropdowns: the selected item's text on the button is not colored by the theme."""

import unittest

HAVE_GTK = False
try:
    from wallora import gtk_common
    HAVE_GTK = gtk_common.available()
except Exception:  # pragma: no cover
    gtk_common = None


@unittest.skipUnless(HAVE_GTK, "needs PyGObject with GTK 4")
class DropdownStyleTests(unittest.TestCase):
    def test_css_makes_button_row_transparent_in_every_state(self) -> None:
        css = gtk_common.css_text()
        self.assertIn("dropdown > button row", css)
        for state in (":hover", ":selected", ":active", ":focus"):
            self.assertIn(f"dropdown > button row{state}", css)

    def test_closed_dropdown_label_is_not_selectable(self) -> None:
        from gi.repository import Gtk

        dropdown = gtk_common.dropdown_from_strings(["Свой", "Производительность"])
        labels = []
        stack = [dropdown]
        while stack:
            widget = stack.pop()
            if isinstance(widget, Gtk.Label):
                labels.append(widget)
            child = widget.get_first_child()
            while child is not None:
                stack.append(child)
                child = child.get_next_sibling()
        self.assertTrue(labels)
        self.assertTrue(all(not label.get_selectable() for label in labels))


if __name__ == "__main__":
    unittest.main()
