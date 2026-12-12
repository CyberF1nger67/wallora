"""Wallpaper grid on GTK 4: cards, search, selection, thumbnails."""

from __future__ import annotations
from .i18n import tr

from typing import Any
import os
import time

from . import theme
from .gtk_common import (
    CARD_W, GLib, Gdk, Gtk, Pango, THUMB_H, THUMB_POOL, cover_pixbuf, muted_label, run_background,
)
from .pickerlogic import TYPE_NAMES, filter_entries, matches_facets, sort_entries

SEARCH_DELAY_MS = 150


class GridMixin:
    # Sort order of the cards; set from the filter panel (see FilterMixin).
    _sort_key: str = "default"
    # id(entry) -> position in the chosen order; read by _sort_cards.
    _sort_ranks: dict[int, int] = {}

    """Methods that GtkPicker inherits (state is kept on the instance)."""

    def _build_grid(self) -> Gtk.Widget:
        self.flow = Gtk.FlowBox()
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_homogeneous(True)
        self.flow.set_hexpand(True)
        self.flow.set_min_children_per_line(1)
        self.flow.set_max_children_per_line(30)
        self.flow.set_column_spacing(theme.BUTTON_GAP * 2)
        self.flow.set_row_spacing(theme.BUTTON_GAP * 2)
        self.flow.set_margin_start(14)
        self.flow.set_margin_top(10)
        self.flow.set_margin_end(10)
        self.flow.set_margin_bottom(10)
        self.flow.set_filter_func(self._filter_card)
        self.flow.set_sort_func(self._sort_cards)
        self.flow.connect("selected-children-changed", self._on_selection_changed)

        # Viewport scrolls to focus by itself and moves the grid on mouse clicks.
        # We disable that, and for arrows/PageUp/PageDown we scroll to the card manually.
        viewport = Gtk.Viewport()
        viewport.set_scroll_to_focus(False)
        viewport.set_child(self.flow)
        self._scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._scroller.set_hexpand(True)
        self._scroller.set_vexpand(True)
        self._scroller.set_child(viewport)
        keys = Gtk.EventControllerKey()
        keys.connect("key-released", self._on_grid_key)
        self.flow.add_controller(keys)
        return self._scroller

    def _on_grid_key(self, _ctrl, keyval, _code, _state) -> None:
        if keyval in [getattr(Gdk, f"KEY_{name}") for name in self._NAV_KEYS]:
            GLib.idle_add(self._reveal_selected)

    def _reveal_selected(self) -> bool:
        """Minimum scroll so that the selected card is fully visible."""
        selected = self.flow.get_selected_children()
        if not selected:
            return False
        bounds = selected[0].compute_bounds(self.flow)
        if not bounds[0]:
            return False
        rect = bounds[1]
        adj = self._scroller.get_vadjustment()
        top, bottom = rect.get_y(), rect.get_y() + rect.get_height()
        if top < adj.get_value():
            adj.set_value(top - 10)
        elif bottom > adj.get_value() + adj.get_page_size():
            adj.set_value(bottom - adj.get_page_size() + 10)
        return False

    def _fill_grid(self) -> None:
        """Builds the cards once on load; search only hides them with a filter."""
        child = self.flow.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.flow.remove(child)
            child = following
        self._selected = None
        for entry in self._entries:
            self.flow.append(self._make_card(entry))
        self._update_sort_ranks()
        self.flow.invalidate_filter()
        self._set_selection_enabled(False)
        self._show_sidebar(None)

    def _make_card(self, entry: dict[str, Any]) -> Gtk.FlowBoxChild:
        child = Gtk.FlowBoxChild()
        child.set_halign(Gtk.Align.START)
        child.set_hexpand(False)
        child.add_css_class("card")
        child.entry = entry  # type: ignore[attr-defined]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_size_request(CARD_W, -1)
        box.set_halign(Gtk.Align.START)
        box.set_hexpand(False)

        overlay = Gtk.Overlay()
        picture = Gtk.Picture()
        picture.set_content_fit(Gtk.ContentFit.COVER)
        picture.set_can_shrink(True)
        picture.set_hexpand(False)
        picture.set_size_request(CARD_W - 4, THUMB_H - 4)
        picture.add_css_class("thumb")
        overlay.set_child(picture)
        type_name = tr(TYPE_NAMES.get(entry.get("type") or "", entry.get("type") or ""))
        if type_name:
            badge = Gtk.Label(label=type_name.upper())
            badge.add_css_class("card-badge")
            badge.set_halign(Gtk.Align.START)
            badge.set_valign(Gtk.Align.START)
            overlay.add_overlay(badge)
        box.append(overlay)

        title = Gtk.Label(label=entry.get("title") or tr("Без названия"), xalign=0)
        title.add_css_class("card-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(26)
        title.set_margin_top(10)
        box.append(title)

        meta_bits = [type_name or tr("обои")]
        if entry.get("audio"):
            meta_bits.append(tr("звук"))
        if not entry.get("supported"):
            meta_bits.append(tr("не поддерживается"))
        box.append(muted_label("  ·  ".join(meta_bits)))

        child.set_child(box)
        self._load_thumb(entry.get("preview"), (CARD_W - 4, THUMB_H - 4), picture)
        return child

    def _update_sort_ranks(self) -> None:
        ordered = sort_entries(self._entries, self._sort_key)
        self._sort_ranks = {id(entry): rank for rank, entry in enumerate(ordered)}
        self.flow.invalidate_sort()

    def _sort_cards(self, first: Gtk.FlowBoxChild, second: Gtk.FlowBoxChild) -> int:
        unknown = len(self._entries)
        a = self._sort_ranks.get(id(getattr(first, "entry", None)), unknown)
        b = self._sort_ranks.get(id(getattr(second, "entry", None)), unknown)
        return (a > b) - (a < b)

    def _filter_card(self, child: Gtk.FlowBoxChild) -> bool:
        entry = getattr(child, "entry", None)
        if entry is None:
            return True
        if not matches_facets(entry, self._date_key, self._size_key, time.time()):
            return False
        return bool(filter_entries([entry], self._query))

    def _on_search_changed(self, entry) -> None:
        if self._search_timer:
            GLib.source_remove(self._search_timer)
        self._search_timer = GLib.timeout_add(SEARCH_DELAY_MS, self._apply_search, entry.get_text())

    def _apply_search(self, text: str) -> bool:
        self._search_timer = 0
        self._query = text
        self.flow.invalidate_filter()
        return False

    def _load_thumb(self, path: str | None, size: tuple[int, int], picture) -> None:
        """Decodes the picture in the background and sets it on picture (cache by path and size)."""
        if not path or not os.path.isfile(path):
            return
        key = (path, size)
        cached = self._textures.get(key)
        if cached is not None:
            picture.set_paintable(cached)
            return

        def done(pixbuf, _error) -> None:
            if pixbuf is None:
                return  # broken file: the card stays without a picture
            texture = Gdk.Texture.new_for_pixbuf(pixbuf)
            self._textures[key] = texture
            picture.set_paintable(texture)

        run_background(lambda: cover_pixbuf(path, size), done, executor=THUMB_POOL)

    def _on_selection_changed(self, flow) -> None:
        selected = flow.get_selected_children()
        entry = getattr(selected[0], "entry", None) if len(selected) == 1 else None
        self._selected = entry
        self._show_sidebar(entry)
        self._set_selection_enabled(entry is not None)
        if entry is None:
            self._props_ref = None
            self._clear_props(tr("Выберите обои"))
        else:
            self._load_props(entry)

    def _set_selection_enabled(self, enabled: bool) -> None:
        self.apply_button.set_sensitive(enabled)
        self.save_props_button.set_sensitive(enabled)
        self.delete_button.set_sensitive(enabled)

    def _update_buttons(self) -> None:
        self._set_selection_enabled(self._selected is not None)

    def _visible_entries(self) -> list[dict[str, Any]]:
        """Wallpapers in the order shown in the grid (taking search into account)."""
        result = []
        child = self.flow.get_child_at_index(0)
        index = 0
        while child is not None:
            if self._filter_card(child):
                result.append(child.entry)
            index += 1
            child = self.flow.get_child_at_index(index)
        return result

    def _select_entry(self, entry: dict[str, Any]) -> None:
        """Selects in the grid the card with the same ref as entry."""
        ref = entry.get("ref") or entry.get("id")
        child = self.flow.get_child_at_index(0)
        index = 0
        while child is not None:
            other = getattr(child, "entry", None)
            if other is not None and (other.get("ref") or other.get("id")) == ref:
                self.flow.select_child(child)
                return
            index += 1
            child = self.flow.get_child_at_index(index)
