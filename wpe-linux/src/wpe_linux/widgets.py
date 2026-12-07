"""Небольшая библиотека виджетов для picker'а.

Внешний вид приложения строится из собственных «плоских» элементов: скруглённые
кнопки, поля и карточки рисуются на Canvas.  Так интерфейс не зависит от того,
как системная тема ttk оформляет кнопки и списки, и выглядит одинаково на KDE,
GNOME и в любом другом окружении.

Все элементы по возможности сохраняют привычный API Tk: переменные
(`BooleanVar` / `StringVar`), методы `get` / `set`, `bind` и т. п.
"""

from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from typing import Any, Callable, Iterable

# Палитра и размеры живут в theme.py; здесь они доступны и через widgets.
from .theme import (
    ACCENT, ACCENT_HOVER, ACCENT_SOFT, ACCENT_TEXT, BG, BORDER, BORDER_HOVER,
    BUTTON_GAP, BUTTON_MIN_W, CARD_HOVER, CONTROL_H, DANGER, FAINT, FIELD, GOOD,
    MUTED, PANEL, RADIUS, SURFACE, SURFACE_2, TEXT,
)

__all__ = [
    "ACCENT", "ACCENT_HOVER", "ACCENT_SOFT", "ACCENT_TEXT", "BG", "BORDER", "BORDER_HOVER",
    "BUTTON_GAP", "BUTTON_MIN_W", "CARD_HOVER", "CONTROL_H", "DANGER", "FAINT", "FIELD", "GOOD",
    "MUTED", "PANEL", "RADIUS", "SURFACE", "SURFACE_2", "TEXT",
]

_FONT_CACHE: dict[tuple, tkfont.Font] = {}


_FAMILY_CACHE: tuple[object, str] | None = None


def font_family() -> str:
    """Аккуратный системный шрифт, если он установлен.

    Список шрифтов системы запрашивается у Tk один раз на окно: раньше это
    делалось на каждую карточку и каждый шрифт, и на большой библиотеке
    заметно тормозило пикер.
    """
    global _FAMILY_CACHE
    root = tk._default_root
    if _FAMILY_CACHE is not None and _FAMILY_CACHE[0] is root:
        return _FAMILY_CACHE[1]
    try:
        base = tkfont.nametofont("TkDefaultFont")
        family = base.actual("family")
        available = set(tkfont.families())
    except tk.TclError:
        return "Sans"
    result = family
    for candidate in ("Inter", "Manrope", "Cantarell", "SF Pro Display", "Noto Sans", "Open Sans"):
        if candidate in available:
            result = candidate
            break
    _FAMILY_CACHE = (root, result)
    return result


def ui_font(delta: int = 0, bold: bool = False) -> tuple:
    """Шрифт интерфейса на основе системного (учитывает масштаб и настройки KDE)."""
    try:
        base = tkfont.nametofont("TkDefaultFont")
        raw = int(base.actual("size"))
    except tk.TclError:
        raw = 10
    sign = -1 if raw < 0 else 1
    size = sign * max(6, abs(raw) + delta)
    family = font_family()
    return (family, size, "bold") if bold else (family, size)


def font_obj(font: tuple) -> tkfont.Font:
    root = tk._default_root
    key = tuple(font)
    cached = _FONT_CACHE.get(key)
    if cached is not None and cached[0] is root:
        return cached[1]
    created = tkfont.Font(font=font)
    _FONT_CACHE[key] = (root, created)
    return created


def ellipsize(text: str, font: tuple, max_px: int) -> str:
    """Обрезает строку по реальной ширине шрифта, а не по числу символов."""
    measure = font_obj(font).measure
    if measure(text) <= max_px:
        return text
    trimmed = text
    while trimmed and measure(trimmed + "…") > max_px:
        trimmed = trimmed[:-1]
    return trimmed.rstrip() + "…"


