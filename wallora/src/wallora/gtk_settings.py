"""Global settings window: modes, field values, saving."""

from __future__ import annotations

from typing import Callable

from . import theme
from .gtk_common import (
    Gdk,
    apply_line_spacing,
    dropdown_from_strings,
    Gtk,
    hairline,
    make_button,
    muted_label,
)
from .gtk_frame import _dialog_window, hairline_v
from .gtk_steam import SteamKeyBox
from .i18n import tr


class GlobalSettingsWindow:
    """Global settings: sections on the left, fields on the right. Saving uses set-global.

    The performance mode fills the fields with the preset values; editing a field by hand
    switches the mode to "Custom".
    """

    def __init__(self, parent_widget, request: Callable[..., dict], current: dict,
                 on_saved: Callable[[dict], None], on_steam_key: Callable[[], None] | None = None,
                 on_language_changed: Callable[[str], None] | None = None) -> None:
        from .gtk_forms import GtkFieldForm
        from .settings_schema import GROUPS, MODE_HINTS, MODE_LABELS, SETTINGS_NOTE, STEAM_NOTE, STEAM_PAGE, detect_mode

        self._request = request
        self._on_saved = on_saved
        self._on_language_changed = on_language_changed
        self._form = GtkFieldForm(stacked=False)
        self._mode_codes = [code for code, _label in MODE_LABELS]

        self.window, content = _dialog_window(parent_widget, tr("Настройки"),
                                              tr("Общие параметры для всех обоев"), 880, 640)
        self.window.set_size_request(820, 540)
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.window.add_controller(key)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        rail.add_css_class("rail")
        rail.set_size_request(220, -1)
        rail_head = Gtk.Label(label=tr("РАЗДЕЛЫ"), xalign=0)
        rail_head.add_css_class("section")
        rail_head.set_margin_start(18)
        rail_head.set_margin_top(18)
        rail_head.set_margin_bottom(10)
        rail.append(rail_head)

        self._stack = Gtk.Stack()
        self._stack.set_hexpand(True)
        self._stack.set_vexpand(True)
        self._nav = Gtk.ListBox()
        self._nav.add_css_class("nav")
        self._nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._nav.connect("row-selected", self._on_row_selected)
        self._pages: dict[str, str] = {}

        pages = [("mode", tr("Режим"))] + [(title, tr(title)) for title, _rows in GROUPS] + [(STEAM_PAGE, "Steam")]
        for name, label in pages:
            row = Gtk.ListBoxRow()
            row.page = name  # type: ignore[attr-defined]
            row.set_child(Gtk.Label(label=label, xalign=0))
            self._nav.append(row)
            self._pages[name] = label
        rail.append(self._nav)
        body.append(rail)
        body.append(hairline_v())

        # pages on the right
        self._mode_dropdown = dropdown_from_strings([tr(label) for _c, label in MODE_LABELS])
        self._mode_dropdown.set_size_request(260, theme.CONTROL_H)
        self._mode_hint = muted_label("", wrap=True)
        self._mode_hint.set_max_width_chars(60)
        mode_box = self._page_box(tr("Режим"), SETTINGS_NOTE)
        from .i18n import get_language

        lang_title = Gtk.Label(label=tr("Язык интерфейса"), xalign=0)
        lang_title.add_css_class("heading")
        self._lang_codes = ["ru", "en"]
        self._lang_dropdown = dropdown_from_strings(["Русский", "English"])
        self._lang_dropdown.set_size_request(260, theme.CONTROL_H)
        self._lang_dropdown.set_selected(self._lang_codes.index(get_language()))
        self._lang_dropdown.connect("notify::selected", self._on_language_selected)
        self._lang_dropdown.set_margin_bottom(18)
        mode_box.append(lang_title)
        mode_box.append(self._lang_dropdown)
        mode_title = Gtk.Label(label=tr("Режим производительности"), xalign=0)
        mode_title.add_css_class("heading")
        mode_box.append(mode_title)
        mode_box.append(self._mode_dropdown)
        self._mode_hint.set_margin_top(14)
        mode_box.append(self._mode_hint)
        self._stack.add_named(self._scroll(mode_box), "mode")

        for title, rows in GROUPS:
            box = self._page_box(title, SETTINGS_NOTE)
            for key_name, label, kind, extra in rows:
                self._form.add(box, key_name, label, kind, extra, current.get(key_name))
            self._stack.add_named(self._scroll(box), title)

        steam_box = self._page_box("Steam", STEAM_NOTE)
        steam_box.append(SteamKeyBox(on_changed=on_steam_key))
        self._stack.add_named(self._scroll(steam_box), STEAM_PAGE)

        mode = detect_mode(current)
        self._mode_dropdown.set_selected(self._mode_codes.index(mode))
        self._mode_hint.set_text(tr(MODE_HINTS[mode]))
        self._mode_dropdown.connect("notify::selected", self._on_mode_selected)

        body.append(self._stack)
        content.append(body)
        content.append(hairline())
        content.append(self._footer())

        self._nav.select_row(self._nav.get_row_at_index(0))
        apply_line_spacing(self.window)

    # ----- pages -----------------------------------------------------

    def _page_box(self, title: str, note: str) -> Gtk.Box:
        title, note = tr(title), tr(note)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_margin_start(28)
        box.set_margin_end(28)
        box.set_margin_top(4)
        box.set_margin_bottom(12)
        head = Gtk.Label(label=title, xalign=0)
        head.add_css_class("heading")
        head.set_margin_top(18)
        box.append(head)
        box.append(muted_label(note, wrap=True))
        return box

    def _scroll(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_vexpand(True)
        scroll.set_hexpand(True)
        scroll.set_child(child)
        return scroll

    def _footer(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        bar.set_margin_start(28)
        bar.set_margin_end(28)
        bar.set_margin_top(14)
        bar.set_margin_bottom(14)
        self._error = muted_label("", wrap=True)
        self._error.set_hexpand(True)
        bar.append(self._error)
        cancel = make_button(tr("Отмена"))
        cancel.connect("clicked", lambda _b: self.window.close())
        save = make_button(tr("Сохранить"), "primary")
        save.connect("clicked", lambda _b: self.save())
        bar.append(cancel)
        bar.append(save)
        return bar

    # ----- events ------------------------------------------------------

    def _on_key(self, _ctrl, keyval, _code, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.window.close()
            return True
        return False

    def _on_row_selected(self, _listbox, row) -> None:
        if row is not None:
            self._stack.set_visible_child_name(row.page)  # type: ignore[attr-defined]

    def _on_language_selected(self, dropdown, _param) -> None:
        from .i18n import set_language
        from .settings_schema import save_language

        code, error = save_language(self._request, self._lang_codes[dropdown.get_selected()])
        if error:
            self._error.set_text(error)
            return
        set_language(code)
        if self._on_language_changed is not None:
            self._on_language_changed(code)

    def _on_mode_selected(self, _dropdown, _param) -> None:
        from .settings_schema import mode_changes

        index = self._mode_dropdown.get_selected()
        mode = self._mode_codes[index] if index < len(self._mode_codes) else "custom"
        hint, values = mode_changes(mode)
        self._mode_hint.set_text(tr(hint))
        for key_name, value in values.items():
            self._form.set_value(key_name, value)

    def save(self) -> None:
        from .settings_schema import save_global

        result, error = save_global(self._form.values, self._request)
        if error is not None:
            self._error.set_text(error)
            return
        self.window.close()
        self._on_saved(result)


# ----- download by link ----------------------------------------------------
