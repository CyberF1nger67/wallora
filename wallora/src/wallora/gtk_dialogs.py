"""Dialogs of the GTK picker: the download-by-link window, and re-exports of the frame, Steam and settings windows."""

from __future__ import annotations

from typing import Callable

from . import theme
from .gtk_common import Gdk, Gtk, make_button, muted_label
from .gtk_frame import _dialog_window  # noqa: F401  (re-exported)
from .i18n import tr
from .gtk_settings import GlobalSettingsWindow  # noqa: F401
from .gtk_steam import SteamKeyBox, open_key_window  # noqa: F401

__all__ = [
    "GlobalSettingsWindow",
    "SteamKeyBox",
    "open_key_window",
    "open_link_window",
]


def open_link_window(parent_widget, on_submit: Callable[[str], None]) -> Gtk.Window:
    """Download wallpapers window: paste a Workshop link or id; Enter or "Add" submits.

    on_submit receives non-empty text; the request to Steam itself
    is made by the caller in the background.
    """
    window, content = _dialog_window(parent_widget, tr("Скачать обои"),
                                     tr("Вставьте ссылку на страницу Workshop или её id."), 520, 260)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    box.set_margin_start(28)
    box.set_margin_end(28)
    box.set_margin_bottom(22)
    entry = Gtk.Entry()
    entry.set_placeholder_text("https://steamcommunity.com/sharedfiles/filedetails/?id=…")
    entry.set_size_request(-1, theme.CONTROL_H)
    box.append(entry)
    note = muted_label("", wrap=True)
    note.set_margin_top(8)
    box.append(note)

    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
    row.set_margin_top(16)
    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    row.append(spacer)
    cancel = make_button(tr("Отмена"))
    cancel.connect("clicked", lambda _b: window.close())
    add = make_button(tr("Добавить"), "primary")
    row.append(cancel)
    row.append(add)
    box.append(row)
    content.append(box)

    def submit(*_args) -> None:
        text = entry.get_text().strip()
        if not text:
            note.set_text(tr("Вставьте ссылку или id."))
            note.add_css_class("danger")
            return
        window.close()
        on_submit(text)

    add.connect("clicked", submit)
    entry.connect("activate", submit)
    key = Gtk.EventControllerKey()

    def on_key(_c, keyval, _code, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            window.close()
            return True
        return False

    key.connect("key-pressed", on_key)
    window.add_controller(key)
    # Access for tests and callers: the field text and submit.
    window.entry = entry  # type: ignore[attr-defined]
    window.note = note  # type: ignore[attr-defined]
    window.submit = submit  # type: ignore[attr-defined]
    window.present()
    entry.grab_focus()
    return window
