"""Shared code for GTK 4 windows: GTK import, theme (CSS), sizes and background tasks.

GTK is required for the picker: if PyGObject or GTK 4 is missing, `available()` returns False
and `wallora picker` reports it. All GTK windows import the same constants from here,
so cards, previews and dialogs match in size.
"""

from __future__ import annotations
from .i18n import tr

import os
import threading
from concurrent.futures import Executor, ThreadPoolExecutor
from typing import Any, Callable

from . import theme
from .pickerlogic import cover_geometry

try:  # GTK is required for the picker; without it the picker reports an error.
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, Gio, GdkPixbuf, GLib, Gtk, Pango

    GTK_ERROR: str | None = None
except (ImportError, ValueError) as exc:  # no PyGObject or GTK 4
    Gdk = Gio = GdkPixbuf = GLib = Gtk = Pango = None  # type: ignore[assignment]
    GTK_ERROR = str(exc)

# Card and preview sizes.
CARD_W = 238
THUMB_H = 134
PREVIEW_W = 286
PREVIEW_H = 161
SIDEBAR_W = 332
FILTER_W = 248  # store filter column
GAP = 18  # gap between store cards

# Thumbnails are decoded a few at a time: too many at once causes scrolling lag.
THUMB_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="gtk-thumb")


def available() -> bool:
    return Gtk is not None


def display_problem() -> str | None:
    """Checks that there is a display on which GTK can open a window."""
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        return None
    return tr("Не найден графический дисплей. Запустите `wallora picker` в графической сессии.")


