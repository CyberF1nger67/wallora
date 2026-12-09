"""Shared window frame for GTK dialogs: title, subtitle and separator."""

from __future__ import annotations

from .gtk_common import Gtk, hairline, make_button, muted_label




def _dialog_window(parent_widget, title: str, subtitle: str, width: int, height: int):
    """Common window frame: title, subtitle, separator. Returns (window, body)."""
    window = Gtk.Window(title=title)
    window.add_css_class("dialog")
    window.set_modal(True)
    window.set_default_size(width, height)
    root = parent_widget.get_root() if parent_widget is not None else None
    if isinstance(root, Gtk.Window):
        window.set_transient_for(root)
    window.set_resizable(True)

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    header.set_margin_start(28)
    header.set_margin_end(20)
    header.set_margin_top(20)
    header.set_margin_bottom(20)
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    head = Gtk.Label(label=title, xalign=0)
    head.add_css_class("brand")
    titles.append(head)
    if subtitle:
        titles.append(muted_label(subtitle))
    titles.set_hexpand(True)
    header.append(titles)
    close = make_button("", "ghost", icon="window-close-symbolic")
    close.connect("clicked", lambda _b: window.close())
    header.append(close)
    body.append(header)
    body.append(hairline())
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    content.set_vexpand(True)
    body.append(content)
    window.set_child(body)
    return window, content


def hairline_v() -> Gtk.Widget:
    line = Gtk.Box()
    line.add_css_class("hairline")
    line.set_size_request(1, -1)
    return line


# ----- global settings ------------------------------------------------------
