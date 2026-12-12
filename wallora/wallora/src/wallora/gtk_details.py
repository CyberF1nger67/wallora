"""Wallpaper properties panel on GTK 4: description, property fields, saving."""

from __future__ import annotations
from .i18n import tr

from typing import Any

from . import theme
from .gtk_common import (
    Gtk, PREVIEW_H, PREVIEW_W, Pango, SIDEBAR_W, clipped, hairline, make_button, muted_label,
    run_background,
    run_background_checked,
)
from .gtk_forms import GtkFieldForm
from .pickerlogic import TYPE_NAMES, plain_text, property_field


class DetailsMixin:
    """Methods that GtkPicker inherits (state is kept on the instance)."""

    def _build_sidebar(self) -> Gtk.Widget:
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        side.add_css_class("sidebar")
        side.set_size_request(SIDEBAR_W, -1)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.set_margin_start(22)
        panel.set_margin_end(22)
        panel.set_margin_top(20)
        panel.set_margin_bottom(20)
        side.append(panel)
        panel.set_hexpand(False)

        self.preview = Gtk.Picture()
        self.preview.set_content_fit(Gtk.ContentFit.COVER)
        self.preview.set_size_request(PREVIEW_W, PREVIEW_H)
        self.preview.add_css_class("thumb")
        click = Gtk.GestureClick()
        click.connect("released", lambda _g, _n, _x, _y: self.open_preview())
        self.preview.add_controller(click)
        panel.append(clipped(self.preview, PREVIEW_W, PREVIEW_H))

        # The title wraps to at most two lines and is cut with an ellipsis.
        # max_width_chars sets the natural width, so a long title does not
        # push the panel apart (in newer GTK, without it wrapping measures the whole line).
        self.title = Gtk.Label(label=tr("Ничего не выбрано"), xalign=0)
        self.title.add_css_class("brand")
        self.title.set_wrap(True)
        self.title.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.title.set_lines(2)
        self.title.set_max_width_chars(24)
        self.title.set_margin_top(16)
        panel.append(self.title)

        self.meta = muted_label(tr("Выберите обои из библиотеки"), wrap=True)
        self.meta.set_ellipsize(Pango.EllipsizeMode.END)
        self.meta.set_lines(2)
        self.meta.set_max_width_chars(34)
        self.meta.set_margin_top(3)
        panel.append(self.meta)

        self.tags = muted_label("", wrap=True)
        self.tags.add_css_class("faint")
        self.tags.set_ellipsize(Pango.EllipsizeMode.END)
        self.tags.set_lines(2)
        self.tags.set_max_width_chars(34)
        self.tags.set_margin_top(6)
        panel.append(self.tags)

        buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=theme.BUTTON_GAP)
        buttons.set_margin_top(16)
        self.apply_button = make_button(tr("Применить"), "primary")
        self.apply_button.connect("clicked", lambda _b: self.apply_selected())
        buttons.append(self.apply_button)
        self.save_props_button = make_button(tr("Сохранить свойства"))
        self.save_props_button.connect("clicked", lambda _b: self.save_props())
        buttons.append(self.save_props_button)
        self.delete_button = make_button(tr("Удалить обои"), "danger")
        self.delete_button.connect("clicked", lambda _b: self.delete_selected())
        buttons.append(self.delete_button)
        panel.append(buttons)

        props_head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        props_head.set_margin_top(18)
        props_head.append(hairline())
        section = Gtk.Label(label=tr("СВОЙСТВА"), xalign=0)
        section.add_css_class("section")
        section.set_margin_top(8)
        props_head.append(section)
        panel.append(props_head)

        self._props_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._props_box.set_margin_end(6)
        props_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        props_scroll.set_vexpand(True)
        props_scroll.set_child(self._props_box)
        panel.append(props_scroll)

        self._props_ref: str | None = None
        self._props_form: GtkFieldForm | None = None
        self._clear_props(tr("Выберите обои"))
        self._set_selection_enabled(False)

        # A scrolled window with EXTERNAL horizontal policy does not adapt to the width
        # of its content: a long title or property field does not stretch the sidebar,
        # so the grid on the left is not rebuilt when another wallpaper is selected.
        # Vertically (NEVER) the child gets the full height; vexpand of the properties works.
        # Horizontal scrolling is off and the width is set explicitly: the minimum width
        # of the window does not depend on the content. Anything wider than the panel (a long line
        # in the description, a value field) is clipped instead of widening the window.
        wrapper = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                     vscrollbar_policy=Gtk.PolicyType.NEVER)
        wrapper.set_propagate_natural_width(False)
        wrapper.set_min_content_width(SIDEBAR_W)
        wrapper.set_hexpand(False)
        wrapper.set_size_request(SIDEBAR_W, -1)
        wrapper.set_child(side)
        side.set_size_request(-1, -1)
        return wrapper

    def _clear_props(self, text: str | None) -> None:
        self._props_form = None
        child = self._props_box.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self._props_box.remove(child)
            child = following
        if text:
            label = muted_label(text, wrap=True)
            label.set_margin_top(4)
            self._props_box.append(label)

    def _load_props(self, entry: dict[str, Any]) -> None:
        ref = entry.get("ref") or entry.get("id")
        self._props_ref = ref
        self._clear_props(tr("Загрузка свойств…"))

        def work():
            return self._request("wallpaper-settings", ref=ref)

        def done(info, error) -> None:
            if ref != self._props_ref:
                return  # the user has already selected other wallpapers
            if error is not None or info is None:
                self._clear_props(tr("Не удалось загрузить свойства."))
                return
            self._build_props(info)

        run_background(work, done)

    def _build_props(self, info: dict[str, Any]) -> None:
        properties = info.get("properties") or {}
        stored = (info.get("settings") or {}).get("properties") or {}
        self._clear_props(None)
        if not properties:
            self._clear_props(tr("У этих обоев нет настраиваемых свойств."))
            return
        form = GtkFieldForm(stacked=True)
        for key, item in properties.items():
            item = item if isinstance(item, dict) else {"value": item}
            kind, extra = property_field(item)
            label = plain_text(str(item.get("text") or key)) or key
            if kind == "info":
                form.add_info(self._props_box, label)
                continue
            value = stored.get(key, item.get("value"))
            form.add(self._props_box, key, label, kind, extra, value)
        self._props_form = form

    def save_props(self) -> None:
        if self._selected is None or self._props_form is None or self._props_ref is None:
            return
        ref = self._props_ref
        try:
            props = self._props_form.values()
        except ValueError as exc:
            self._set_status(f"{tr('Проверьте значения свойств: ')}{exc}")
            return

        def work():
            return self._request("set-wallpaper-settings", ref=ref, values={"properties": props})

        def done(result) -> None:
            assigned = (result or {}).get("displays") or []
            if assigned:
                self._set_status(f"{tr('Свойства сохранены и применены на: ')}{', '.join(assigned)}")
            else:
                self._set_status(tr("Свойства сохранены. Они применятся при выборе этих обоев."))

        run_background_checked(work, done, self._set_status)

    def _show_sidebar(self, entry: dict[str, Any] | None) -> None:
        if entry is None:
            self.title.set_text(tr("Ничего не выбрано"))
            self.meta.set_text(tr("Выберите обои из библиотеки"))
            self.tags.set_text("")
            self.preview.set_paintable(None)
            return
        self.title.set_text(entry.get("title") or tr("Без названия"))
        self.title.set_tooltip_text(entry.get("title") or tr("Без названия"))
        bits = [tr(TYPE_NAMES.get(entry.get("type") or "", entry.get("type") or "?"))]
        if entry.get("id"):
            bits.append(f"ID {entry['id']}")
        if entry.get("audio"):
            bits.append(tr("со звуком"))
        if not entry.get("supported"):
            bits.append(tr("не поддерживается рендерером"))
        self.meta.set_text("  ·  ".join(bits))
        self.tags.set_text("  ·  ".join((entry.get("tags") or [])[:6]))
        self._load_thumb(entry.get("preview"), (PREVIEW_W, PREVIEW_H), self.preview)
