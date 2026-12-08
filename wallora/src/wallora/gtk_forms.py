"""Form fields for GTK 4: wallpaper properties and global settings.

Value logic lives in pickerlogic (field_text / parse_field), so
numbers, bools, choices and text are read and written the same way in all windows.
Two layouts: stacked (label above the control, properties panel) and
inline (label on the left, control on the right, separator below the row, settings).
"""

from __future__ import annotations

from typing import Any

from . import theme
from .gtk_common import Gtk, Pango, dropdown_from_strings, hairline
from .i18n import tr
from .pickerlogic import field_text, parse_field

CONTROL_W = {"int": 110, "float": 110, "choice": 240, "text": 240}
INLINE_CONTROL_W = {"int": 110, "float": 110, "choice": 220, "text": 220}


class GtkFieldForm:
    """A set of fields; can collect the values back into a dict."""

    def __init__(self, stacked: bool) -> None:
        self.stacked = stacked
        self._fields: list[tuple[str, str, Any, Any, Any]] = []  # key, kind, widget, extra, getter

    def add(self, box: Gtk.Box, key: str, label: str, kind: str, extra: Any, value: Any) -> None:
        """Adds a field to box. For kind == info call add_info."""
        # Labels come from options.py in Russian: they are translated once, here,
        # so that selection, reading and parsing of the value all see the same strings.
        label = tr(label)
        if kind == "choice":
            extra = [(code, tr(text)) for code, text in extra]
        widget = _control(kind, extra, value, stacked=self.stacked)
        getter = _getter(kind, extra, widget)
        if self.stacked:
            caption = Gtk.Label(label=label, xalign=0)
            caption.set_wrap(True)
            caption.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            caption.set_max_width_chars(34)
            caption.add_css_class("muted" if kind != "bool" else "heading")
            caption.set_margin_top(10)
            caption.set_margin_bottom(4)
            box.append(caption)
            if kind == "bool":
                widget.set_halign(Gtk.Align.START)
                widget.set_margin_bottom(8)
            box.append(widget)
        else:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            row.set_margin_top(12)
            row.set_margin_bottom(12)
            caption = Gtk.Label(label=label, xalign=0)
            caption.set_wrap(True)
            caption.set_hexpand(True)
            caption.set_max_width_chars(44)
            row.append(caption)
            widget.set_valign(Gtk.Align.CENTER)
            row.append(widget)
            box.append(row)
            box.append(hairline())
        self._fields.append((key, kind, widget, extra, getter))

    def add_info(self, box: Gtk.Box, text: str) -> None:
        label = Gtk.Label(label=text, xalign=0)
        label.set_wrap(True)
        # Wrap by characters: a line without spaces (a link, code) also wraps
        # and does not push the panel apart.
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_max_width_chars(34)
        label.add_css_class("muted")
        label.set_margin_top(10)
        label.set_margin_bottom(2)
        box.append(label)

    def set_value(self, key: str, value: Any) -> None:
        """Changes a field's value programmatically (e.g. when a mode is selected)."""
        for field_key, kind, widget, extra, _getter_fn in self._fields:
            if field_key != key:
                continue
            if kind == "bool":
                widget.set_active(bool(value))
            elif kind == "choice":
                labels = [label for _code, label in extra]
                text = field_text(kind, extra, value)
                if text in labels:
                    widget.set_selected(labels.index(text))
            else:
                widget.set_text(field_text(kind, extra, value))
            return

    def values(self) -> dict[str, Any]:
        """Values of all fields; ValueError if a number was entered incorrectly."""
        result: dict[str, Any] = {}
        for key, kind, _widget, extra, getter in self._fields:
            result[key] = parse_field(kind, extra, getter())
        return result


def _control(kind: str, extra: Any, value: Any, stacked: bool):
    if kind == "bool":
        switch = Gtk.Switch()
        switch.set_active(bool(value))
        switch.set_valign(Gtk.Align.CENTER)  # otherwise it stretches across the whole row
        return switch
    if kind == "choice":
        pairs = list(extra)
        labels = [label for _code, label in pairs]
        # The button shows the label with an ellipsis (otherwise its minimum width equals
        # the longest label and the panel overflows the edge); the list itself is complete.
        dropdown = dropdown_from_strings(labels)
        dropdown.set_size_request(CONTROL_W["choice"] if stacked else INLINE_CONTROL_W["choice"],
                                  theme.CONTROL_H)
        text = field_text(kind, extra, value)
        if text in labels:
            dropdown.set_selected(labels.index(text))
        return dropdown
    entry = Gtk.Entry()
    entry.set_text(field_text(kind, extra, value))
    width = (CONTROL_W if stacked else INLINE_CONTROL_W).get(kind, 240)
    entry.set_size_request(width, theme.CONTROL_H)
    return entry


def _getter(kind: str, extra: Any, widget):
    if kind == "bool":
        return widget.get_active
    if kind == "choice":
        labels = [label for _code, label in extra]
        return lambda: labels[widget.get_selected()] if widget.get_selected() < len(labels) else ""
    return lambda: widget.get_text()