def rounded_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    """Точки контура прямоугольника со скруглёнными углами."""
    r = max(0.0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    if r <= 0:
        return [x1, y1, x2, y1, x2, y2, x1, y2]
    points: list[float] = []
    corners = (
        (x2 - r, y1 + r, -90, 0),
        (x2 - r, y2 - r, 0, 90),
        (x1 + r, y2 - r, 90, 180),
        (x1 + r, y1 + r, 180, 270),
    )
    for cx, cy, start, end in corners:
        for step in range(7):
            angle = math.radians(start + (end - start) * step / 6)
            points.extend((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, radius: float = RADIUS, **options) -> int:
    points = rounded_points(x1, y1, x2, y2, radius)
    options.setdefault("smooth", True)
    options.setdefault("splinesteps", 18)
    return canvas.create_polygon(points, **options)


def draw_icon(canvas: tk.Canvas, name: str, x: float, y: float, size: float = 16,
              color: str = TEXT, width: float = 1.7) -> None:
    """Маленькие линейные иконки, нарисованные вручную (без картинок и шрифтов)."""
    s = size / 2
    if name == "search":
        r = s - 2
        canvas.create_oval(x - s + 1, y - s + 1, x - s + 1 + 2 * r, y - s + 1 + 2 * r,
                           outline=color, width=width)
        canvas.create_line(x + r - 3, y + r - 3, x + s, y + s, fill=color, width=width,
                           capstyle="round")
    elif name == "refresh":
        canvas.create_arc(x - s, y - s, x + s, y + s, start=35, extent=285, style="arc",
                          outline=color, width=width)
        canvas.create_line(x + s - 1, y - s + 1, x + s - 1, y - s + 6, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x + s - 1, y - s + 1, x + s - 6, y - s + 1, fill=color, width=width,
                           capstyle="round")
    elif name == "sliders":
        for offset in (-5, 0, 5):
            canvas.create_line(x - s, y + offset, x + s, y + offset, fill=color, width=width,
                               capstyle="round")
        for offset, knob in ((-5, -2), (0, 3), (5, -4)):
            canvas.create_oval(x + knob - 2.2, y + offset - 2.2, x + knob + 2.2, y + offset + 2.2,
                               fill=color, outline="")
    elif name == "store":
        canvas.create_line(x - s + 2, y - s + 3, x + s - 2, y - s + 3, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x - s + 4, y - s + 3, x - s + 5, y + s - 2, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x + s - 4, y - s + 3, x + s - 5, y + s - 2, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x - s + 5, y + s - 2, x + s - 5, y + s - 2, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x - s + 7, y - s + 3, x - s + 7, y + s - 1, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x + s - 7, y - s + 3, x + s - 7, y + s - 1, fill=color, width=width,
                           capstyle="round")
    elif name == "chevron-down":
        canvas.create_line(x - s + 3, y - 2, x, y + 1.5, fill=color, width=width, capstyle="round")
        canvas.create_line(x, y + 1.5, x + s - 3, y - 2, fill=color, width=width, capstyle="round")
    elif name == "chevron-left":
        canvas.create_line(x + 2, y - s + 3, x - 2, y, fill=color, width=width, capstyle="round")
        canvas.create_line(x - 2, y, x + 2, y + s - 3, fill=color, width=width, capstyle="round")
    elif name == "chevron-right":
        canvas.create_line(x - 2, y - s + 3, x + 2, y, fill=color, width=width, capstyle="round")
        canvas.create_line(x + 2, y, x - 2, y + s - 3, fill=color, width=width, capstyle="round")
    elif name == "close":
        canvas.create_line(x - s + 3, y - s + 3, x + s - 3, y + s - 3, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x + s - 3, y - s + 3, x - s + 3, y + s - 3, fill=color, width=width,
                           capstyle="round")
    elif name == "check":
        canvas.create_line(x - s + 3, y, x - 1, y + 4, fill=color, width=width + 0.4,
                           capstyle="round", joinstyle="round")
        canvas.create_line(x - 1, y + 4, x + s - 2, y - s + 4, fill=color, width=width + 0.4,
                           capstyle="round", joinstyle="round")
    elif name == "play":
        canvas.create_polygon(x - s + 4, y - s + 2, x + s - 3, y, x - s + 4, y + s - 2,
                              fill=color, outline="")
    elif name == "display":
        canvas.create_rectangle(x - s + 1, y - s + 2, x + s - 1, y + s - 4, outline=color,
                                width=width)
        canvas.create_line(x - 4, y + s - 1, x + 4, y + s - 1, fill=color, width=width,
                           capstyle="round")
        canvas.create_line(x, y + s - 4, x, y + s - 1, fill=color, width=width)


# ----- кнопки ------------------------------------------------------------

class Button(tk.Canvas):
    """Плоская скруглённая кнопка с несколькими вариантами оформления."""

    def __init__(self, parent, text: str = "", command: Callable[[], None] | None = None,
                 variant: str = "secondary", width: int | None = None, height: int = CONTROL_H,
                 radius: int = 10, font: tuple | None = None, bg: str = BG,
                 icon: str | None = None, pad: int = 16) -> None:
        self._font = font or ui_font(0, True)
        self._text = text
        self._icon = icon
        self._variant = variant
        self._radius = radius
        self._command = command
        self._enabled = True
        self._hover = False
        self._pressed = False
        measured = font_obj(self._font).measure(text) if text else 0
        natural = measured + pad * 2 + (22 if icon else 0)
        super().__init__(parent, width=width or max(BUTTON_MIN_W, natural), height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        # Перерисовка при изменении размера: pack(fill="x") растягивает кнопку,
        # а текст всегда центрируется по её фактической ширине.
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def _current_width(self) -> int:
        actual = self.winfo_width()
        return actual if actual > 1 else int(self.cget("width"))

    # -- оформление ------------------------------------------------------
    def _colors(self) -> tuple[str, str, str | None]:
        if self._variant == "primary":
            fill = ACCENT_HOVER if self._hover else ACCENT
            return fill, ACCENT_TEXT, None
        if self._variant == "danger":
            fill = "#3a1b20" if not self._hover else "#4a2027"
            return fill, DANGER, None
        if self._variant == "ghost":
            fill = CARD_HOVER if self._hover else self.cget("bg")
            return fill, TEXT if self._enabled else FAINT, None
        fill = CARD_HOVER if self._hover else FIELD
        outline = BORDER_HOVER if self._hover else BORDER
        return fill, TEXT if self._enabled else FAINT, outline

    def _draw(self) -> None:
        self.delete("all")
        w = self._current_width()
        h = int(self.cget("height"))
        fill, fg, outline = self._colors()
        if not self._enabled:
            fill, fg, outline = (FIELD if self._variant != "ghost" else self.cget("bg")), FAINT, None
        if self._pressed:
            fill = ACCENT_HOVER if self._variant == "primary" else CARD_HOVER
        if self._variant == "ghost" and not self._hover:
            pass
        else:
            options: dict[str, Any] = {"fill": fill, "outline": outline or fill}
            if outline:
                options["width"] = 1
            rounded_rect(self, 1, 1, w - 1, h - 1, self._radius, **options)
        # Centre the icon and label as one group, measured with the real font,
        # instead of guessing offsets: that is what made buttons look uneven.
        icon_w = 14 if self._icon else 0
        text_w = font_obj(self._font).measure(self._text) if self._text else 0
        gap = 8 if (icon_w and text_w) else 0
        x0 = (w - (icon_w + gap + text_w)) / 2
        if self._icon:
            draw_icon(self, self._icon, x0 + icon_w / 2, h / 2, 14, fg, 1.5)
        if self._text:
            self.create_text(x0 + icon_w + gap, h / 2 + 0.5, text=self._text, fill=fg,
                             font=self._font, anchor="w")

    # -- события ---------------------------------------------------------
    def _on_enter(self, _event=None) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _event=None) -> None:
        if self._enabled:
            self._pressed = True
            self._draw()

    def _on_release(self, event=None) -> None:
        if not self._enabled:
            return
        inside = True
        if event is not None:
            inside = 0 <= event.x <= self._current_width() and 0 <= event.y <= int(self.cget("height"))
        self._pressed = False
        self._draw()
        if inside and self._command is not None:
            self._command()

    # -- API -------------------------------------------------------------
    def set_text(self, text: str) -> None:
        self._text = text
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def state(self, flags: Iterable[str] | None = None) -> None:
        """Совместимость с ttk: state(["disabled"]) / state(["!disabled"])."""
        for flag in flags or ():
            self.set_enabled(not flag.startswith("!"))


class IconButton(tk.Canvas):
    """Квадратная кнопка-иконка для верхней панели."""

    def __init__(self, parent, icon: str, command: Callable[[], None] | None = None,
                 size: int = CONTROL_H, bg: str = BG) -> None:
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        self._icon = icon
        self._size = size
        self._command = command
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda _e: self._invoke())
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        size = self._size
        if self._hover:
            rounded_rect(self, 1, 1, size - 1, size - 1, 9, fill=CARD_HOVER, outline="")
        draw_icon(self, self._icon, size / 2, size / 2, 16, TEXT if self._hover else MUTED, 1.6)

    def _enter(self, _event=None) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _invoke(self) -> None:
        if self._command is not None:
            self._command()


# ----- поля ввода --------------------------------------------------------

class _EntryField(tk.Canvas):
    """Общая основа для скруглённого текстового поля."""

    def __init__(self, parent, textvariable: tk.StringVar | None = None, width: int = 220,
                 height: int = CONTROL_H, placeholder: str = "", icon: str | None = None,
                 font: tuple | None = None, bg: str = BG, radius: int = 10) -> None:
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self._font = font or ui_font(0)
        self._placeholder = placeholder
        self._icon = icon
        self._radius = radius
        self._focused = False
        self._showing_placeholder = False
        self._var = textvariable if textvariable is not None else tk.StringVar()
        self.entry = tk.Entry(self, bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat",
                              bd=0, highlightthickness=0, font=self._font,
                              selectbackground=ACCENT_SOFT, selectforeground=TEXT,
                              disabledbackground=FIELD, disabledforeground=FAINT)
        self._window = self.create_window(16, height / 2, window=self.entry, anchor="w",
                                          width=max(20, width - 32), height=max(16, height - 12))
        initial = self._var.get()
        if initial:
            self.entry.insert(0, str(initial))
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self._draw()
        if not initial:
            self.after(20, self._show_placeholder)

    def _draw(self) -> None:
        self.delete("chrome")
        w = int(self.cget("width"))
        h = int(self.cget("height"))
        before = set(self.find_all())
        outline = ACCENT if self._focused else BORDER
        rounded_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=FIELD, outline=outline, width=1,
                     tags="bg")
        if self._icon:
            draw_icon(self, self._icon, 18, h / 2, 15, MUTED if not self._focused else ACCENT, 1.5)
        for item in self.find_all():
            if item not in before:
                self.addtag_withtag("chrome", item)
        self.tag_lower("bg")

    def _on_configure(self, event) -> None:
        reserve = getattr(self, "_reserve_right", 0)
        self.itemconfigure(self._window,
                           width=max(20, event.width - (44 if self._icon else 30) - reserve),
                           height=max(16, event.height - 12))
        self.coords(self._window, 34 if self._icon else 14, event.height / 2)
        self._draw()

    def _on_focus_in(self, _event=None) -> None:
        self._focused = True
        if self._showing_placeholder:
            self._showing_placeholder = False
            self.entry.delete(0, "end")
            self.entry.configure(fg=TEXT)
        self._draw()

    def _on_focus_out(self, _event=None) -> None:
        self._focused = False
        self._sync()
        if not self.entry.get():
            self._show_placeholder()
        self._draw()

    def _show_placeholder(self) -> None:
        if self._focused or not self._placeholder or self.entry.get():
            return
        self._showing_placeholder = True
        self.entry.insert(0, self._placeholder)
        self.entry.configure(fg=FAINT)

    def _sync(self) -> None:
        if not self._showing_placeholder:
            self._var.set(self.entry.get())

    def get(self) -> str:
        if self._showing_placeholder:
            return ""
        return self.entry.get()

    def set(self, value: Any) -> None:
        self._showing_placeholder = False
        self.entry.configure(fg=TEXT)
        self.entry.delete(0, "end")
        if value is not None:
            self.entry.insert(0, str(value))
        self._sync()

    def focus_set(self) -> None:  # noqa: A003 - Tk naming
        self.entry.focus_set()


