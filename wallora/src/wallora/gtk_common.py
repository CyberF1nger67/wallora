"""Shared code for GTK 4 windows: GTK import, theme (CSS), sizes and background tasks.

GTK is required for the picker: if PyGObject or GTK 4 is missing, `available()` returns False
and `wallora picker` reports it. All GTK windows import the same constants from here,
so cards, previews and dialogs match in size.
"""

from __future__ import annotations
from .i18n import tr

import os
import threading
from pathlib import Path
from string import Template
from concurrent.futures import Executor, ThreadPoolExecutor
from typing import Any, Callable

from . import theme
from .pickerlogic import cover_geometry

try:  # GTK is required for the picker; without it the picker reports an error.
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("Gsk", "4.0")
    from gi.repository import Gdk, Gio, GdkPixbuf, GLib, Gsk, Gtk, Pango

    GTK_ERROR: str | None = None
except (ImportError, ValueError) as exc:  # no PyGObject or GTK 4
    Gdk = Gio = GdkPixbuf = GLib = Gsk = Gtk = Pango = None  # type: ignore[assignment]
    GTK_ERROR = str(exc)

_CSS_PATH = Path(__file__).with_name("gtk_theme.css")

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
    """Theme: CSS from gtk_theme.css with colors and sizes from theme.py.

    Placeholders ${NAME} are filled from theme values. In GTK, min-height only sets the
    inner area: the border (1px top and bottom) and the vertical padding are added on top,
    so the full CONTROL_H height is reached by subtracting the border (INNER).
    """
    t = theme
    values = {name: getattr(t, name) for name in (
        "BG", "TEXT", "MUTED", "FAINT", "GOOD", "DANGER", "ACCENT", "ACCENT_HOVER", "ACCENT_SOFT",
        "ACCENT_TEXT", "SURFACE", "FIELD", "BORDER", "BORDER_HOVER", "CARD_HOVER", "PAD_X",
    )}
    values.update(
        RADIUS=t.RADIUS,
        RADIUS_MINUS_1=t.RADIUS - 1,
        CONTROL_H=t.CONTROL_H,
        CONTROL_H_PX=t.CONTROL_H,
        INNER=t.CONTROL_H - 2,
    )
    template = Template(_CSS_PATH.read_text(encoding="utf-8"))
    return template.substitute(values)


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


# Межстрочный интервал текста в окнах настроек: множитель к высоте строки шрифта.
# GTK 4 не умеет line-height в CSS, поэтому он задаётся атрибутом Pango на метках.
SETTINGS_LINE_SPACING = 1.5


def apply_line_spacing(widget, factor: float = SETTINGS_LINE_SPACING) -> None:
    """Увеличивает межстрочный интервал у всех текстовых меток внутри widget.

    Кнопки и выпадающие списки пропускаются: их высота задана CONTROL_H, и
    увеличенная строка внутри них сломала бы выравнивание элементов управления.
    """
    if Gtk is None or not hasattr(Pango, "attr_line_height_new"):
        return
    attrs = Pango.AttrList()
    attrs.insert(Pango.attr_line_height_new(factor))

    def walk(node) -> None:
        if isinstance(node, (Gtk.Button, Gtk.DropDown, Gtk.Entry, Gtk.SearchEntry)):
            return
        if isinstance(node, Gtk.Label):
            node.set_attributes(attrs)
        child = node.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()

    walk(widget)
