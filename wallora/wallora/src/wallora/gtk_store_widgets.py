"""Widgets of the Workshop store: card state, filter chips and small layout helpers."""

from __future__ import annotations

from typing import Any

from .gtk_common import FILTER_W, Gtk, Pango, hairline
from .i18n import tr

PAGE_SIZE = 24
INSTALL_CHECK_SECONDS = 10
CHIP_COLUMN_W = (FILTER_W - 44) // 2  # two chips in a row inside the filter column
# The status row always takes this space, even when empty: otherwise the card changes height
# when "Downloading..." appears, and the Download button moves down.
STATUS_H = 18
# Pager sizes are fixed, not measured: equal_controls() measures before the theme CSS is
# applied, so the arrows and the field could come out with different sizes.
PAGER_ENTRY_W = 76



class StoreCard:
    """Widgets of one Workshop card and its state."""

    def __init__(self, item: dict[str, Any], box, picture, status, button) -> None:
        self.item = item
        self.box = box
        self.picture = picture
        self.status = status
        self.button = button
        self.installed = False
        self.pending = False

    def refresh(self) -> None:
        if self.installed:
            text, css = tr("✓ Уже в библиотеке"), "good"
        elif self.pending:
            text, css = tr("Скачивается в Steam…"), "accent"
        else:
            text, css = "", "muted"
        self.status.set_text(text)
        for name in ("good", "accent", "muted"):
            self.status.remove_css_class(name)
        self.status.add_css_class(css)
        self.button.set_label(tr("В библиотеке") if self.installed else tr("Скачать"))
        self.button.set_sensitive(not self.installed)


def make_label(text: str, css: str | None = None) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0)
    if css:
        label.add_css_class(css)
    return label


def make_section(title: str) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    box.set_margin_top(14)
    box.set_margin_bottom(7)
    box.append(hairline())
    label = Gtk.Label(label=title.upper(), xalign=0)
    label.add_css_class("section")
    label.set_margin_top(8)
    box.append(label)
    return box


def make_grid() -> Gtk.Grid:
    grid = Gtk.Grid()
    grid.set_row_spacing(6)
    grid.set_column_spacing(6)
    grid.set_column_homogeneous(True)
    return grid


def make_chip(text: str) -> Gtk.ToggleButton:
    button = Gtk.ToggleButton(label=text)
    button.add_css_class("chip")
    label = button.get_child()
    if isinstance(label, Gtk.Label):  # without this, the label keeps the button from becoming narrower
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(1)
    button.set_tooltip_text(text)
    return button


def hairline_vertical() -> Gtk.Widget:
    line = Gtk.Box()
    line.add_css_class("hairline")
    line.set_size_request(1, -1)
    return line