def css_text() -> str:
    """Theme: colors and sizes from theme.py."""
    t = theme
    h = t.CONTROL_H
    # In GTK, min-height only sets the inner area: the border (1px top and
    # bottom) and the vertical padding are added on top. So for the full
    # CONTROL_H height we subtract the border and set the vertical padding to zero.
    inner = h - 2
    return f"""
window.picker, window.dialog {{ background: {t.BG}; color: {t.TEXT}; }}
label.muted {{ color: {t.MUTED}; }}
label.faint {{ color: {t.FAINT}; }}
label.good {{ color: {t.GOOD}; }}
label.danger {{ color: {t.DANGER}; }}
label.accent {{ color: {t.ACCENT}; }}
label.section {{ color: {t.FAINT}; font-size: 0.8em; font-weight: 700; letter-spacing: 0.08em; }}
label.brand {{ font-weight: 800; font-size: 1.25em; }}
label.heading {{ font-weight: 800; font-size: 1.1em; }}
label.badge-linux {{ background: {t.ACCENT_SOFT}; color: {t.ACCENT}; border-radius: 6px;
    padding: 2px 7px; font-size: 0.7em; font-weight: 800; }}
label.card-badge {{ background: {t.BG}; color: {t.MUTED}; border-radius: 6px;
    padding: 2px 8px; font-size: 0.65em; font-weight: 800; margin: 8px; }}
label.card-title {{ font-weight: 700; }}
picture.thumb {{ border-radius: {t.RADIUS - 1}px; background: {t.FIELD}; }}
picture.store-thumb {{ border: 1px solid {t.BORDER_HOVER}; }}
flowboxchild.card:hover picture.store-thumb {{ border-color: {t.ACCENT}; }}
flowboxchild.card {{ border-radius: {t.RADIUS}px; padding: 2px; }}
flowboxchild.card:hover {{ background: {t.CARD_HOVER}; }}
flowboxchild.card:selected {{ background: {t.CARD_HOVER}; box-shadow: inset 0 0 0 2px {t.ACCENT}; }}
box.sidebar {{ background: {t.SURFACE}; border-left: 1px solid {t.BORDER}; }}
box.rail {{ background: {t.SURFACE}; }}
box.topbar {{ background: {t.BG}; }}
box.hairline {{ background: {t.BORDER}; min-height: 1px; }}
box.surface {{ background: {t.SURFACE}; }}
button.control {{ min-height: {inner}px; border-radius: 10px; padding: 0 {t.PAD_X}px;
    background: {t.FIELD}; color: {t.TEXT}; border: 1px solid {t.BORDER}; }}
button.control:hover {{ background: {t.CARD_HOVER}; border-color: {t.BORDER_HOVER}; }}
button.control:disabled {{ color: {t.FAINT}; }}
button.primary {{ background: {t.ACCENT}; color: {t.ACCENT_TEXT}; border-color: {t.ACCENT}; }}
button.primary:hover {{ background: {t.ACCENT_HOVER}; }}
button.primary:disabled {{ background: {t.ACCENT_SOFT}; color: {t.FAINT}; border-color: {t.ACCENT_SOFT}; }}
button.danger {{ background: #3a1b20; color: {t.DANGER}; border-color: #3a1b20; }}
button.danger:hover {{ background: #4a2027; }}
button.ghost {{ background: transparent; border-color: transparent; }}
button.ghost:hover {{ background: {t.CARD_HOVER}; }}
button.card-download {{ min-height: {inner}px; padding: 0 {t.PAD_X}px; border-radius: 9px; background: {t.ACCENT_SOFT};
    color: {t.ACCENT}; border: 1px solid {t.ACCENT}; font-weight: 700; }}
button.card-download:hover {{ background: {t.ACCENT}; color: {t.ACCENT_TEXT}; }}
button.card-download:disabled {{ background: {t.FIELD}; color: {t.GOOD}; border-color: {t.BORDER}; }}
button.arrow {{ min-width: 44px; min-height: 44px; border-radius: 999px; padding: 0;
    background: {t.SURFACE}; color: {t.TEXT}; border: 1px solid {t.BORDER}; }}
button.arrow:hover {{ background: {t.CARD_HOVER}; border-color: {t.BORDER_HOVER}; }}
label.preview-fallback {{ color: {t.FAINT}; font-size: 1.4em; font-weight: 700; }}
button.chip {{ min-height: {inner}px; border-radius: 8px; padding: 0 {t.PAD_X}px;
    background: {t.FIELD}; color: {t.MUTED}; border: 1px solid {t.BORDER}; font-size: 0.9em; }}
button.chip:hover {{ background: {t.CARD_HOVER}; color: {t.TEXT}; border-color: {t.BORDER_HOVER}; }}
button.chip:checked {{ background: {t.ACCENT}; color: {t.ACCENT_TEXT}; border-color: {t.ACCENT}; }}
searchentry, entry, passwordentry {{ min-height: {inner}px; padding-top: 0; padding-bottom: 0;
    background: {t.FIELD}; border-radius: 10px; border: 1px solid {t.BORDER}; }}
/* Выпадающие списки: кнопка, всплывающий список и выбранный пункт в одном стиле. */
dropdown > button {{ min-height: {inner}px; min-width: 0; padding: 0 {t.PAD_X}px; border-radius: 10px;
    background: {t.FIELD}; color: {t.TEXT}; border: 1px solid {t.BORDER}; }}
dropdown > button:focus-visible {{ border-color: {t.ACCENT}; }}
dropdown > button:disabled {{ color: {t.FAINT}; }}
dropdown > button arrow {{ min-width: 16px; min-height: 16px; color: {t.MUTED}; }}
/* Текст кнопки списка не выделяется синим, даже когда у него фокус. */
window dropdown label selection, window dropdown > button:hover selection,
window dropdown > button:focus selection {{ background-color: transparent; color: {t.TEXT}; }}
window dropdown > button:hover label, window dropdown > button:focus label {{ color: {t.TEXT}; }}
/* Строка с выбранным пунктом внутри кнопки: тема красит её синим при наведении и
   выделении. Здесь она всегда прозрачная, как и сама кнопка. */
dropdown > button row, dropdown > button row:hover, dropdown > button row:selected,
dropdown > button row:active, dropdown > button row:focus, dropdown > button row:checked {{
    background: none; background-color: transparent; background-image: none; box-shadow: none;
    border: none; color: {t.TEXT}; }}
dropdown > button row label {{ color: {t.TEXT}; }}
button.icon-only {{ padding: 0; min-width: {t.CONTROL_H}px; }}
button.icon-only image {{ margin: 0; -gtk-icon-size: 16px; }}
/* Строка поиска: иконка и текст по центру высоты, без лишних отступов внутри. */
searchentry image {{ margin: 0; min-height: 0; min-width: 0; }}
searchentry text {{ min-height: 0; padding: 0; margin: 0; }}
searchentry text selection {{ background-color: {t.ACCENT_SOFT}; }}
popover contents {{ padding: 6px; background: {t.SURFACE}; border: 1px solid {t.BORDER};
    border-radius: 12px; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45); }}
popover listview {{ background: transparent; }}
popover listview > row {{ min-height: 34px; padding: 0 10px; border-radius: 8px; color: {t.TEXT}; }}
popover listview > row:hover {{ background: {t.CARD_HOVER}; }}
popover listview > row:selected {{ background: {t.CARD_HOVER}; color: {t.TEXT}; box-shadow: inset 3px 0 0 {t.ACCENT}; }}
popover listview > row:selected label {{ color: {t.TEXT}; font-weight: 700; }}
/* Полосы прокрутки скрыты: список и область прокручиваются колёсиком и тачпадом. */
scrollbar, scrollbar slider {{ min-width: 0; min-height: 0; opacity: 0; background: transparent; }}
switch {{ min-width: 40px; min-height: 22px; margin: 0; padding: 0; border-radius: 11px;
    background: {t.FIELD}; border: 1px solid {t.BORDER_HOVER}; }}
switch:checked {{ background: {t.ACCENT}; border-color: {t.ACCENT}; }}
switch slider {{ min-width: 16px; min-height: 16px; margin: 2px; border-radius: 8px;
    background: {t.TEXT}; border: none; box-shadow: none; }}
switch:checked slider {{ background: {t.ACCENT_TEXT}; }}
list.nav {{ background: transparent; }}
list.nav > row {{ min-height: 36px; padding: 0; border-radius: 0; background: transparent; }}
list.nav > row:hover {{ background: {t.CARD_HOVER}; }}
list.nav > row:selected {{ background: {t.CARD_HOVER}; box-shadow: inset 3px 0 0 {t.ACCENT}; }}
list.nav > row label {{ color: {t.MUTED}; padding: 0 {t.PAD_X}px; }}
list.nav > row:selected label {{ color: {t.TEXT}; font-weight: 700; }}
"""


