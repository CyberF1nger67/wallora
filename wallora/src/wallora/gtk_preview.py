"""Fullscreen wallpaper preview on GTK 4: arrows switch, Enter applies, Esc closes.

The window covers 84% of the monitor width and 86% of its height and opens over the main window (transient).
The picture is decoded in the background, scaled down to 1920×1080, and cached by path.
"""

from __future__ import annotations
from .i18n import tr

from typing import Any, Callable

from . import theme
from .gtk_common import (
    Gdk,
    GdkPixbuf,
    Gtk,
    make_button,
    muted_label,
    run_background,
    THUMB_POOL,
)

DECODE_MAX = (1920, 1080)
CAPTION = "Enter — применить   ·   ← / → — листать   ·   Esc — закрыть"


def screen_size(parent_widget) -> tuple[int, int]:
    """Size of the monitor the window is on; fallback is 1280×800."""
    try:
        display = Gdk.Display.get_default()
        surface = parent_widget.get_surface() if parent_widget is not None else None
        monitor = display.get_monitor_at_surface(surface) if surface is not None else display.get_monitors().get_item(0)
        geometry = monitor.get_geometry()
        return geometry.width, geometry.height
    except (AttributeError, RuntimeError, TypeError):  # no display or monitor yet
        return 1280, 800


def decode_preview(path: str):
    """Picture for the window: scaled down to DECODE_MAX, keeping the aspect ratio."""
    return GdkPixbuf.Pixbuf.new_from_file_at_scale(path, DECODE_MAX[0], DECODE_MAX[1], True)


class PreviewWindow:
    """Large wallpaper preview: arrows switch, Enter applies, Esc closes."""

    def __init__(self, parent_widget, entries: list[dict[str, Any]], index: int,
                 on_apply: Callable[[int], None], on_move: Callable[[int], None]) -> None:
        self._entries = entries
        self._index = index
        self._on_apply = on_apply
        self._on_move = on_move
        self._textures: dict[str, Any] = {}
        self._loading: str | None = None
        self._closed = False

        width, height = screen_size(parent_widget)
        self.window = Gtk.Window(title=tr("Просмотр обоев"))
        self.window.add_css_class("picker")
        self.window.set_default_size(int(width * 0.84), int(height * 0.86))
        root = parent_widget.get_root() if parent_widget is not None else None
        if isinstance(root, Gtk.Window):
            self.window.set_transient_for(root)
        self.window.set_modal(False)
        self.window.connect("close-request", self._on_close_request)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        body.append(self._build_top())
        body.append(self._build_stage())
        body.append(self._build_bottom())
        self.window.set_child(body)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.window.add_controller(keys)

    # ----- building -----------------------------------------------------

    def _build_top(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("topbar")
        bar.set_margin_start(20)
        bar.set_margin_end(14)
        bar.set_margin_top(12)
        bar.set_margin_bottom(12)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._title = Gtk.Label(xalign=0)
        self._title.add_css_class("heading")
        titles.append(self._title)
        self._counter = muted_label("")
        titles.append(self._counter)
        titles.set_hexpand(True)
        bar.append(titles)
        close = make_button("", "ghost", icon="window-close-symbolic")
        close.set_tooltip_text(tr("Закрыть"))
        close.connect("clicked", lambda _b: self.close())
        bar.append(close)
        return bar

    def _build_stage(self) -> Gtk.Widget:
        overlay = Gtk.Overlay()
        overlay.set_vexpand(True)
        overlay.set_hexpand(True)
        overlay.add_css_class("preview-stage")

        self._picture = Gtk.Picture()
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._picture.set_can_shrink(True)
        self._picture.set_hexpand(True)
        self._picture.set_vexpand(True)
        overlay.set_child(self._picture)

        self._fallback = Gtk.Label(label=tr("Превью недоступно"))
        self._fallback.add_css_class("preview-fallback")
        self._fallback.set_halign(Gtk.Align.CENTER)
        self._fallback.set_valign(Gtk.Align.CENTER)
        self._fallback.set_visible(False)
        overlay.add_overlay(self._fallback)

        self._prev = make_button("", "arrow", icon="go-previous-symbolic")
        self._prev.set_halign(Gtk.Align.START)
        self._prev.set_valign(Gtk.Align.CENTER)
        self._prev.set_margin_start(20)
        self._prev.connect("clicked", lambda _b: self._step(-1))
        overlay.add_overlay(self._prev)

        self._next = make_button("", "arrow", icon="go-next-symbolic")
        self._next.set_halign(Gtk.Align.END)
        self._next.set_valign(Gtk.Align.CENTER)
        self._next.set_margin_end(20)
        self._next.connect("clicked", lambda _b: self._step(1))
        overlay.add_overlay(self._next)
        return overlay

    def _build_bottom(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        bar.add_css_class("topbar")
        bar.set_margin_start(20)
        bar.set_margin_end(20)
        bar.set_margin_top(12)
        bar.set_margin_bottom(12)
        caption = muted_label(tr(CAPTION))
        caption.set_hexpand(True)
        bar.append(caption)
        apply_button = make_button(tr("Применить"), "primary", icon="object-select-symbolic")
        apply_button.connect("clicked", lambda _b: self.apply())
        bar.append(apply_button)
        return bar

    # ----- display ------------------------------------------------------

    def show(self) -> None:
        self.window.present()
        self._draw()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.window.close()

    def _on_close_request(self, _window) -> bool:
        self._closed = True
        return False

    @property
    def index(self) -> int:
        return self._index

    def _draw(self) -> None:
        if not self._entries:
            return
        entry = self._entries[self._index]
        title = entry.get("title") or tr("Без названия")
        self._title.set_text(title)
        self.window.set_title(f"{title}{tr(' — просмотр')}")
        self._counter.set_text(f"{self._index + 1}{tr(' из ')}{len(self._entries)}")
        many = len(self._entries) > 1
        self._prev.set_visible(many)
        self._next.set_visible(many)
        self._show_picture(entry.get("preview"))

    def _show_picture(self, path: str | None) -> None:
        import os

        if not path or not os.path.isfile(path):
            self._picture.set_paintable(None)
            self._fallback.set_visible(True)
            return
        texture = self._textures.get(path)
        if texture is not None:
            self._picture.set_paintable(texture)
            self._fallback.set_visible(False)
            return
        self._fallback.set_visible(False)
        self._picture.set_paintable(None)
        self._loading = path

        def done(pixbuf, _error) -> None:
            if self._closed or pixbuf is None or self._loading != path:
                if pixbuf is None and not self._closed and self._loading == path:
                    self._fallback.set_visible(True)
                return
            texture = Gdk.Texture.new_for_pixbuf(pixbuf)
            self._textures[path] = texture
            # show only if the user has not moved to another image during decoding
            if self._entries[self._index].get("preview") == path:
                self._picture.set_paintable(texture)

        run_background(lambda: decode_preview(path), done, executor=THUMB_POOL)

    # ----- keys and actions -------------------------------------------

    def _on_key(self, _ctrl, keyval, _code, _state) -> bool:
        focus = self.window.get_focus()
        if isinstance(focus, Gtk.Editable):
            return False
        if keyval == Gdk.KEY_Left:
            self._step(-1)
            return True
        if keyval == Gdk.KEY_Right:
            self._step(1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.apply()
            return True
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _step(self, delta: int) -> None:
        if not self._entries:
            return
        self._index = (self._index + delta) % len(self._entries)
        self._on_move(self._index)
        self._draw()

    def apply(self) -> None:
        self._on_apply(self._index)