class SearchEntry(_EntryField):
    """Поле поиска с иконкой, подсказкой и кнопкой очистки."""

    def __init__(self, parent, textvariable: tk.StringVar | None = None, width: int = 260,
                 placeholder: str = "Поиск…", bg: str = BG) -> None:
        self._reserve_right = 30
        super().__init__(parent, textvariable=textvariable, width=width, height=CONTROL_H,
                         placeholder=placeholder, icon="search", bg=bg)
        self.entry.bind("<KeyRelease>", self._on_key)
        self.entry.bind("<Escape>", lambda _e: self.clear())
        self.tag_bind("clear", "<Button-1>", lambda _e: self.clear())
        self.after(30, self._draw)

    def _on_key(self, _event=None) -> None:
        self._sync()
        self._draw()

    def _draw(self) -> None:
        super()._draw()
        try:
            w, h = int(self.cget("width")), int(self.cget("height"))
        except tk.TclError:
            return
        if not self.get() or self._showing_placeholder:
            return
        before = set(self.find_all())
        cx, cy = w - 18, h / 2
        rounded_rect(self, cx - 9, cy - 9, cx + 9, cy + 9, 9, fill=BORDER, outline="")
        self.create_line(cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5, fill=TEXT, width=1.5,
                         capstyle="round")
        self.create_line(cx + 3.5, cy - 3.5, cx - 3.5, cy + 3.5, fill=TEXT, width=1.5,
                         capstyle="round")
        for item in self.find_all():
            if item not in before:
                self.addtag_withtag("chrome", item)
                self.addtag_withtag("clear", item)

    def set(self, value: Any) -> None:
        super().set(value)
        self._draw()

    def clear(self) -> None:
        self.set("")
        self.entry.focus_set()

    def bind_return(self, callback: Callable[[], None]) -> None:
        self.entry.bind("<Return>", lambda _e: callback())