def cover_pixbuf(path: str, size: tuple[int, int]):
    """Picture exactly size, filling the area (cropped at the center, like CSS cover).

    An exact-size texture is needed: Gtk.Picture takes its natural size from the
    texture, and a large picture makes FlowBox place the cards one per
    row. Decoding is already scaled down, so it is cheap for large files.
    """
    target_w, target_h = size
    source = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, target_w * 2, target_h * 2, True)
    src_w, src_h = source.get_width(), source.get_height()
    scaled_w, scaled_h, left, top = cover_geometry(src_w, src_h, target_w, target_h)
    scaled = source.scale_simple(scaled_w, scaled_h, GdkPixbuf.InterpType.BILINEAR)
    return scaled.new_subpixbuf(left, top, target_w, target_h)


def run_background(work: Callable[[], Any], done: Callable[[Any, str | None], None],
                   executor: Executor | None = None) -> None:
    """Runs work() in the background, then done(result, error) in the GTK main loop.

    Exceptions are not lost: the error text goes into error. If an executor is passed,
    the task is queued on it (e.g. for thumbnails); otherwise a separate thread is used.
    """

    def run() -> None:
        result, error = None, None
        try:
            result = work()
        except SystemExit as exc:
            error = str(exc) or tr("Не удалось выполнить команду")
        except Exception as exc:  # show the reason to the user
            error = f"{tr('Ошибка: ')}{exc}"
        GLib.idle_add(_call_once, done, result, error)

    if executor is not None:
        executor.submit(run)
    else:
        threading.Thread(target=run, daemon=True).start()


