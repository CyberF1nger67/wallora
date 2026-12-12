"""Download-date and size filters of the library, on GTK 4.

The button sits in the toolbar and shows how many filters are on. A click opens a
popover with two groups of chips: download date and size. The choice is kept on the
GtkPicker instance (self._date_key, self._size_key), so it survives a rebuild of the
window for a language change. The rules themselves are in pickerlogic.py.
"""

from __future__ import annotations
from .i18n import tr

from . import theme
from .gtk_common import Gdk, Gsk, Gtk, make_button, muted_label
from .gtk_store_widgets import make_chip, make_grid, make_label, make_section
from .pickerlogic import (
    SORT_KEYS, sort_label,
    DATE_FILTERS, SIZE_FILTERS, date_filter_label, facets_active, size_filter_label,
)

PANEL_W = 292
CHIP_W = (PANEL_W - 16 - theme.BUTTON_GAP + 2) // 2  # two chips per row inside the panel
FUNNEL_POINTS = ((2.0, 3.0), (14.0, 3.0), (9.6, 8.6), (9.6, 13.2), (6.4, 11.4), (6.4, 8.6))


class FunnelIcon(Gtk.Widget):
    """A 16 px funnel outline drawn with GSK: no icon theme or cairo needed, the colour is ours."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(16, 16)
        self._rgba = Gdk.RGBA()
        self.set_color(theme.TEXT)

    def set_color(self, colour: str) -> None:
        self._rgba.parse(colour)
        self.queue_draw()

    def do_snapshot(self, snapshot) -> None:
        builder = Gsk.PathBuilder.new()
        builder.move_to(*FUNNEL_POINTS[0])
        for x, y in FUNNEL_POINTS[1:]:
            builder.line_to(x, y)
        builder.close()
        stroke = Gsk.Stroke.new(1.6)
        stroke.set_line_join(Gsk.LineJoin.ROUND)
        snapshot.append_stroke(builder.to_path(), stroke, self._rgba)


class FilterMixin:
    """Methods that GtkPicker inherits. Expects self._entries, self._query and self.flow."""

    def _build_filter_button(self) -> Gtk.Widget:
        # A square icon button like the refresh button, with a badge in its corner
        # that shows how many filters are on.
        self.filter_menu = Gtk.MenuButton()
        self.filter_menu.add_css_class("filter")
        self.filter_menu.set_tooltip_text(tr("Фильтры и сортировка"))
        self.filter_menu.set_size_request(theme.CONTROL_H, theme.CONTROL_H)

        self.filter_icon = FunnelIcon()
        self.filter_icon.set_halign(Gtk.Align.CENTER)
        self.filter_icon.set_valign(Gtk.Align.CENTER)
        self.filter_badge = Gtk.Label(label="")
        self.filter_badge.add_css_class("filter-badge")
        self.filter_badge.set_halign(Gtk.Align.END)
        self.filter_badge.set_valign(Gtk.Align.END)
        overlay = Gtk.Overlay()
        overlay.set_child(self.filter_icon)
        overlay.add_overlay(self.filter_badge)
        self.filter_menu.set_child(overlay)

        self.filter_menu.set_popover(self._build_filter_popover())
        return self.filter_menu

    def _build_filter_popover(self) -> Gtk.Popover:
        popover = Gtk.Popover()
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.set_size_request(PANEL_W, -1)
        panel.set_margin_start(8)
        panel.set_margin_end(8)
        panel.set_margin_top(4)
        panel.set_margin_bottom(6)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        header.append(make_label(tr("Фильтры"), "heading"))
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        header.append(spacer)
        self.filter_reset = make_button(tr("Сбросить фильтры"), variant="ghost")
        self.filter_reset.connect("clicked", lambda _b: self.reset_filters())
        header.append(self.filter_reset)
        panel.append(header)

        panel.append(make_section(tr("Дата скачивания")))
        self._date_buttons = self._chip_group(panel, "date", DATE_FILTERS, self._date_key, date_filter_label)
        panel.append(make_section(tr("Вес")))
        self._size_buttons = self._chip_group(panel, "size", SIZE_FILTERS, self._size_key, size_filter_label)
        panel.append(make_section(tr("Сортировка")))
        self._sort_buttons = self._chip_group(panel, "sort", SORT_KEYS, self._sort_key, sort_label)

        self.filter_count = muted_label("")
        self.filter_count.set_margin_top(12)
        panel.append(self.filter_count)

        popover.set_child(panel)
        return popover

    def _chip_group(self, panel: Gtk.Box, group: str, keys, current: str, label_of) -> dict[str, Gtk.ToggleButton]:
        """Two columns of chips that work like radio buttons: one of them is always on."""
        grid = make_grid()
        buttons: dict[str, Gtk.ToggleButton] = {}
        first = None
        for index, key in enumerate(keys):
            button = make_chip(label_of(key))
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.set_active(key == current)
            button.set_size_request(CHIP_W, theme.CONTROL_H)
            # Connected after set_active: building the panel must not fire the handler.
            button.connect("toggled", self._on_chip_toggled, group, key)
            grid.attach(button, index % 2, index // 2, 1, 1)
            buttons[key] = button
        panel.append(grid)
        return buttons

    def _on_chip_toggled(self, button: Gtk.ToggleButton, group: str, key: str) -> None:
        if not button.get_active():
            return  # the chip that was switched off; the newly chosen one reports the change
        if group == "sort":
            # Sorting is not a filter: it does not change the badge or the reset button.
            self._sort_key = key
            self._update_sort_ranks()
            return
        if group == "date":
            self._date_key = key
        else:
            self._size_key = key
        self._apply_filters()

    def reset_filters(self) -> None:
        self._date_key = "any"
        self._size_key = "any"
        for buttons, key in ((self._date_buttons, "any"), (self._size_buttons, "any")):
            buttons[key].set_active(True)
        self._apply_filters()

    def _apply_filters(self) -> None:
        self.flow.invalidate_filter()
        self._update_filter_ui()
        self._set_status(self._library_summary())

    def _update_filter_ui(self) -> None:
        """Badge with the count of filters on, reset button state and the 'shown of total' line."""
        active = int(self._date_key != "any") + int(self._size_key != "any")
        self.filter_badge.set_text(str(active))
        self.filter_badge.set_visible(active > 0)
        if active:
            self.filter_menu.add_css_class("active")
            self.filter_icon.set_color(theme.ACCENT)
        else:
            self.filter_menu.remove_css_class("active")
            self.filter_icon.set_color(theme.TEXT)
        self.filter_reset.set_sensitive(active > 0)
        shown = len(self._visible_entries())
        self.filter_count.set_text(f"{tr('Показано: ')}{shown}{tr(' из ')}{len(self._entries)}")

    def _library_summary(self) -> str:
        """Status line: the total, or the shown/total count while a filter is on."""
        total = len(self._entries)
        if not facets_active(self._date_key, self._size_key):
            return f"{tr('Обоев: ')}{total}{self._missing_note}"
        shown = len(self._visible_entries())
        if shown == 0:
            return tr("Нет обоев под выбранные фильтры")
        return f"{tr('Показано: ')}{shown}{tr(' из ')}{total}{self._missing_note}"