class TextBox(_EntryField):
    """Обычное поле ввода для форм."""

    def __init__(self, parent, textvariable: tk.StringVar | None = None, width: int = 220,
                 placeholder: str = "", bg: str = BG) -> None:
        super().__init__(parent, textvariable=textvariable, width=width, height=CONTROL_H,
                         placeholder=placeholder, bg=bg)
        self.entry.bind("<KeyRelease>", lambda _e: self._sync())


# ----- выбор из списка ---------------------------------------------------

class Select(tk.Canvas):
    """Выпадающий список в стиле остальных полей.

    Список рисуется внутри того же окна, где стоит поле, поверх остального
    содержимого. Поэтому он обрезается границами окна и никогда из него не
    выходит: открывается вверх, если снизу мало места, и показывает меньше
    строк, если места не хватает даже так. Список закрывается кликом вне него,
    Esc, сменой значений или когда поле сдвинулось (например, при прокрутке).
    """

    ROW_H = 34
    PAD = 6
    MAX_ROWS = 8
    GUTTER = 30  # место справа под галочку текущего пункта
    MARGIN = 8   # отступ списка от краёв окна
    GAP = 4      # зазор между полем и списком

    def __init__(self, parent, values: Iterable[str] = (), variable: tk.StringVar | None = None,
                 command: Callable[[], None] | None = None, width: int = 170,
                 height: int = CONTROL_H, bg: str = BG, font: tuple | None = None) -> None:
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self._font = font or ui_font(0)
        self._values = list(values)
        self._var = variable if variable is not None else tk.StringVar()
        self._command = command or (lambda: None)
        self._hover = False
        self._focused = False
        self._enabled = True
        self._popup: tk.Canvas | None = None   # список внутри окна, None когда закрыт
        self._popup_box = (0, 0, 0, 0)         # его рамка в координатах экрана
        self._visible = 0                      # сколько строк видно сейчас
        self._window_geometry: tuple = ()      # положение и размер окна при открытии
        self._highlight = 0
        self._offset = 0
        if not self._var.get() and self._values:
            self._var.set(self._values[0])
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Down>", self._key_down)
        self.bind("<Up>", self._key_up)
        self.bind("<Return>", self._key_enter)
        self.bind("<KP_Enter>", self._key_enter)
        self.bind("<space>", self._key_enter)
        self.bind("<Escape>", self._key_escape)
        self.bind("<Tab>", lambda _e: self._close(refocus=False))
        # Поле сдвинулось (прокрутка, перестройка страницы): список больше не стоит под ним.
        self.bind("<Configure>", lambda _e: self._close(refocus=False), add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")
        top = self.winfo_toplevel()
        top.bind("<ButtonPress-1>", self._outside_press, add="+")
        top.bind("<Configure>", self._on_toplevel_configure, add="+")
        self._var.trace_add("write", lambda *_: self._safe_draw())
        self._draw()

    # ----- рисование поля -------------------------------------------------

    def _draw(self) -> None:
        self.delete("all")
        w, h = int(self.cget("width")), int(self.cget("height"))
        active = self._popup is not None or self._focused
        if active:
            outline = ACCENT
        else:
            outline = BORDER_HOVER if self._hover and self._enabled else BORDER
        rounded_rect(self, 1, 1, w - 1, h - 1, 10, fill=FIELD, outline=outline, width=1)
        text = ellipsize(self._var.get(), self._font, w - 44)
        self.create_text(14, h / 2 + 0.5, text=text, fill=TEXT if self._enabled else FAINT,
                         font=self._font, anchor="w")
        draw_icon(self, "chevron-down", w - 17, h / 2, 14, MUTED if self._enabled else FAINT, 1.6)

    def _safe_draw(self) -> None:
        try:
            self._draw()
        except tk.TclError:
            pass

    def _enter(self, _event=None) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _set_focus(self, value: bool) -> None:
        self._focused = value
        self._safe_draw()

    # ----- клавиатура и мышь на поле ----------------------------------------

    def _on_press(self, _event=None) -> None:
        self.focus_set()
        if not self._enabled:
            return
        if self._popup is not None:
            self._close(refocus=False)
        else:
            self._open()

    def _key_down(self, _event=None) -> str:
        if self._popup is None:
            self._open()
        else:
            self._move(1)
        return "break"

    def _key_up(self, _event=None) -> str:
        if self._popup is None:
            self._open()
        else:
            self._move(-1)
        return "break"

    def _key_enter(self, _event=None) -> str:
        if self._popup is None:
            self._open()
        else:
            self._choose(self._highlight)
        return "break"

    def _key_escape(self, _event=None) -> str | None:
        if self._popup is None:
            return None  # окно (диалог) может обработать Esc само
        self._close()
        return "break"

    # ----- всплывающий список ----------------------------------------------

    def _open(self) -> None:
        if self._popup is not None or not self._enabled or not self._values:
            return
        top = self.winfo_toplevel()
        tw, th = top.winfo_width(), top.winfo_height()
        if tw <= 1 or th <= 1:
            return  # окно ещё не показано: нечего вписывать
        self.focus_set()
        values = self._values
        current = self._var.get()
        self._highlight = values.index(current) if current in values else 0

        m, gap = self.MARGIN, self.GAP
        left = self.winfo_rootx() - top.winfo_rootx()
        field_top = self.winfo_rooty() - top.winfo_rooty()
        field_bottom = field_top + self.winfo_height()
        below = th - m - (field_bottom + gap)
        above = field_top - gap - m
        want = min(len(values), self.MAX_ROWS)

        def rows_in(space: float) -> int:
            return max(0, int(space - 2 * self.PAD) // self.ROW_H)

        if rows_in(below) >= want or below >= above:
            side, room = "below", below
        else:
            side, room = "above", above
        rows = max(1, min(want, rows_in(room)))
        height = rows * self.ROW_H + 2 * self.PAD

        font = font_obj(self._font)
        longest = max(font.measure(value) for value in values)
        width = max(self.winfo_width(), longest + 2 * self.PAD + 12 + self.GUTTER + 4)
        width = min(width, tw - 2 * m)
        x = min(max(m, left), tw - width - m)
        y = field_bottom + gap if side == "below" else field_top - gap - height

        self._visible = rows
        self._offset = self._visible_offset(self._highlight, 0)
        canvas = tk.Canvas(top, width=width, height=height, bg=self.cget("bg"),
                           highlightthickness=0, bd=0, cursor="hand2")
        canvas.place(x=x, y=y)
        top.tk.call("raise", str(canvas))  # поднять список над соседними виджетами окна
        self._popup = canvas
        self._popup_box = (top.winfo_rootx() + x, top.winfo_rooty() + y, width, height)
        self._window_geometry = self._geometry_of(top)
        canvas.bind("<ButtonPress-1>", lambda _e: "break")
        canvas.bind("<ButtonRelease-1>", self._popup_release)
        canvas.bind("<Motion>", self._popup_motion)
        canvas.bind("<Button-4>", lambda _e: self._popup_scroll(-1))
        canvas.bind("<Button-5>", lambda _e: self._popup_scroll(1))
        canvas.bind("<MouseWheel>", lambda e: self._popup_scroll(-1 if e.delta > 0 else 1))
        self._draw_popup()
        self._draw()

    def _visible_offset(self, highlight: int, offset: int) -> int:
        if highlight < offset:
            return highlight
        if highlight >= offset + self._visible:
            return highlight - self._visible + 1
        return offset

    def _draw_popup(self) -> None:
        canvas = self._popup
        if canvas is None:
            return
        try:
            canvas.delete("all")
        except tk.TclError:
            return
        _x, _y, w, h = self._popup_box
        rounded_rect(canvas, 1, 1, w - 1, h - 1, 12, fill=SURFACE_2, outline=BORDER_HOVER, width=1)

        total = len(self._values)
        visible = self._visible
        current = self._var.get()
        for row in range(visible):
            index = self._offset + row
            if index >= total:
                break
            y0 = self.PAD + row * self.ROW_H
            if index == self._highlight:
                rounded_rect(canvas, self.PAD, y0, w - self.PAD - 4, y0 + self.ROW_H, 8,
                             fill=ACCENT_SOFT, outline="")
            label = ellipsize(self._values[index], self._font, w - 2 * self.PAD - 12 - self.GUTTER)
            canvas.create_text(self.PAD + 12, y0 + self.ROW_H / 2, text=label, fill=TEXT,
                               font=self._font, anchor="w")
            if self._values[index] == current:
                draw_icon(canvas, "check", w - self.PAD - 14, y0 + self.ROW_H / 2, 14, ACCENT, 1.8)

        if total > visible:
            track = h - 2 * self.PAD
            thumb = max(24.0, track * visible / total)
            top_y = self.PAD + (track - thumb) * self._offset / (total - visible)
            rounded_rect(canvas, w - 5, top_y, w - 2, top_y + thumb, 2, fill=BORDER_HOVER, outline="")

    def _inside(self, event) -> bool:
        x, y, w, h = self._popup_box
        return x <= event.x_root < x + w and y <= event.y_root < y + h

    def _row_at(self, event) -> int | None:
        _x, y, _w, _h = self._popup_box
        row = int((event.y_root - y - self.PAD) // self.ROW_H)
        index = self._offset + row
        if 0 <= row < self._visible and index < len(self._values):
            return index
        return None

    def _popup_release(self, event) -> None:
        if self._inside(event):
            index = self._row_at(event)
            if index is not None:
                self._choose(index)

    def _popup_motion(self, event) -> None:
        if not self._inside(event):
            return
        index = self._row_at(event)
        if index is not None and index != self._highlight:
            self._highlight = index
            self._draw_popup()

    def _popup_scroll(self, step: int) -> None:
        total = len(self._values)
        if total <= self._visible:
            return
        self._offset = max(0, min(total - self._visible, self._offset + step))
        self._draw_popup()

    def _move(self, step: int) -> None:
        if not self._values:
            return
        self._highlight = min(max(0, self._highlight + step), len(self._values) - 1)
        self._offset = self._visible_offset(self._highlight, self._offset)
        self._draw_popup()

    def _choose(self, index: int) -> None:
        if not 0 <= index < len(self._values):
            return
        value = self._values[index]
        self._close()
        self._var.set(value)
        self._command()

    def _close(self, refocus: bool = True) -> None:
        canvas = self._popup
        if canvas is None:
            return
        self._popup = None
        try:
            canvas.destroy()
        except tk.TclError:
            pass
        if refocus:
            try:
                self.focus_set()
            except tk.TclError:
                pass
        self._safe_draw()

    def _outside_press(self, event) -> None:
        # Окно получает все нажатия своих виджетов: нажатие вне списка его закрывает.
        if self._popup is None:
            return
        widget = str(event.widget)
        if widget in (str(self), str(self._popup)):
            return
        self._close(refocus=False)

    @staticmethod
    def _geometry_of(top) -> tuple:
        return (top.winfo_rootx(), top.winfo_rooty(), top.winfo_width(), top.winfo_height())

    def _on_toplevel_configure(self, _event=None) -> None:
        # Окно приходит с Configure и без реального сдвига (первое обновление после открытия),
        # поэтому закрываем список только если окно действительно сменило положение или размер.
        if self._popup is None:
            return
        if self._geometry_of(self.winfo_toplevel()) != self._window_geometry:
            self._close(refocus=False)

    def _on_destroy(self, _event=None) -> None:
        self._close(refocus=False)

    # ----- программный API -------------------------------------------------

    def set_values(self, values: Iterable[str]) -> None:
        self._close(refocus=False)
        self._values = list(values)
        if self._var.get() not in self._values and self._values:
            self._var.set(self._values[0])
        self._draw()

    def set(self, value: Any) -> None:
        self._var.set("" if value is None else str(value))

    def get(self) -> str:
        return self._var.get()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self._close(refocus=False)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def state(self, flags: Iterable[str] | None = None) -> None:
        for flag in flags or ():
            self.set_enabled(not flag.startswith("!"))


# ----- переключатель и чипы ---------------------------------------------

class Switch(tk.Canvas):
    """Pill-переключатель, связанный с BooleanVar."""

    WIDTH = 42
    HEIGHT = 24
    PAD = 3

    def __init__(self, parent, variable: tk.BooleanVar, command: Callable[[], None] | None = None,
                 bg: str = BG) -> None:
        super().__init__(parent, width=self.WIDTH, height=self.HEIGHT, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._var = variable
        self._command = command
        self._hover = False
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        variable.trace_add("write", lambda *_: self._safe_draw())
        self._draw()

    def _toggle(self, _event=None) -> None:
        self._var.set(not bool(self._var.get()))
        if self._command is not None:
            self._command()

    def _set_hover(self, value: bool) -> None:
        self._hover = value
        self._draw()

    def _safe_draw(self) -> None:
        try:
            self._draw()
        except tk.TclError:
            pass

    def _draw(self) -> None:
        self.delete("all")
        on = bool(self._var.get())
        w, h, pad = self.WIDTH, self.HEIGHT, self.PAD
        if on:
            track = ACCENT_HOVER if self._hover else ACCENT
        else:
            track = BORDER_HOVER if self._hover else FIELD
        rounded_rect(self, 1, 1, w - 1, h - 1, h / 2, fill=track,
                     outline="" if on else BORDER, width=1)
        d = h - 2 * pad - 2
        x = w - pad - d - 1 if on else pad + 1
        y = (h - d) / 2
        self.create_oval(x, y, x + d, y + d, fill="#ffffff", outline="")


CHIP_PAD = 28


def chip_width(labels: Iterable[str], limit: int | None = None) -> int:
    """Одна ширина для всех «таблеток» группы: по самой длинной подписи.

    ``limit`` не даёт группе выйти за свою колонку (две колонки в ряд).
    """
    font = ui_font(-1)
    width = max(font_obj(font).measure(text) for text in labels) + CHIP_PAD
    return min(width, limit) if limit else width


class Chip(tk.Canvas):
    """Выбираемая «таблетка» для фильтров."""

    HEIGHT = 29

    def __init__(self, parent, text: str, is_on: Callable[[], bool], on_click: Callable[[], None],
                 bg: str = PANEL, width: int | None = None) -> None:
        self._font = ui_font(-1)
        if width is None:
            width = font_obj(self._font).measure(text) + CHIP_PAD
        super().__init__(parent, width=width, height=self.HEIGHT, bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self._text = text
        self._is_on = is_on
        self._on_click = on_click
        self._base = bg
        self._hover = False
        self.bind("<Button-1>", self._clicked)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.refresh()

    def _clicked(self, _event=None) -> None:
        self._on_click()
        self.refresh()

    def _enter(self, _event=None) -> None:
        self._hover = True
        self.refresh()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self.refresh()

    def refresh(self) -> None:
        try:
            self.delete("all")
            w, h = int(self.cget("width")), self.HEIGHT
            on = bool(self._is_on())
            if on:
                fill, fg, outline = ACCENT, ACCENT_TEXT, ACCENT
            elif self._hover:
                fill, fg, outline = CARD_HOVER, TEXT, BORDER_HOVER
            else:
                fill, fg, outline = FIELD, MUTED, BORDER
            rounded_rect(self, 1, 1, w - 1, h - 1, 8, fill=fill, outline=outline, width=1)
            self.create_text(w / 2, h / 2 + 0.5, text=self._text, fill=fg, font=self._font,
                             anchor="center")
        except tk.TclError:
            pass

    def is_on(self) -> bool:
        return bool(self._is_on())


def bind_boolean_chips(variable: tk.BooleanVar, chips: list[Chip]) -> None:
    """Keep chips in sync when the variable changes from elsewhere."""
    variable.trace_add("write", lambda *_: [chip.refresh() for chip in chips])


def bind_choice_chips(variable: tk.StringVar, chips: list[Chip]) -> None:
    variable.trace_add("write", lambda *_: [chip.refresh() for chip in chips])


def make_choice_chip(parent, text: str, variable: tk.StringVar, value: str,
                     command: Callable[[], None] | None = None, bg: str = PANEL,
                     width: int | None = None) -> Chip:
    def is_on() -> bool:
        return variable.get() == value

    def click() -> None:
        variable.set(value)
        if command is not None:
            command()

    return Chip(parent, text, is_on, click, bg=bg, width=width)


def make_boolean_chip(parent, text: str, variable: tk.BooleanVar,
                      command: Callable[[], None] | None = None, bg: str = PANEL,
                      width: int | None = None) -> Chip:
    def click() -> None:
        variable.set(not bool(variable.get()))
        if command is not None:
            command()

    return Chip(parent, text, lambda: bool(variable.get()), click, bg=bg, width=width)


# ----- прокрутка ---------------------------------------------------------

class SmoothScroller:
    """Eases a canvas' vertical scroll toward a target instead of jumping.

    Each wheel notch moves the target by PX_PER_NOTCH pixels; the view then
    glides there over a few frames, so repeated notches accumulate smoothly.
    """

    PX_PER_NOTCH = 96
    FRAME_MS = 16
    EASE = 0.28

    def __init__(self, canvas) -> None:
        self.canvas = canvas
        self._target: float | None = None
        self._job: str | None = None

    def _bounds(self):
        """Return (top, total, max_offset) from the scrollregion, or None."""
        region = self.canvas.cget("scrollregion")
        parts = region.split() if region else []
        if len(parts) != 4:
            return None
        top, bottom = float(parts[1]), float(parts[3])
        total = bottom - top
        max_offset = max(0.0, total - self.canvas.winfo_height())
        return top, total, max_offset

    def _position(self, top: float) -> float:
        return self.canvas.canvasy(0) - top

    def scroll(self, notches: float) -> None:
        bounds = self._bounds()
        if bounds is None:
            return
        top, _total, max_offset = bounds
        base = self._target if self._target is not None else self._position(top)
        self._target = min(max(base + notches * self.PX_PER_NOTCH, 0.0), max_offset)
        if self._job is None:
            self._step()

    def _step(self) -> None:
        self._job = None
        bounds = self._bounds()
        if bounds is None or self._target is None:
            self._target = None
            return
        top, total, max_offset = bounds
        self._target = min(max(self._target, 0.0), max_offset)
        here = self._position(top)
        distance = self._target - here
        new = self._target if abs(distance) < 0.5 else here + distance * self.EASE
        self._move_to(top, total, new)
        if abs(self._target - new) < 0.5:
            self._target = None
            return
        try:
            self._job = self.canvas.after(self.FRAME_MS, self._step)
        except tk.TclError:
            self._target = None

    def _move_to(self, top: float, total: float, offset: float) -> None:
        if total > 0:
            self.canvas.yview_moveto(offset / total)


def wheel_notches(event) -> float:
    """Wheel notches for an event: negative is up. Works for X11 buttons and MouseWheel."""
    if event.num == 4:
        return -1.0
    if event.num == 5:
        return 1.0
    delta = getattr(event, "delta", 0) or 0
    if not delta:
        return 0.0
    # Windows/macOS report multiples of 120; high-resolution wheels send small values.
    return max(-3.0, min(3.0, -delta / 120.0))


def scroll_target(widget):
    """Nearest ancestor canvas that actually scrolls (has a scrollregion)."""
    current = widget
    while current is not None:
        if isinstance(current, tk.Canvas) and current.cget("scrollregion"):
            return current
        current = getattr(current, "master", None)
    return None


def install_global_wheel(root) -> None:
    """One handler for the whole window, so every widget scrolls the area under the pointer.

    Per-widget bindings missed cards that were created later and fired twice when nested.
    """
    def on_wheel(event) -> None:
        notches = wheel_notches(event)
        if not notches:
            return
        target = scroll_target(event.widget)
        if target is not None:
            smooth_wheel(target, notches)

    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.bind_all(sequence, on_wheel, add="+")


def smooth_wheel(canvas, notches: float) -> None:
    """Scroll *canvas* by *notches* wheel steps with easing (one scroller per canvas)."""
    scroller = getattr(canvas, "_smooth_scroller", None)
    if scroller is None:
        scroller = SmoothScroller(canvas)
        canvas._smooth_scroller = scroller
    scroller.scroll(notches)


class _ThinScrollbar(tk.Canvas):
    """Тонкий скруглённый ползунок вместо системного скроллбара."""

    def __init__(self, parent, command: Callable[..., None], bg: str = BG, width: int = 10) -> None:
        super().__init__(parent, width=width, bg=bg, highlightthickness=0, bd=0)
        self._command = command
        self._first = 0.0
        self._last = 1.0
        self._drag_start: tuple[float, float] | None = None
        self._hover = False
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def set(self, first: float | str, last: float | str) -> None:
        try:
            self._first = float(first)
            self._last = float(last)
        except (TypeError, ValueError):
            return
        self._draw()

    def _geometry(self) -> tuple[float, float]:
        h = max(1, self.winfo_height())
        y1 = self._first * h
        y2 = self._last * h
        minimum = 34
        if y2 - y1 < minimum:
            middle = (y1 + y2) / 2
            y1 = max(0, middle - minimum / 2)
            y2 = min(h, y1 + minimum)
        return y1, y2

    def _draw(self) -> None:
        self.delete("all")
        if self._last - self._first >= 0.999:
            return
        y1, y2 = self._geometry()
        colour = MUTED if self._hover or self._drag_start else BORDER_HOVER
        rounded_rect(self, 3, y1 + 1, 7, y2 - 1, 2, fill=colour, outline="")

    def _enter(self, _event=None) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _press(self, event) -> None:
        y1, y2 = self._geometry()
        if y1 <= event.y <= y2:
            self._drag_start = (event.y, self._first)
        else:
            fraction = event.y / max(1, self.winfo_height())
            self._command("moveto", max(0.0, min(1.0, fraction - (self._last - self._first) / 2)))
        self._draw()

    def _drag(self, event) -> None:
        if self._drag_start is None:
            return
        start_y, start_first = self._drag_start
        fraction = (event.y - start_y) / max(1, self.winfo_height())
        self._command("moveto", max(0.0, min(1.0, start_first + fraction)))
        self._draw()

    def _release(self, _event=None) -> None:
        self._drag_start = None
        self._draw()


class ScrollArea(tk.Frame):
    """Прокручиваемая область с тонким ползунком.

    Ползунок появляется только когда содержимое выше области.  Содержимое
    добавляется в ``inner``; сама область пакуется вызывающим кодом.
    """

    def __init__(self, parent, bg: str = BG, on_canvas_resize: Callable[[object], None] | None = None,
                 padx: int = 0) -> None:
        super().__init__(parent, bg=bg)
        self._on_canvas_resize = on_canvas_resize
        self._scroll_shown = False
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.scroll = _ThinScrollbar(self, command=self.canvas.yview, bg=bg)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.window_id = self.canvas.create_window((padx, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_content)
        self.canvas.bind("<Configure>", self._on_canvas)

    def wheel(self, event, step: int | None = None) -> None:
        if step is None:
            step = -3 if event.delta > 0 else 3
        smooth_wheel(self.canvas, step / 3)

    def bind_wheel(self, widget) -> None:
        """Колесо мыши над любым дочерним элементом прокручивает область."""
        widget.bind("<MouseWheel>", lambda e: self.wheel(e))
        widget.bind("<Button-4>", lambda e: self.wheel(e, -3))
        widget.bind("<Button-5>", lambda e: self.wheel(e, 3))
        for child in widget.winfo_children():
            self.bind_wheel(child)

    def _on_content(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._update_scrollbar()

    def _on_canvas(self, event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)
        self._update_scrollbar()
        if self._on_canvas_resize is not None:
            self._on_canvas_resize(event)

    def _update_scrollbar(self) -> None:
        try:
            content = self.inner.winfo_reqheight()
            visible = self.canvas.winfo_height()
        except tk.TclError:
            return
        need = visible > 1 and content > visible
        if need and not self._scroll_shown:
            self.scroll.pack(side="right", fill="y", padx=(0, 4), before=self.canvas)
            self._scroll_shown = True
        elif not need and self._scroll_shown:
            self.scroll.pack_forget()
            self._scroll_shown = False
            self.canvas.yview_moveto(0)


def hairline(parent, bg: str = BORDER, padx: int = 0) -> tk.Frame:
    """Тонкая линия-разделитель."""
    line = tk.Frame(parent, bg=bg, height=1)
    line.pack(fill="x", padx=padx)
    return line


def section_label(parent, text: str, bg: str = BG) -> tk.Label:
    """Маленький приглушённый заголовок секции."""
    return tk.Label(parent, text=text.upper(), bg=bg, fg=FAINT, font=ui_font(-2, True),
                    anchor="w")