def run_background_checked(work: Callable[[], Any], on_result: Callable[[Any], None],
                           on_error: Callable[[str], None], executor: Executor | None = None) -> None:
    """run_background with shared error handling: on_error(text) or on_result(result).

    Replaces the repeated "if error is not None: show the error and return".
    """

    def done(result: Any, error: str | None) -> None:
        if error is not None:
            on_error(error)
        else:
            on_result(result)

    run_background(work, done, executor=executor)


def _call_once(done: Callable[..., None], result: Any, error: str | None) -> bool:
    done(result, error)
    return False  # one-shot call in idle


def clipped(child, width: int, height: int):
    """Constrains a widget to a fixed rectangle.

    The natural size of a picture or label (a large texture, a long string)
    does not leak into the layout of its neighbors: the panel and buttons below don't shift and
    don't overflow the window edge.
    """
    frame = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                               vscrollbar_policy=Gtk.PolicyType.NEVER)
    frame.set_propagate_natural_width(False)
    frame.set_propagate_natural_height(False)
    frame.set_size_request(width, height)
    frame.set_hexpand(False)
    frame.set_vexpand(False)
    frame.set_halign(Gtk.Align.START)
    frame.set_child(child)
    return frame


def measure_natural(widget) -> int:
    """Natural width of a widget taking CSS into account (needed while it is already in the window)."""
    return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1]


def equal_controls(widgets: list, limit: int | None = None) -> int:
    """Same width and CONTROL_H height for a group of controls (chips, buttons).

    The width is that of the widest one (like chip_width), but not more than limit.
    Returns the resulting width.
    """
    if not widgets:
        return 0
    width = max(measure_natural(w) for w in widgets)
    if limit:
        width = min(width, limit)
    for widget in widgets:
        widget.set_size_request(width, theme.CONTROL_H)
    return width


def label_factory(clip: bool = False, width_chars: int = 26):
    """Label factory for GtkDropDown: the label is not selected by the mouse and does not get focus.

    So the button of a closed list is not highlighted by blue text selection. clip=True
    clips a long label with an ellipsis (for the button); the list in the popup
    stays complete.
    """
    factory = Gtk.SignalListItemFactory()

    def setup(_factory, item) -> None:
        label = Gtk.Label(xalign=0)
        label.set_selectable(False)
        label.set_can_focus(False)
        if clip:
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(width_chars)
        item.set_child(label)

    def bind(_factory, item) -> None:
        item.get_child().set_text(item.get_item().get_string())

    factory.connect("setup", setup)
    factory.connect("bind", bind)
    return factory


def dropdown_from_strings(labels: list[str]):
    """Dropdown: a button without text selection, long labels are clipped."""
    dropdown = Gtk.DropDown.new_from_strings(labels)
    dropdown.set_factory(label_factory(clip=True))
    dropdown.set_list_factory(label_factory(clip=False))
    return dropdown


def make_button(label: str, variant: str = "control", icon: str | None = None):
    """Theme button: CONTROL_H height, style from css_text (control + variant)."""
    button = Gtk.Button()
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.ICON_GAP)
    box.set_halign(Gtk.Align.CENTER)
    box.set_valign(Gtk.Align.CENTER)
    if icon:
        image = Gtk.Image.new_from_icon_name(icon)
        image.set_valign(Gtk.Align.CENTER)
        box.append(image)
    if label or not icon:
        # An empty label on an icon-only button shifted the icon left by the padding.
        text = Gtk.Label(label=label)
        text.set_valign(Gtk.Align.CENTER)
        box.append(text)
    button.set_child(box)
    button.add_css_class("control")
    if variant != "control":
        button.add_css_class(variant)
    if icon and not label:
        # Square icon-only button: the icon is exactly centered.
        button.set_size_request(theme.CONTROL_H, theme.CONTROL_H)
        button.add_css_class("icon-only")
    else:
        button.set_size_request(-1, theme.CONTROL_H)
    return button


def hairline() -> Any:
    line = Gtk.Box()
    line.add_css_class("hairline")
    return line


def muted_label(text: str, css: str = "muted", wrap: bool = False) -> Any:
    label = Gtk.Label(label=text, xalign=0)
    label.add_css_class(css)
    if wrap:
        label.set_wrap(True)
        label.set_xalign(0)
    return label
