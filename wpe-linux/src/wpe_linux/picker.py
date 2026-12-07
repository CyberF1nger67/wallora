"""Графический выбор обоев поверх демона wpe-linux (Tkinter).

Интерфейс намеренно тихий и минималистичный: тёмный нейтральный фон,
одна акцентная краска, скруглённые карточки без рамок и крупные превью.
Всё общение с демоном идёт через IPC, поэтому выбор обоев совпадает с
`wpe-linux apply`.

Запуск: `wpe-linux picker`. Миниатюры JPG требуют Pillow (python3-pillow).
"""

from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from collections import deque
from pathlib import Path
from typing import Any, Callable

from .pickerlogic import (
    TYPE_NAMES,
    parse_field,
    plain_text,
    property_field,
    card_key as _card_key,
    display_choices,
    display_label,
    filter_entries,
    short,
)
from .settings_schema import (
    GROUPS,
    MODE_HINTS,
    MODE_LABELS,
    SETTINGS_NOTE,
    STEAM_NOTE,
    STEAM_PAGE,
    detect_mode,
)
from .widgets import (
    ACCENT,
    install_global_wheel,
    smooth_wheel,
    ACCENT_SOFT,
    ACCENT_TEXT,
    BG,
    BORDER,
    BORDER_HOVER,
    CARD_HOVER,
    DANGER,
    FAINT,
    FIELD,
    GOOD,
    MUTED,
    SURFACE,
    SURFACE_2,
    TEXT,
    BUTTON_GAP,
    Button,
    chip_width,
    IconButton,
    ScrollArea,
    SearchEntry,
    Select,
    Switch,
    TextBox,
    bind_boolean_chips,
    bind_choice_chips,
    ellipsize,
    font_obj,
    hairline,
    make_boolean_chip,
    make_choice_chip,
    rounded_rect,
    section_label,
    ui_font,
)

# Совместимость со старыми именами палитры.
CARD_W = 238
THUMB_H = 134
CAPTION_H = 54
CARD_H = THUMB_H + CAPTION_H
GAP = 18
SIDEBAR_W = 332
PREVIEW_W = 286
PREVIEW_H = 161

def _image_key(kind: str, path: str | None) -> tuple:
    try:
        stamp = Path(path).stat().st_mtime_ns if path else 0
    except OSError:
        stamp = 0
    return (kind, path, stamp)


def fit_text(text: str, font: tuple, max_px: int) -> str:
    """Обрезает строку по реальной ширине шрифта."""
    return ellipsize(text, font, max_px)


def preview_backend_available() -> bool:
    """Есть ли чем декодировать JPG: Pillow или GdkPixbuf (из PyGObject)."""
    return pixbuf_module() is not None or pillow_module() is not None


def pillow_module():
    try:
        from PIL import Image, ImageDraw, ImageOps, ImageTk  # type: ignore[import-not-found]
    except ImportError:
        return None
    return Image, ImageOps, ImageTk, ImageDraw


def pixbuf_module():
    try:
        import gi  # type: ignore[import-not-found]

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf  # type: ignore[import-not-found]
    except (ImportError, ValueError):
        return None
    return GdkPixbuf


def _rounded_mask(image, radius: int):
    modules = pillow_module()
    if modules is None or radius <= 0:
        return image
    _Image, _ImageOps, _ImageTk, ImageDraw = modules
    mask = _Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.size[0] - 1, image.size[1] - 1),
                                           radius=radius, fill=255)
    image = image.convert("RGBA")
    image.putalpha(mask)
    return image


def _load_with_pillow(path: str, size: tuple[int, int], fill: bool, radius: int = 0):
    modules = pillow_module()
    if modules is None:
        return None
    Image, ImageOps, ImageTk, _ImageDraw = modules
    try:
        with Image.open(path) as source:
            # JPEG can be decoded straight at a reduced size, which is several times
            # faster than decoding a full-size preview just to shrink it.
            source.draft("RGB", (size[0] * 2, size[1] * 2))
            image = source.convert("RGB")
        if fill:
            image = ImageOps.fit(image, size, Image.LANCZOS)
        else:
            image.thumbnail(size, Image.LANCZOS)
        image = _rounded_mask(image, radius)
        return ImageTk.PhotoImage(image)
    except (OSError, ValueError):
        return None


def _load_with_pixbuf(path: str, size: tuple[int, int], fill: bool):
    """GdkPixbuf читает JPG, PNG, GIF и WebP и не требует Pillow."""
    import base64

    import tkinter as tk

    GdkPixbuf = pixbuf_module()
    if GdkPixbuf is None:
        return None
    try:
        source = GdkPixbuf.Pixbuf.new_from_file(path)
    except Exception:  # GLib.Error для битых или неизвестных файлов
        return None
    target_w, target_h = size
    src_w, src_h = source.get_width(), source.get_height()
    if src_w <= 0 or src_h <= 0:
        return None
    interp = GdkPixbuf.InterpType.BILINEAR
    if fill:
        scale = max(target_w / src_w, target_h / src_h)
        scaled_w = max(target_w, round(src_w * scale))
        scaled_h = max(target_h, round(src_h * scale))
        scaled = source.scale_simple(scaled_w, scaled_h, interp)
        left = (scaled_w - target_w) // 2
        top = (scaled_h - target_h) // 2
        result = scaled.new_subpixbuf(left, top, target_w, target_h)
    else:
        scale = min(target_w / src_w, target_h / src_h)
        result = source.scale_simple(max(1, round(src_w * scale)), max(1, round(src_h * scale)), interp)
    ok, data = result.save_to_bufferv("png", [], [])
    if not ok:
        return None
    return tk.PhotoImage(data=base64.b64encode(bytes(data)).decode("ascii"))


def load_image(path: str | None, size: tuple[int, int], fill: bool, radius: int = 0):
    """Tk PhotoImage для превью или None.

    fill=True обрезает изображение под точный размер, fill=False вписывает
    с сохранением пропорций.  radius скругляет углы (нужен Pillow).
    """
    if not path or not Path(path).is_file():
        return None
    image = _load_with_pillow(str(path), size, fill, radius)
    if image is None:
        image = _load_with_pixbuf(str(path), size, fill)
    if image is None and not fill and Path(path).suffix.lower() in {".png", ".gif"}:
        import tkinter as tk

        try:
            image = tk.PhotoImage(file=str(path))
        except tk.TclError:
            return None
    return image


def apply_dark_theme(root) -> None:
    """Базовая тёмная тема для немногочисленных системных элементов."""
    from tkinter import ttk

    root.configure(bg=BG)
    root.option_add("*Menu.background", SURFACE_2)
    root.option_add("*Menu.foreground", TEXT)
    root.option_add("*Menu.activeBackground", ACCENT_SOFT)
    root.option_add("*Menu.activeForeground", TEXT)
    root.option_add("*Menu.borderWidth", 0)
    root.option_add("*TCombobox*Listbox.background", SURFACE_2)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", ACCENT_TEXT)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(".", background=BG, foreground=TEXT, bordercolor=BORDER, lightcolor=SURFACE_2,
                    darkcolor=SURFACE_2, troughcolor=FIELD, focuscolor=ACCENT, font=ui_font())
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Vertical.TScrollbar", background=BORDER, troughcolor=BG, arrowcolor=MUTED,
                    borderwidth=0)
    style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
                    borderwidth=0, padding=6)
    style.configure("TSpinbox", fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
                    arrowcolor=MUTED, borderwidth=0, padding=4)
    style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                    arrowcolor=MUTED, borderwidth=0, padding=5)


# ----- формы -------------------------------------------------------------

class FieldForm:
    """Набор полей формы; умеет собрать значения обратно в словарь."""

    def __init__(self) -> None:
        self.fields: list[tuple[str, str, Any, Any]] = []

    def add(self, page, row: int, key: str, label: str, kind: str, extra: Any, value: Any,
            stacked: bool = False) -> None:
        """Добавляет одно поле. stacked=True ставит подпись над контролом."""
        import tkinter as tk

        page_bg = page.cget("bg")
        holder = tk.Frame(page, bg=page_bg)
        holder.grid(row=row, column=0, sticky="ew", padx=0, pady=0)
        holder.columnconfigure(0, weight=1)

        if kind == "bool":
            var = tk.BooleanVar(value=bool(value))
            widget: Any = Switch(holder, variable=var, bg=page_bg)
            control: Any = var
            if stacked:
                tk.Label(holder, text=label, bg=page_bg, fg=TEXT, font=ui_font(0),
                         wraplength=280, justify="left", anchor="w").grid(
                    row=0, column=0, sticky="w", pady=(10, 4)
                )
                widget.grid(row=1, column=0, sticky="w", pady=(0, 8))
            else:
                tk.Label(holder, text=label, bg=page_bg, fg=TEXT, font=ui_font(0),
                         wraplength=340, justify="left", anchor="w").grid(
                    row=0, column=0, sticky="w", pady=13
                )
                widget.grid(row=0, column=1, sticky="e", padx=(18, 0), pady=13)
        else:
            if kind == "int" or kind == "float":
                low = extra[0]
                var = tk.StringVar(value=str(value if value is not None else low))
                widget = TextBox(holder, textvariable=var, width=110, bg=page_bg)
                control = var
            elif kind == "choice":
                pairs = list(extra)
                labels = dict(pairs)
                current = labels.get(str(value), str(value) if value is not None else
                                     (pairs[0][1] if pairs else ""))
                var = tk.StringVar(value=current)
                widget = Select(holder, values=[text for _, text in pairs], variable=var,
                                width=200 if not stacked else 250, bg=page_bg)
                control = var
            else:
                var = tk.StringVar(value="" if value is None else str(value))
                widget = TextBox(holder, textvariable=var, width=220 if not stacked else 250,
                                 bg=page_bg)
                control = var

            if stacked:
                tk.Label(holder, text=label, bg=page_bg, fg=MUTED, font=ui_font(-1),
                         wraplength=280, justify="left", anchor="w").grid(
                    row=0, column=0, sticky="w", pady=(10, 4)
                )
                widget.grid(row=1, column=0, sticky="w", pady=(0, 9))
            else:
                tk.Label(holder, text=label, bg=page_bg, fg=TEXT, font=ui_font(0),
                         wraplength=340, justify="left", anchor="w").grid(
                    row=0, column=0, sticky="w", pady=13
                )
                widget.grid(row=0, column=1, sticky="e", padx=(18, 0), pady=13)
                tk.Frame(holder, bg=BORDER, height=1).grid(row=1, column=0, columnspan=2,
                                                           sticky="ew")

        self.fields.append((key, kind, control, extra))

    def set_value(self, key: str, value: Any) -> None:
        """Программно меняет значение поля (например, при выборе режима)."""
        for field_key, kind, control, extra in self.fields:
            if field_key != key:
                continue
            if kind == "choice":
                labels = dict(extra)
                control.set(labels.get(str(value), str(value)))
            elif kind == "bool":
                control.set(bool(value))
            else:
                control.set("" if value is None else str(value))
            return


    def values(self) -> dict[str, Any]:
        return {key: parse_field(kind, extra, control.get()) for key, kind, control, extra in self.fields}


# ----- карточки ----------------------------------------------------------

class WallpaperCard:
    """Карточка обоев, нарисованная на Canvas.

    Картинка скругляется, подпись живёт прямо под ней, а выбранное состояние
    показывает тонкое акцентное кольцо — без заливки всей карточки цветом.
    """

    def __init__(self, parent, entry: dict[str, Any], index: int, photo,
                 on_select: Callable[[int], None], on_open: Callable[[int], None],
                 on_wheel: Callable[..., None]) -> None:
        import tkinter as tk

        self._entry = entry
        self._index = index
        self._photo = photo
        self._selected = False
        self._hover = False
        self.canvas = tk.Canvas(parent, width=CARD_W, height=CARD_H, bg=BG,
                                highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.bind("<Button-1>", lambda _e: on_select(index))
        self.canvas.bind("<Double-Button-1>", lambda _e: on_open(index))
        self.canvas.bind("<Enter>", self._enter)
        self.canvas.bind("<Leave>", self._leave)
        self._draw()

    def widget(self):
        return self.canvas

    def set_photo(self, photo) -> None:
        self._photo = photo
        self._draw()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._draw()

    def _enter(self, _event=None) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        thumb_h = THUMB_H
        inset = 2
        x1, y1 = inset, inset
        x2, y2 = CARD_W - inset, thumb_h - inset
        radius = 11

        if self._photo is not None:
            c.create_image(x1, y1, image=self._photo, anchor="nw")
        else:
            rounded_rect(c, x1, y1, x2, y2, radius, fill=FIELD, outline="")
            c.create_text((x1 + x2) / 2, (y1 + y2) / 2, text="Нет превью", fill=FAINT,
                          font=ui_font(-1))

        if self._selected:
            rounded_rect(c, x1, y1, x2, y2, radius, fill="", outline=ACCENT, width=2)
            size = 22
            bx, by = x2 - size - 8, y1 + 8
            c.create_oval(bx, by, bx + size, by + size, fill=ACCENT, outline=ACCENT)
            c.create_line(bx + 6, by + 11, bx + 9.5, by + 15, bx + 16, by + 7,
                          fill=ACCENT_TEXT, width=2, capstyle="round", joinstyle="round")
        elif self._hover:
            rounded_rect(c, x1, y1, x2, y2, radius, fill="", outline=BORDER_HOVER, width=1)

        type_name = TYPE_NAMES.get(self._entry.get("type") or "", self._entry.get("type") or "")
        if type_name:
            badge_font = ui_font(-3, True)
            bw = font_obj(badge_font).measure(type_name.upper()) + 14
            rounded_rect(c, x1 + 8, y1 + 8, x1 + 8 + bw, y1 + 28, 6,
                         fill=BG, outline="")
            c.create_text(x1 + 8 + bw / 2, y1 + 18, text=type_name.upper(), fill=MUTED,
                          font=badge_font)

        title_font = ui_font(0, True)
        title = fit_text(self._entry.get("title") or "Без названия", title_font, CARD_W - 8)
        c.create_text(2, thumb_h + 11, text=title, fill=TEXT if (self._selected or self._hover) else TEXT,
                      font=title_font, anchor="nw")

        meta_bits = [type_name or "обои"]
        if self._entry.get("audio"):
            meta_bits.append("звук")
        if not self._entry.get("supported"):
            meta_bits.append("не поддерживается")
        meta_font = ui_font(-1)
        meta = fit_text("  ·  ".join(meta_bits), meta_font, CARD_W - 8)
        c.create_text(2, thumb_h + 33, text=meta, fill=MUTED if self._entry.get("supported") else FAINT,
                      font=meta_font, anchor="nw")


class StoreCard:
    """Карточка предмета Workshop с кнопкой загрузки."""

    HEIGHT = THUMB_H + 126

    def __init__(self, parent, item: dict[str, Any], on_download: Callable[[str], None],
                 on_wheel: Callable[..., None]) -> None:
        import tkinter as tk

        self._item = item
        self._id = item["id"]
        self._on_download = on_download
        self._photo = None
        self._status = ""
        self._status_color = MUTED
        self._installed = False
        self._hover = False
        self.canvas = tk.Canvas(parent, width=CARD_W, height=self.HEIGHT, bg=BG,
                                highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.bind("<Enter>", self._enter)
        self.canvas.bind("<Leave>", self._leave)
        self.canvas.tag_bind("download", "<Button-1>", lambda _e: self._download())
        self._draw()

    def widget(self):
        return self.canvas

    def set_photo(self, photo) -> None:
        self._photo = photo
        self._draw()

    def set_installed(self, installed: bool, pending: bool = False) -> None:
        self._installed = installed
        if installed:
            self._status, self._status_color = "✓ Уже в библиотеке", GOOD
        elif pending:
            self._status, self._status_color = "Скачивается в Steam…", ACCENT
        else:
            self._status, self._status_color = "", MUTED
        self._draw()

    def _download(self) -> None:
        if not self._installed:
            self._on_download(self._id)

    def _enter(self, _event=None) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        x1, y1 = 2, 2
        x2, y2 = CARD_W - 2, THUMB_H - 2
        radius = 11
        if self._photo is not None:
            c.create_image(x1, y1, image=self._photo, anchor="nw")
        else:
            rounded_rect(c, x1, y1, x2, y2, radius, fill=FIELD, outline="")
            c.create_text((x1 + x2) / 2, (y1 + y2) / 2, text="Загрузка превью…",
                          fill=FAINT, font=ui_font(-1))
        if self._hover:
            rounded_rect(c, x1, y1, x2, y2, radius, fill="", outline=BORDER_HOVER, width=1)

        title_font = ui_font(0, True)
        title = self._item["title"]
        if len(title) > 56:
            title = title[:55] + "…"
        c.create_text(2, THUMB_H + 11, text=title, fill=TEXT, font=title_font,
                      anchor="nw", width=CARD_W - 8)

        bits = [f"{self._item['subscriptions']:,} подписок".replace(",", " ")]
        if self._item.get("tags"):
            bits.append(" · ".join(self._item["tags"][:2]))
        c.create_text(2, THUMB_H + 54, text="  ·  ".join(bits), fill=MUTED,
                      font=ui_font(-1), anchor="nw", width=CARD_W - 8)

        if self._status:
            c.create_text(2, THUMB_H + 76, text=self._status, fill=self._status_color,
                          font=ui_font(-1), anchor="nw")

        button_font = ui_font(0, True)
        bx1, by1 = 2, self.HEIGHT - 34
        bx2, by2 = CARD_W - 2, self.HEIGHT - 2
        if self._installed:
            fill, fg, outline = FIELD, GOOD, BORDER
        else:
            fill = ACCENT_SOFT if not self._hover else "#1b3050"
            fg, outline = ACCENT, "#20395f"
        rounded_rect(c, bx1, by1, bx2, by2, 9, fill=fill, outline=outline, width=1,
                     tags="download")
        c.create_text((bx1 + bx2) / 2, (by1 + by2) / 2 + 0.5,
                      text="В библиотеке" if self._installed else "Скачать",
                      fill=fg, font=button_font, tags="download")


# ----- диалоги -----------------------------------------------------------

class DialogBase:
    """Общая рамка для окон настроек: заголовок, содержимое, футер."""

    def __init__(self, parent, title: str, subtitle: str = "",
                 width: int = 880, height: int = 640) -> None:
        import tkinter as tk

        self.window = tk.Toplevel(parent, bg=BG)
        self.window.title(title)
        self.window.transient(parent)
        self.window.geometry(f"{width}x{height}")
        self.window.minsize(820, 540)
        try:
            self.window.transient(parent)
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            self.window.geometry(f"{width}x{height}+{px + max(0, (pw - width) // 2)}+{py + max(0, (ph - height) // 2)}")
        except tk.TclError:
            pass
        self.window.configure(bg=BG)

        header = tk.Frame(self.window, bg=BG, padx=28, pady=20)
        header.pack(fill="x")
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left", fill="x", expand=True)
        tk.Label(titles, text=title, bg=BG, fg=TEXT, font=ui_font(4, True), anchor="w").pack(fill="x")
        if subtitle:
            tk.Label(titles, text=subtitle, bg=BG, fg=MUTED, font=ui_font(-1), anchor="w").pack(
                fill="x", pady=(4, 0)
            )
        IconButton(header, "close", command=self.window.destroy, bg=BG).pack(side="right")
        hairline(self.window)
        self.body = tk.Frame(self.window, bg=BG)
        self.body.pack(fill="both", expand=True)
        hairline(self.window)
        self.footer = tk.Frame(self.window, bg=BG, padx=28, pady=16)
        self.footer.pack(fill="x")

    def add_footer_button(self, text: str, command, accent: bool = False,
                          side: str = "right") -> Button:
        variant = "primary" if accent else "secondary"
        button = Button(self.footer, text=text, command=command, variant=variant, bg=BG)
        button.pack(side=side, padx=(8, 0) if side == "right" else (0, 8))
        return button


class _NavRow(tk.Frame):
    """Строка боковой навигации в настройках."""

    def __init__(self, parent, text: str, command: Callable[[], None]) -> None:
        import tkinter as tk

        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self._base = SURFACE
        self._selected = False
        self._bar = tk.Frame(self, bg=SURFACE, width=3)
        self._bar.pack(side="left", fill="y")
        self._label = tk.Label(self, text=text, bg=SURFACE, fg=MUTED, font=ui_font(0),
                               anchor="w", padx=14, pady=9)
        self._label.pack(side="left", fill="x", expand=True)
        for widget in (self, self._bar, self._label):
            widget.bind("<Button-1>", lambda _e: command())
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)

    def _enter(self, _event=None) -> None:
        if not self._selected:
            self.configure(bg=CARD_HOVER)
            self._label.configure(bg=CARD_HOVER, fg=TEXT)

    def _leave(self, _event=None) -> None:
        if not self._selected:
            self.configure(bg=self._base)
            self._label.configure(bg=self._base, fg=MUTED)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        bg = CARD_HOVER if selected else self._base
        self.configure(bg=bg)
        self._bar.configure(bg=ACCENT if selected else self._base)
        self._label.configure(bg=bg, fg=TEXT if selected else MUTED,
                              font=ui_font(0, True) if selected else ui_font(0))


class GlobalSettingsDialog(DialogBase):
    """Общие настройки: действуют на все обои сразу."""

    def __init__(self, parent, request: Callable[..., dict], current: dict[str, Any], on_saved,
                 on_steam_key: Callable[[], None] | None = None) -> None:
        super().__init__(parent, "Настройки", "Общие параметры для всех обоев")
        import tkinter as tk

        self._request = request
        self._on_saved = on_saved
        self._on_steam_key = on_steam_key
        self._form = FieldForm()
        self._mode_labels = dict(MODE_LABELS)
        self._mode_codes = {label: code for code, label in MODE_LABELS}
        self._pages: dict[str, Any] = {}
        self._rows: dict[str, _NavRow] = {}

        body = self.body
        rail = tk.Frame(body, bg=SURFACE, width=220)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        rail_top = tk.Frame(rail, bg=SURFACE, padx=18, pady=18)
        rail_top.pack(fill="x")
        tk.Label(rail_top, text="РАЗДЕЛЫ", bg=SURFACE, fg=FAINT, font=ui_font(-2, True),
                 anchor="w").pack(fill="x")
        nav = tk.Frame(rail, bg=SURFACE)
        nav.pack(fill="x", pady=(2, 0))

        content = tk.Frame(body, bg=BG)
        content.pack(side="left", fill="both", expand=True)

        pages = [("mode", "Режим")] + [(title, title) for title, _rows in GROUPS] + [(STEAM_PAGE, "Steam")]
        for key, label in pages:
            row = _NavRow(nav, label, lambda k=key: self._show(k))
            row.pack(fill="x")
            self._rows[key] = row
            note = STEAM_NOTE if key == STEAM_PAGE else SETTINGS_NOTE
            page = self._make_page(content, key, label, note)
            self._pages[key] = page

        mode_page = self._pages["mode"]
        inner = mode_page._inner  # type: ignore[attr-defined]
        tk.Label(inner, text="Режим производительности", bg=BG, fg=TEXT, font=ui_font(0, True),
                 anchor="w").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self._mode_var = tk.StringVar()
        self._mode_box = Select(inner, values=[label for _, label in MODE_LABELS],
                                variable=self._mode_var, width=260, bg=BG)
        self._mode_box.grid(row=1, column=0, sticky="w")
        self._mode_hint = tk.Label(inner, text="", bg=BG, fg=MUTED, font=ui_font(-1),
                                   wraplength=470, justify="left", anchor="w")
        self._mode_hint.grid(row=2, column=0, sticky="w", pady=(14, 0))
        self._mode_var.trace_add("write", lambda *_: self._on_mode_selected())

        for title, rows in GROUPS:
            page = self._pages[title]
            inner = page._inner  # type: ignore[attr-defined]
            for index, (key, label, kind, extra) in enumerate(rows):
                self._form.add(inner, index, key, label, kind, extra, current.get(key))

        self._build_steam_page(self._pages[STEAM_PAGE]._inner)  # type: ignore[attr-defined]

        mode = detect_mode(current)
        self._mode_var.set(self._mode_labels[mode])
        self._mode_hint.configure(text=MODE_HINTS[mode])
        self._show("mode")

        self.add_footer_button("Сохранить", self._save, accent=True)
        self.add_footer_button("Отмена", self.window.destroy)
        self.window.bind("<Escape>", lambda _e: self.window.destroy())

    def _make_page(self, content, key: str, title: str, note: str = SETTINGS_NOTE):
        import tkinter as tk

        page = tk.Frame(content, bg=BG)
        head = tk.Frame(page, bg=BG, padx=28, pady=22)
        head.pack(fill="x")
        tk.Label(head, text=title, bg=BG, fg=TEXT, font=ui_font(2, True), anchor="w").pack(fill="x")
        tk.Label(head, text=note, bg=BG, fg=MUTED,
                 font=ui_font(-1), anchor="w").pack(fill="x", pady=(3, 0))
        scroll = ScrollArea(page, bg=BG)
        scroll.pack(fill="both", expand=True, padx=(28, 12), pady=(4, 12))
        inner = tk.Frame(scroll.inner, bg=BG)
        inner.pack(fill="x", expand=True)
        inner.columnconfigure(0, weight=1)
        scroll.bind_wheel(inner)
        page._inner = inner  # type: ignore[attr-defined]
        page._scroll = scroll  # type: ignore[attr-defined]
        return page

    def _show(self, key: str) -> None:
        for page in self._pages.values():
            page.pack_forget()
        self._pages[key].pack(fill="both", expand=True)
        for row_key, row in self._rows.items():
            row.set_selected(row_key == key)

    # ----- раздел Steam: ключ Steam Web API ----------------------------------

    def _build_steam_page(self, inner) -> None:
        import queue
        import tkinter as tk
        import webbrowser

        from . import workshop_store as store

        self._store = store
        self._steam_queue: queue.Queue = queue.Queue()
        self._steam_busy = False

        tk.Label(inner, text="Ключ Steam Web API", bg=BG, fg=TEXT, font=ui_font(0, True),
                 anchor="w").grid(row=0, column=0, sticky="w")
        hint = ("Нужен, чтобы в приложении работал магазин Workshop. Ключ бесплатный и привязан "
                "к вашему аккаунту Steam: получите его на steamcommunity.com/dev/apikey, войдя "
                "в Steam. Ключ хранится только на этом компьютере.")
        tk.Label(inner, text=hint, bg=BG, fg=MUTED, font=ui_font(-1), wraplength=470,
                 justify="left", anchor="w").grid(row=1, column=0, sticky="w", pady=(4, 14))

        self._steam_state = tk.Label(inner, text="", bg=BG, fg=MUTED, font=ui_font(0),
                                     wraplength=470, justify="left", anchor="w")
        self._steam_state.grid(row=2, column=0, sticky="w", pady=(0, 14))

        tk.Label(inner, text="Новый ключ", bg=BG, fg=MUTED, font=ui_font(-1), anchor="w").grid(
            row=3, column=0, sticky="w", pady=(0, 6))
        self._steam_entry = TextBox(inner, width=470, bg=BG)
        self._steam_entry.grid(row=4, column=0, sticky="w")
        # Без placeholder: он вставляется как текст и тоже был бы замаскирован.
        self._steam_entry.entry.configure(show="•")
        self._steam_entry.entry.bind("<Return>", lambda _e: self._steam_save())

        row = tk.Frame(inner, bg=BG)
        row.grid(row=5, column=0, sticky="we", pady=(14, 0))
        Button(row, text="Сохранить", command=self._steam_save, variant="primary", bg=BG).pack(
            side="left")
        Button(row, text="Проверить", command=self._steam_check, variant="secondary", bg=BG).pack(
            side="left", padx=(8, 0))
        Button(row, text="Получить ключ", command=lambda: webbrowser.open(store.API_KEY_URL),
               variant="ghost", bg=BG).pack(side="left", padx=(8, 0))
        self._steam_delete = Button(row, text="Удалить", command=self._steam_remove,
                                    variant="danger", bg=BG)

        self._steam_note = tk.Label(inner, text="", bg=BG, fg=MUTED, font=ui_font(-1),
                                    wraplength=470, justify="left", anchor="w")
        self._steam_note.grid(row=6, column=0, sticky="w", pady=(12, 0))
        self._refresh_steam_state()

    def _refresh_steam_state(self) -> None:
        if self._store.key_from_environment():
            text = ("Сейчас действует ключ из переменной WPE_STEAM_API_KEY. "
                    "Он важнее ключа, сохранённого здесь.")
            color = MUTED
        else:
            hint = self._store.key_hint()
            if hint:
                text = f"Ключ сохранён: •••• {hint}"
                color = GOOD
            elif self._store.has_saved_key():
                text = "Сохранённый файл с ключом повреждён. Введите ключ заново."
                color = DANGER
            else:
                text = "Ключ не задан. Без него магазин Workshop не работает."
                color = MUTED
        self._steam_state.configure(text=text, fg=color)
        if self._store.has_saved_key():
            self._steam_delete.pack(side="right")
        else:
            self._steam_delete.pack_forget()

    def _steam_note_set(self, text: str, bad: bool = False) -> None:
        try:
            self._steam_note.configure(text=text, fg=DANGER if bad else GOOD)
        except Exception:  # окно уже закрыто
            pass

    def _steam_saved(self, message: str) -> None:
        self._steam_entry.set("")
        self._refresh_steam_state()
        self._steam_note_set(message)
        if self._on_steam_key is not None:
            self._on_steam_key()

    def _steam_save(self) -> None:
        try:
            self._store.save_api_key(self._steam_entry.get())
        except self._store.StoreError as exc:
            self._steam_note_set(str(exc), bad=True)
            return
        except OSError as exc:
            self._steam_note_set(f"Не удалось сохранить ключ: {exc}", bad=True)
            return
        self._steam_saved("Ключ сохранён. Магазин Workshop обновится.")

    def _steam_remove(self) -> None:
        self._store.delete_api_key()
        self._steam_saved("Сохранённый ключ удалён.")

    def _steam_check(self) -> None:
        if self._steam_busy:
            return
        typed = self._steam_entry.get().strip()
        if not typed and not self._store.api_key():
            self._steam_note_set("Сначала вставьте ключ.", bad=True)
            return
        self._steam_busy = True
        self._steam_note_set("Проверяю ключ…")
        store = self._store

        def work() -> None:
            try:
                store.verify_api_key(typed or None)
            except store.StoreError as exc:
                self._steam_queue.put((False, str(exc)))
            else:
                self._steam_queue.put((True, "Ключ работает: Steam принял запрос."))

        threading.Thread(target=work, name="steam-key-check", daemon=True).start()
        self._poll_steam_check()

    def _poll_steam_check(self) -> None:
        try:
            ok, message = self._steam_queue.get_nowait()
        except queue.Empty:
            try:
                self._steam_entry.after(80, self._poll_steam_check)
            except Exception:  # окно уже закрыто
                pass
            return
        self._steam_busy = False
        self._steam_note_set(message, bad=not ok)

    def _on_mode_selected(self) -> None:
        from .config import PRESETS

        mode = self._mode_codes.get(self._mode_var.get(), "custom")
        self._mode_hint.configure(text=MODE_HINTS.get(mode, ""))
        for key, value in PRESETS.get(mode, {}).items():
            self._form.set_value(key, value)

    def _save(self) -> None:
        from tkinter import messagebox

        try:
            values = self._form.values()
        except ValueError as exc:
            messagebox.showerror("Настройки", f"Проверьте значения: {exc}", parent=self.window)
            return
        try:
            result = self._request("set-global", values=values)
        except SystemExit as exc:
            messagebox.showerror("Настройки", str(exc) or "Не удалось сохранить", parent=self.window)
            return
        self.window.destroy()
        self._on_saved(result)


class PromptDialog:
    """Небольшой модальный запрос строки в стиле приложения."""

    def __init__(self, parent, title: str, prompt: str, placeholder: str = "") -> None:
        import tkinter as tk

        self.result: str | None = None
        self.window = tk.Toplevel(parent, bg=BG)
        self.window.title(title)
        self.window.transient(parent)
        self.window.resizable(False, False)
        self.window.geometry(f"460x210+{parent.winfo_rootx() + 140}+{parent.winfo_rooty() + 120}")
        head = tk.Frame(self.window, bg=BG, padx=24, pady=22)
        head.pack(fill="x")
        tk.Label(head, text=title, bg=BG, fg=TEXT, font=ui_font(2, True), anchor="w").pack(fill="x")
        tk.Label(head, text=prompt, bg=BG, fg=MUTED, font=ui_font(-1), anchor="w",
                 justify="left", wraplength=400).pack(fill="x", pady=(4, 0))
        row = tk.Frame(self.window, bg=BG, padx=24, pady=8)
        row.pack(fill="x")
        self.entry = TextBox(row, width=410, placeholder=placeholder, bg=BG)
        self.entry.pack(fill="x")
        footer = tk.Frame(self.window, bg=BG, padx=24, pady=16)
        footer.pack(fill="x", side="bottom")
        Button(footer, text="Добавить", command=self._ok, variant="primary", bg=BG).pack(side="right")
        Button(footer, text="Отмена", command=self.window.destroy, bg=BG).pack(
            side="right", padx=(0, 8)
        )
        self.window.bind("<Return>", lambda _e: self._ok())
        self.window.bind("<Escape>", lambda _e: self.window.destroy())
        self.window.grab_set()
        self.entry.focus_set()
        self.window.wait_window()

    def _ok(self) -> None:
        value = self.entry.get().strip()
        if value:
            self.result = value
            self.window.destroy()


class PreviewWindow:
    """Крупный просмотр обоев: стрелки листают, Enter применяет, Esc закрывает."""

    def __init__(self, parent, entries: list[dict[str, Any]], index: int, on_apply, on_move) -> None:
        import tkinter as tk

        self._tk = tk
        self._entries = entries
        self._index = index
        self._on_apply = on_apply
        self._on_move = on_move
        self._photo = None
        self._size = (0, 0)
        self._current_preview: str | None = None

        screen_w = parent.winfo_screenwidth()
        screen_h = parent.winfo_screenheight()
        width = int(screen_w * 0.84)
        height = int(screen_h * 0.86)
        self.window = tk.Toplevel(parent, bg="#000000")
        self.window.geometry(f"{width}x{height}+{(screen_w - width) // 2}+{(screen_h - height) // 2}")
        self.window.title("Просмотр обоев")

        top = tk.Frame(self.window, bg=SURFACE, padx=20, pady=12)
        top.pack(fill="x")
        titles = tk.Frame(top, bg=SURFACE)
        titles.pack(side="left", fill="x", expand=True)
        self._title = tk.Label(titles, text="", bg=SURFACE, fg=TEXT, font=ui_font(1, True), anchor="w")
        self._title.pack(fill="x")
        self._counter = tk.Label(titles, text="", bg=SURFACE, fg=MUTED, font=ui_font(-1), anchor="w")
        self._counter.pack(fill="x")
        IconButton(top, "close", command=self.window.destroy, bg=SURFACE).pack(side="right")

        stage = tk.Frame(self.window, bg="#000000")
        stage.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(stage, bg="#000000", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.tag_bind("prev", "<Button-1>", lambda _e: self._step(-1))
        self.canvas.tag_bind("next", "<Button-1>", lambda _e: self._step(1))

        bottom = tk.Frame(self.window, bg=SURFACE, padx=20, pady=12)
        bottom.pack(fill="x")
        self.caption = tk.Label(bottom, text="Enter — применить   ·   ← / → — листать   ·   Esc — закрыть",
                                bg=SURFACE, fg=MUTED, font=ui_font(-1), anchor="w")
        self.caption.pack(side="left")
        Button(bottom, text="Применить", command=self._apply, variant="primary",
               bg=SURFACE, icon="check").pack(side="right")

        self.window.bind("<Escape>", lambda _e: self.window.destroy())
        self.window.bind("<Return>", lambda _e: self._apply())
        self.window.bind("<Left>", lambda _e: self._step(-1))
        self.window.bind("<Right>", lambda _e: self._step(1))
        self.canvas.bind("<Configure>", lambda _e: self._draw())
        self.window.focus_force()
        self._draw()

    def _apply(self) -> None:
        self._on_apply(self._index)

    def _step(self, delta: int) -> None:
        if not self._entries:
            return
        self._index = (self._index + delta) % len(self._entries)
        self._on_move(self._index)
        self._draw()

    def _draw(self) -> None:
        self.canvas.delete("all")
        if not self._entries:
            return
        entry = self._entries[self._index]
        self.window.title(f"{entry.get('title') or '?'} — просмотр")
        self._title.configure(text=entry.get("title") or "Без названия")
        self._counter.configure(text=f"{self._index + 1} из {len(self._entries)}")
        width = max(self.canvas.winfo_width(), 200)
        height = max(self.canvas.winfo_height(), 150)
        margin = 48
        size = (max(120, width - margin * 2), max(90, height - margin * 2))
        preview = entry.get("preview")
        if size != self._size or preview != self._current_preview:
            self._size = size
            self._current_preview = preview
            self._photo = load_image(preview, size, fill=False)
        if self._photo is None:
            self.canvas.create_text(width // 2, height // 2, text="Превью недоступно",
                                    fill=FAINT, font=ui_font(2))
        else:
            self.canvas.create_image(width // 2, height // 2, image=self._photo)
        if len(self._entries) > 1:
            for tag, cx, sign in (("prev", 38, -1), ("next", width - 38, 1)):
                self.canvas.create_oval(cx - 21, height / 2 - 21, cx + 21, height / 2 + 21,
                                        fill=SURFACE, outline=BORDER, width=1, tags=tag)
                self.canvas.create_line(cx - sign * 4, height / 2 - 7,
                                        cx + sign * 3, height / 2,
                                        cx - sign * 4, height / 2 + 7,
                                        fill=TEXT, width=2, capstyle="round",
                                        joinstyle="round", tags=tag)


# ----- магазин Workshop --------------------------------------------------

class StoreView:
    """Магазин Workshop внутри главного окна."""

    PAGE_SIZE = 24
    INSTALL_CHECK_SECONDS = 10
    FILTER_WIDTH = 248
    GAP = 18

    def __init__(self, parent, on_status, on_installed) -> None:
        import tkinter as tk

        from . import workshop_store as store

        self._tk = tk
        self._store = store
        self._on_status = on_status
        self._on_installed = on_installed
        self._queue: queue.Queue = queue.Queue()
        self._photos: dict[str, Any] = {}
        self._thumb_backlog: deque = deque()
        self._items: dict[str, dict[str, Any]] = {}
        self._installed: set[str] = set()
        self._pending: set[str] = set()
        self._cards: dict[str, StoreCard] = {}
        self._columns = 0
        self._page = 1
        self._request_id = 0
        self._busy = False
        self._checker_running = False
        self._polling = False
        self._poll_id: str | None = None

        self.frame = tk.Frame(parent, bg=BG)
        self.frame.bind("<Destroy>", self._on_destroy)
        self._build_top()
        self._build_body()
        self._build_pager()

    def _build_top(self) -> None:
        tk = self._tk
        top = tk.Frame(self.frame, bg=BG, padx=26, pady=18)
        top.pack(fill="x")
        titles = tk.Frame(top, bg=BG)
        titles.pack(side="left")
        tk.Label(titles, text="Магазин Workshop", bg=BG, fg=TEXT, font=ui_font(4, True),
                 anchor="w").pack(anchor="w")
        tk.Label(titles, text="Тысячи обоев из Steam", bg=BG, fg=MUTED, font=ui_font(-1),
                 anchor="w").pack(anchor="w", pady=(3, 0))

        controls = tk.Frame(top, bg=BG)
        controls.pack(side="right")
        self.search_var = tk.StringVar()
        self.search = SearchEntry(controls, textvariable=self.search_var, width=240,
                                  placeholder="Поиск в Workshop…", bg=BG)
        self.search.pack(side="left", padx=(0, 10))
        self.search.bind_return(self.reload)
        labels = [label for _key, label, _qt in self._store.SORTS]
        self._sort_keys = [key for key, _label, _qt in self._store.SORTS]
        self.sort_var = tk.StringVar(value=labels[0])
        self.sort = Select(controls, values=labels, variable=self.sort_var, width=190,
                           command=self.reload, bg=BG)
        self.sort.pack(side="left", padx=(0, 8))
        Button(controls, text="Найти", command=self.reload, variant="primary", bg=BG).pack(side="left")
        self.status_var = tk.StringVar(value="")
        self._status_label = tk.Label(self.frame, textvariable=self.status_var, bg=BG, fg=MUTED,
                                      anchor="w", justify="left", font=ui_font(-1), wraplength=760)
        self._status_label.pack(fill="x", padx=28, pady=(0, 6))
        self._status_label.bind(
            "<Configure>",
            lambda e: self._status_label.configure(wraplength=max(220, e.width)),
        )

    def _build_body(self) -> None:
        tk = self._tk
        body = tk.Frame(self.frame, bg=BG)
        body.pack(fill="both", expand=True)
        split = tk.Frame(body, bg=BORDER, width=1)
        split.pack(side="left", fill="y")

        filter_area = ScrollArea(body, bg=BG)
        filter_area.configure(width=self.FILTER_WIDTH)
        filter_area.pack_propagate(False)
        filter_area.pack(side="left", fill="y", padx=(12, 10), pady=10)
        panel = filter_area.inner
        panel.configure(padx=8, pady=4)
        tk.Label(panel, text="Фильтры", bg=BG, fg=TEXT, font=ui_font(1, True), anchor="w").pack(
            fill="x", pady=(0, 4)
        )

        self.type_var = tk.StringVar(value="any")
        self._section(panel, "Тип")
        type_box = tk.Frame(panel, bg=BG)
        type_box.pack(fill="x")
        type_chips = []
        # Две таблетки в ряд должны поместиться в панель фильтров.
        column = (self.FILTER_WIDTH - 60) // 2
        type_width = chip_width((label for _key, label, _tag in self._store.TYPE_TAGS), column)
        for index, (key, label, _tag) in enumerate(self._store.TYPE_TAGS):
            chip = make_choice_chip(type_box, label, self.type_var, key, command=self.reload, bg=BG,
                                    width=type_width)
            chip.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 6), pady=(0, 6))
            type_chips.append(chip)
        bind_choice_chips(self.type_var, type_chips)

        self._section(panel, "Период")
        period_labels = [label for _k, label, _d in self._store.PERIODS]
        self.period_var = tk.StringVar(value=period_labels[0])
        self.period = Select(panel, values=period_labels, variable=self.period_var, width=210,
                             command=self.reload, bg=BG)
        self.period.pack(fill="x")

        self._section(panel, "Жанры")
        genres_box = tk.Frame(panel, bg=BG)
        genres_box.pack(fill="x")
        self._genre_vars: dict[str, Any] = {}
        genre_width = chip_width(self._store.GENRE_TAGS, column)
        for index, genre in enumerate(self._store.GENRE_TAGS):
            var = tk.BooleanVar(value=False)
            self._genre_vars[genre] = var
            chip = make_boolean_chip(genres_box, genre, var, command=self.reload, bg=BG,
                                     width=genre_width)
            chip.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 6), pady=(0, 6))
            bind_boolean_chips(var, [chip])

        self._section(panel, "Содержимое")
        mature_row = tk.Frame(panel, bg=BG)
        mature_row.pack(fill="x", pady=(0, 4))
        tk.Label(mature_row, text="Скрыть 18+", bg=BG, fg=TEXT, font=ui_font(0)).pack(side="left")
        self.mature_var = tk.BooleanVar(value=False)
        Switch(mature_row, self.mature_var, command=self.reload, bg=BG).pack(side="right")

        Button(panel, text="Сбросить фильтры", command=self._reset_filters, variant="ghost",
               bg=BG).pack(fill="x", pady=(14, 0))
        filter_area.bind_wheel(panel)

        results = ScrollArea(body, bg=BG, on_canvas_resize=self._on_resize)
        results.pack(side="left", fill="both", expand=True, padx=(8, 14), pady=10)
        self.canvas = results.canvas
        self.inner = results.inner
        self._window_id = results.window_id

    def _build_pager(self) -> None:
        tk = self._tk
        bottom = tk.Frame(self.frame, bg=BG, padx=26, pady=12)
        bottom.pack(fill="x", side="bottom")
        tk.Frame(self.frame, bg=BORDER, height=1).pack(fill="x", side="bottom")
        self.prev_button = Button(bottom, text="Назад", icon="chevron-left", variant="secondary",
                                  command=lambda: self._turn(-1), bg=BG)
        self.prev_button.pack(side="left")
        self.page_var = tk.StringVar(value="")
        tk.Label(bottom, textvariable=self.page_var, bg=BG, fg=MUTED, font=ui_font(-1)).pack(
            side="left", padx=14
        )
        self.next_button = Button(bottom, text="Дальше", variant="secondary", bg=BG,
                                  command=lambda: self._turn(1))
        self.next_button.pack(side="left")
        Button(bottom, text="Ключ Steam", command=self._key_help, variant="ghost", bg=BG).pack(
            side="right"
        )

    def _section(self, parent, title: str) -> None:
        hairline(parent, bg=BORDER, padx=2)
        section_label(parent, title, bg=BG).pack(fill="x", pady=(14, 7), padx=2)

    def _reset_filters(self) -> None:
        self.type_var.set("any")
        self.period_var.set(self._period_labels()[0])
        self.mature_var.set(False)
        for var in self._genre_vars.values():
            var.set(False)
        self.reload()

    def _period_labels(self) -> list[str]:
        return [label for _k, label, _d in self._store.PERIODS]

    def show(self) -> None:
        self.frame.pack(fill="both", expand=True)
        if not self._polling:
            self._polling = True
            self._poll()
        self.reload()

    def hide(self) -> None:
        self.frame.pack_forget()

    def _wheel(self, event, step: int | None = None) -> None:
        if step is None:
            step = -3 if event.delta > 0 else 3
        smooth_wheel(self.canvas, step / 3)


    def reload(self) -> None:
        self._page = 1
        self._load()

    def _turn(self, delta: int) -> None:
        if self._busy or self._page + delta < 1:
            return
        self._page += delta
        self._load()

    def _filters(self) -> dict[str, Any]:
        tag = next((t for k, _l, t in self._store.TYPE_TAGS if k == self.type_var.get()), None)
        genres = [g for g, var in self._genre_vars.items() if var.get()]
        period_index = self._period_labels().index(self.period_var.get())
        days = self._store.PERIODS[period_index][2]
        return {
            "type_tag": tag,
            "genres": genres,
            "exclude_mature": bool(self.mature_var.get()),
            "days": days,
        }

    def _load(self) -> None:
        key = self._store.api_key()
        if not key:
            self._clear()
            self._empty("Нужен ключ Steam Web API",
                        "Добавьте свой ключ в «Настройки → Steam» или нажмите «Ключ Steam» внизу. "
                        "Получить его можно на steamcommunity.com/dev/apikey.")
            self.status_var.set(
                "Без ключа Steam Web API магазин недоступен. Добавьте ключ в «Настройки → Steam»."
            )
            return
        labels = [label for _k, label, _q in self._store.SORTS]
        sort = self._sort_keys[labels.index(self.sort_var.get())]
        search = self.search_var.get()
        filters = self._filters()
        page = self._page
        self._request_id += 1
        request_id = self._request_id
        self._busy = True
        self.status_var.set("Загрузка…")
        self.page_var.set(f"Страница {page}")

        def work() -> None:
            try:
                items = self._store.fetch_page(key, search, sort, page, **filters)
            except self._store.StoreError as exc:
                self._queue.put(("error", (request_id, str(exc))))
                return
            from .steam import discover as discover_steam

            try:
                installed = set(discover_steam().installed)
            except Exception:
                installed = set()
            self._queue.put(("items", (request_id, items, installed)))
            for item in items:
                path = self._store.fetch_preview(item)
                self._queue.put(("thumb", (request_id, item["id"], str(path) if path else None)))

        threading.Thread(target=work, name="workshop-store", daemon=True).start()

    def _clear(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self._cards = {}

    def _empty(self, title: str, subtitle: str = "") -> None:
        import tkinter as tk

        box = tk.Frame(self.inner, bg=BG)
        box.grid(row=0, column=0, pady=90, padx=30)
        self.inner.grid_columnconfigure(0, weight=1)
        tk.Label(box, text=title, bg=BG, fg=TEXT, font=ui_font(2, True)).pack()
        if subtitle:
            tk.Label(box, text=subtitle, bg=BG, fg=MUTED, font=ui_font(-1),
                     wraplength=420, justify="center").pack(pady=(8, 0))

    def _column_count(self) -> int:
        width = self.canvas.winfo_width()
        if width <= 1:
            width = CARD_W * 3
        return max(1, (width - self.GAP) // (CARD_W + self.GAP))

    def _on_resize(self, event) -> None:
        self.canvas.itemconfigure(self._window_id, width=event.width)
        if self._column_count() != self._columns:
            self._place_cards()

    def _place_cards(self) -> None:
        columns = self._column_count()
        self._columns = columns
        used = min(columns, max(1, len(self._cards)))
        for column in range(40):
            self.inner.grid_columnconfigure(column, weight=0, uniform="")
        for column in range(used):
            self.inner.grid_columnconfigure(column, weight=1, uniform="card")
        for index, card in enumerate(self._cards.values()):
            card.widget().grid(row=index // columns, column=index % columns,
                               padx=self.GAP // 2, pady=self.GAP // 2, sticky="n")

    def _render(self, items: list[dict[str, Any]]) -> None:
        self._clear()
        self._items = {item["id"]: item for item in items}
        if not items:
            self._empty("Ничего не найдено", "Попробуйте изменить запрос или снять фильтры.")
            return
        for item in items:
            card = StoreCard(self.inner, item, self._download, self._wheel)
            card.set_installed(item["id"] in self._installed, item["id"] in self._pending)
            self._cards[item["id"]] = card
        self._place_cards()

    def _update_row_status(self, item_id: str) -> None:
        card = self._cards.get(item_id)
        if card is not None:
            card.set_installed(item_id in self._installed, item_id in self._pending)

    def _download(self, item_id: str) -> None:
        from .workshop import open_workshop_item

        ok, message = open_workshop_item(item_id)
        self._on_status(message)
        if ok and item_id not in self._installed:
            self._pending.add(item_id)
            self._update_row_status(item_id)
            self._start_checker()

    def _key_help(self) -> None:
        self._open_key_dialog()

    def _open_key_dialog(self) -> None:
        import webbrowser

        top = tk.Toplevel(self.frame, bg=BG)
        top.title("Ключ Steam Web API")
        top.transient(self.frame.winfo_toplevel())
        top.resizable(False, False)
        body = tk.Frame(top, bg=BG, padx=22, pady=18)
        body.pack(fill="both", expand=True)

        tk.Label(body, text="Ключ Steam Web API", bg=BG, fg=TEXT, font=ui_font(1, True)).pack(anchor="w")
        hint = ("Вставьте свой ключ со страницы steamcommunity.com/dev/apikey. "
                "Он привязан к вашему аккаунту Steam.")
        if self._store.key_from_environment():
            hint += " Сейчас действует ключ из WPE_STEAM_API_KEY, он важнее сохранённого."
        tk.Label(body, text=hint, bg=BG, fg=MUTED, font=ui_font(-1), wraplength=440,
                 justify="left").pack(anchor="w", pady=(4, 12))

        entry = tk.Entry(body, width=40, bg=FIELD, fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=ui_font(0))
        entry.pack(fill="x", ipady=7)
        entry.focus_set()

        status = tk.Label(body, text="", bg=BG, fg=DANGER, font=ui_font(-1), wraplength=440,
                          justify="left")
        status.pack(anchor="w", pady=(8, 0))

        def save(_event=None) -> None:
            try:
                self._store.save_api_key(entry.get())
            except self._store.StoreError as exc:
                status.configure(text=str(exc))
                return
            except OSError as exc:
                status.configure(text=f"Не удалось сохранить ключ: {exc}")
                return
            top.destroy()
            self._on_status("Ключ Steam сохранён.")
            self._load()

        def remove() -> None:
            self._store.delete_api_key()
            top.destroy()
            self._on_status("Сохранённый ключ Steam удалён.")
            self._load()

        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=(14, 0))
        Button(row, text="Сохранить", command=save, variant="primary", bg=BG).pack(side="left")
        Button(row, text="Получить ключ", command=lambda: webbrowser.open(self._store.API_KEY_URL),
               variant="ghost", bg=BG).pack(side="left", padx=(10, 0))
        if self._store.has_saved_key():
            Button(row, text="Удалить", command=remove, variant="danger", bg=BG).pack(side="right")

        entry.bind("<Return>", save)
        top.bind("<Escape>", lambda _e: top.destroy())

        # the key page needs no more space than the dialog itself
        top.update_idletasks()
        x = self.frame.winfo_rootx() + max(0, (self.frame.winfo_width() - top.winfo_reqwidth()) // 2)
        y = self.frame.winfo_rooty() + max(0, (self.frame.winfo_height() - top.winfo_reqheight()) // 3)
        top.geometry(f"+{x}+{y}")

    def _start_checker(self) -> None:
        if self._checker_running:
            return
        self._checker_running = True

        def check() -> None:
            from .steam import discover as discover_steam

            while self._pending:
                threading.Event().wait(self.INSTALL_CHECK_SECONDS)
                try:
                    installed = set(discover_steam().installed)
                except Exception:
                    continue
                done = self._pending & installed
                if done:
                    self._queue.put(("installed", done))
            self._checker_running = False

        threading.Thread(target=check, name="workshop-install-check", daemon=True).start()

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "items":
                    request_id, items, installed = payload
                    if request_id != self._request_id:
                        continue
                    self._busy = False
                    self._installed = installed
                    self._render(items)
                    self.status_var.set(f"Найдено: {len(items)} на этой странице")
                    self.next_button.set_enabled(len(items) >= self.PAGE_SIZE)
                    self.prev_button.set_enabled(self._page > 1)
                elif kind == "error":
                    request_id, message = payload
                    if request_id == self._request_id:
                        self._busy = False
                        self.status_var.set(message)
                elif kind == "thumb":
                    self._thumb_backlog.append(payload)
                elif kind == "installed":
                    for item_id in payload:
                        self._pending.discard(item_id)
                        self._installed.add(item_id)
                        self._update_row_status(item_id)
                    self._on_installed()
        except queue.Empty:
            pass
        # Decode thumbnails a few at a time: loading many images in one tick is what makes scrolling stutter.
        for _ in range(3):
            if not self._thumb_backlog:
                break
            request_id, item_id, path = self._thumb_backlog.popleft()
            if request_id != self._request_id or not path:
                continue
            card = self._cards.get(item_id)
            if card is None:
                continue
            image = load_image(path, (CARD_W - 4, THUMB_H - 4), fill=True, radius=11)
            if image is not None:
                self._photos[item_id] = image
                card.set_photo(image)
        try:
            self._poll_id = self.frame.after(30, self._poll)
        except self._tk.TclError:
            self._poll_id = None

    def _on_destroy(self, event) -> None:
        if event.widget is self.frame and self._poll_id is not None:
            try:
                self.frame.after_cancel(self._poll_id)
            except self._tk.TclError:
                pass
            self._poll_id = None


class _Panes:
    """Hide and restore a fixed set of packed widgets without changing their order."""

    def __init__(self, parent, items) -> None:
        self._items = items

    def hide_all(self) -> None:
        for widget, _opts in self._items:
            widget.pack_forget()

    def pack_all(self) -> None:
        for widget, opts in self._items:
            widget.pack(**opts)


# ----- главное окно -----------------------------------------------------

class PickerApp:
    def __init__(self, request: Callable[..., dict]) -> None:
        import tkinter as tk

        self._request = request
        self._tk = tk
        self._entries: list[dict[str, Any]] = []
        self._shown: list[dict[str, Any]] = []
        self._cards: list[WallpaperCard] = []
        self._selected: int | None = None
        self._images: dict[tuple, Any] = {}
        self._preview: PreviewWindow | None = None
        self._dialogs: dict[str, Any] = {}
        self._columns = 0
        self._jobs: queue.Queue = queue.Queue()
        self._poll_id: str | None = None
        self._grid_signature: tuple | None = None
        self._grid_job: str | None = None

        self.root = tk.Tk()
        install_global_wheel(self.root)
        self.root.title("Wallpaper Engine для Linux")
        apply_dark_theme(self.root)
        self._fit_window()
        self._build()
        self.root.bind("<Destroy>", self._on_destroy, add="+")
        self._poll_id = self.root.after(40, self._poll_jobs)
        self.reload()

    def _fit_window(self) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(1240, int(screen_w * 0.88))
        height = min(820, int(screen_h * 0.86))
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(820, width), min(540, height))

    # ----- layout -------------------------------------------------------

    def _build(self) -> None:
        tk = self._tk

        header = tk.Frame(self.root, bg=BG, padx=26, pady=20)
        header.pack(fill="x")
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left")
        title_row = tk.Frame(brand, bg=BG)
        title_row.pack(anchor="w")
        dot = tk.Canvas(title_row, width=22, height=22, bg=BG, highlightthickness=0, bd=0)
        dot.pack(side="left", padx=(0, 10))
        dot.create_oval(5, 5, 17, 17, fill=ACCENT, outline="")
        dot.create_oval(9, 9, 13, 13, fill=BG, outline="")
        tk.Label(title_row, text="Wallpaper Engine", bg=BG, fg=TEXT, font=ui_font(4, True),
                 anchor="w").pack(side="left")
        badge = tk.Label(title_row, text="LINUX", bg=ACCENT_SOFT, fg=ACCENT,
                         font=ui_font(-3, True), padx=7, pady=2)
        badge.pack(side="left", padx=(10, 0))
        tk.Label(brand, text="Выберите обои для рабочего стола", bg=BG, fg=MUTED,
                 font=ui_font(-1), anchor="w").pack(anchor="w", pady=(4, 0))

        actions = tk.Frame(header, bg=BG)
        actions.pack(side="right")
        IconButton(actions, "refresh", command=self.reload, bg=BG).pack(side="right", padx=(BUTTON_GAP, 0))
        self.settings_button = Button(actions, text="Настройки", icon="sliders",
                                      command=self.open_global_settings, bg=BG)
        self.settings_button.pack(side="right", padx=(BUTTON_GAP, 0))
        Button(actions, text="По ссылке", command=self.download_by_link,
               bg=BG).pack(side="right", padx=(BUTTON_GAP, 0))
        self.store_button = Button(actions, text="Магазин", icon="store",
                                   command=self.toggle_store, bg=BG)
        self.store_button.pack(side="right")

        toolbar = tk.Frame(self.root, bg=BG, padx=26, pady=16)
        toolbar.pack(fill="x")
        self._toolbar = toolbar
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._schedule_grid())
        self.search = SearchEntry(toolbar, textvariable=self.search_var, width=320,
                                  placeholder="Поиск по названию или тегу…", bg=BG)
        self.search.pack(side="left")

        right = tk.Frame(toolbar, bg=BG)
        right.pack(side="right")
        self.supported_var = tk.BooleanVar(value=True)
        Switch(right, self.supported_var, command=self.reload, bg=BG).pack(side="right")
        tk.Label(right, text="Поддерживаемые", bg=BG, fg=MUTED,
                 font=ui_font(-1)).pack(side="right", padx=(0, 9))
        tk.Frame(right, bg=BORDER, width=1, height=22).pack(side="right", padx=14)
        self.display_var = tk.StringVar(value=display_label("all"))
        self._display_codes: dict[str, str] = {display_label("all"): "all"}
        self.display_box = Select(right, values=[display_label("all")], variable=self.display_var,
                                  width=168, command=self._on_display_changed, bg=BG)
        self.display_box.pack(side="right")
        tk.Label(right, text="Монитор", bg=BG, fg=MUTED, font=ui_font(-1)).pack(
            side="right", padx=(0, 9)
        )

        self._toolbar_divider = tk.Frame(self.root, bg=BORDER, height=1)
        self._toolbar_divider.pack(fill="x")

        self.status_var = tk.StringVar(value="Загрузка…")
        bottom = tk.Frame(self.root, bg=BG, padx=26, pady=8)
        bottom.pack(fill="x", side="bottom")
        self._tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x", side="bottom")
        tk.Label(bottom, textvariable=self.status_var, bg=BG, fg=MUTED, anchor="w",
                 font=ui_font(-1)).pack(side="left")
        self.hint_label = tk.Label(bottom, text="", bg=BG, fg=FAINT, anchor="e",
                                   font=ui_font(-1))
        self.hint_label.pack(side="right")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)
        self._body = body
        self._store_view: StoreView | None = None
        self._store_visible = False

        grid_area = ScrollArea(body, bg=BG, on_canvas_resize=self._on_canvas_resize)
        grid_area.pack(side="left", fill="both", expand=True, padx=(14, 0), pady=10)
        self.canvas = grid_area.canvas
        self.inner = grid_area.inner
        self._window_id = grid_area.window_id
        self.root.bind("<space>", lambda _e: self._hotkey(self.open_preview))
        self.root.bind("<Return>", lambda _e: self._hotkey(self.apply_selected))

        sidebar = tk.Frame(body, bg=SURFACE, width=SIDEBAR_W)
        sidebar.pack(side="right", fill="y")
        sidebar.pack_propagate(False)
        edge = tk.Frame(sidebar, bg=BORDER, width=1)
        edge.pack(side="left", fill="y")
        panel = tk.Frame(sidebar, bg=SURFACE, padx=22, pady=20)
        panel.pack(side="left", fill="both", expand=True)

        self._sidebar_preview = tk.Canvas(panel, width=PREVIEW_W, height=PREVIEW_H,
                                          bg=SURFACE, highlightthickness=0, bd=0, cursor="hand2")
        self._sidebar_preview.pack(fill="x")
        self._sidebar_preview.bind("<Button-1>", lambda _e: self.open_preview())

        self.title_label = tk.Label(panel, text="Ничего не выбрано", bg=SURFACE, fg=TEXT,
                                    font=ui_font(2, True), wraplength=PREVIEW_W,
                                    justify="left", anchor="w")
        self.title_label.pack(fill="x", pady=(16, 3))
        self.meta_label = tk.Label(panel, text="Выберите обои из библиотеки", bg=SURFACE,
                                   fg=MUTED, wraplength=PREVIEW_W, justify="left", anchor="w",
                                   font=ui_font(-1))
        self.meta_label.pack(fill="x")
        self.tags_label = tk.Label(panel, text="", bg=SURFACE, fg=FAINT, wraplength=PREVIEW_W,
                                   justify="left", anchor="w", font=ui_font(-2))
        self.tags_label.pack(fill="x", pady=(6, 0))

        self.buttons = tk.Frame(panel, bg=SURFACE)
        self.buttons.pack(fill="x", pady=(16, 0))
        self.apply_button = Button(self.buttons, text="Применить", command=self.apply_selected,
                                   variant="primary", bg=SURFACE)
        self.apply_button.pack(fill="x")
        self.save_props_button = Button(self.buttons, text="Сохранить свойства",
                                        command=self.save_props, bg=SURFACE)
        self.save_props_button.pack(fill="x", pady=(BUTTON_GAP, 0))
        self.delete_button = Button(self.buttons, text="Удалить обои", command=self.delete_selected,
                                    variant="danger", bg=SURFACE)
        self.delete_button.pack(fill="x", pady=(BUTTON_GAP, 0))

        props_head = tk.Frame(panel, bg=SURFACE)
        props_head.pack(fill="x", pady=(18, 6))
        section_label(props_head, "Свойства", bg=SURFACE).pack(side="left")
        hairline(panel)

        host = tk.Frame(panel, bg=SURFACE)
        host.pack(fill="both", expand=True, pady=(7, 0))
        self._props_area = ScrollArea(host, bg=SURFACE)
        self._props_area.pack(fill="both", expand=True)
        self._props_inner = self._props_area.inner
        self._props_inner.columnconfigure(0, weight=1)
        self._props_area.bind_wheel(self._props_inner)

        self._clear_props("Выберите обои")
        self._set_selection_enabled(False)
        self._draw_sidebar_preview(None)
        self._library_panes = _Panes(body, [
            (grid_area, {"side": "left", "fill": "both", "expand": True, "padx": (14, 0), "pady": 10}),
            (sidebar, {"side": "right", "fill": "y"}),
        ])

    def _set_selection_enabled(self, enabled: bool) -> None:
        self.apply_button.set_enabled(enabled)
        self.save_props_button.set_enabled(enabled)

    def _hotkey(self, action: Callable[[], None]) -> None:
        """Не перехватывает пробел и Enter, пока пользователь печатает в поле."""
        focused = self.root.focus_get()
        if isinstance(focused, (self._tk.Entry, self._tk.Text)):
            return
        action()

    def _scroll(self, event, step: int | None = None) -> None:
        if step is None:
            step = -3 if event.delta > 0 else 3
        smooth_wheel(self.canvas, step / 3)

    def _on_canvas_resize(self, event) -> None:
        self.canvas.itemconfigure(self._window_id, width=event.width)
        columns = max(1, (event.width - GAP) // (CARD_W + GAP))
        if columns != self._columns:
            self._layout_cards()

    def _on_display_changed(self) -> None:
        self._update_hint()

    def _update_hint(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            self.hint_label.configure(text="Пробел — быстрый просмотр")
            return
        self.hint_label.configure(text=f"{display_label(self.display_var.get())}  ·  Enter — применить")

    # ----- data ---------------------------------------------------------

    def reload(self) -> None:
        self._set_status("Загрузка библиотеки…")
        supported = self.supported_var.get()

        def work() -> None:
            try:
                listing = self._request(
                    "list", type=None, source=None, search=None,
                    include_unsupported=not supported, missing=False,
                )
                displays = self._request("displays")
                self._jobs.put(("loaded", listing, displays))
            except SystemExit as exc:
                self._jobs.put(("error", str(exc) or "Не удалось подключиться к демону"))
            except Exception as exc:
                self._jobs.put(("error", f"Ошибка загрузки: {exc}"))

        threading.Thread(target=work, daemon=True).start()

    def apply_selected(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        display = self._display_codes.get(self.display_var.get(), "all")
        ref = entry.get("ref") or entry.get("id")
        self._set_status(f"Применяю «{short(entry.get('title') or ref, 40)}» на {display_label(display).lower()}…")
        self.apply_button.set_enabled(False)

        def work() -> None:
            try:
                result = self._request("apply", display=display, ref=ref, overrides=None)
                self._jobs.put(("applied", entry, result))
            except SystemExit as exc:
                self._jobs.put(("error", str(exc) or "Не удалось применить обои"))
            except Exception as exc:
                self._jobs.put(("error", f"Не удалось применить обои: {exc}"))

        threading.Thread(target=work, daemon=True).start()

    def delete_selected(self) -> None:
        """Ask the daemon what deleting would remove, confirm with the user, then delete."""
        entry = self._selected_entry()
        if entry is None:
            return
        ref = entry.get("ref") or entry.get("id")
        title = short(entry.get("title") or ref, 60)
        try:
            plan = self._request("delete", ref=ref, confirm=False)
        except SystemExit as exc:
            self._set_status(str(exc) or "Не удалось удалить обои")
            return
        except Exception as exc:
            self._set_status(f"Не удалось удалить обои: {exc}")
            return
        from tkinter import messagebox

        lines = [f"Удалить «{title}» с диска?", "", f"Папка: {plan.get('path')}"]
        if plan.get("displays"):
            lines.append("Сейчас показывается на: " + ", ".join(plan["displays"]) + " (будет снято).")
        if plan.get("steam_note"):
            lines += ["", plan["steam_note"]]
        if not messagebox.askyesno("Удаление обоев", "\n".join(lines), parent=self.root):
            return
        self._set_status(f"Удаляю «{title}»…")

        def work() -> None:
            try:
                result = self._request("delete", ref=ref, confirm=True)
                self._jobs.put(("deleted", entry, result))
            except SystemExit as exc:
                self._jobs.put(("error", str(exc) or "Не удалось удалить обои"))
            except Exception as exc:
                self._jobs.put(("error", f"Не удалось удалить обои: {exc}"))

        threading.Thread(target=work, daemon=True).start()

    def open_preview(self) -> None:
        if self._selected is None:
            return
        if self._preview is not None:
            try:
                self._preview.window.destroy()
            except self._tk.TclError:
                pass
        self._preview = PreviewWindow(
            self.root, self._shown, self._selected,
            on_apply=self._preview_apply, on_move=self._select,
        )

    def _preview_apply(self, index: int) -> None:
        self._select(index)
        if self._preview is not None:
            self._preview.window.destroy()
            self._preview = None
        self.apply_selected()

    def toggle_store(self) -> None:
        """Переключает главное окно между библиотекой и магазином Workshop."""
        if self._store_view is None:
            self._store_view = StoreView(self._body, self._set_status, self._on_store_installed)
        if self._store_visible:
            self._store_view.hide()
            self._library_panes.pack_all()
            self._toolbar.pack(fill="x", before=self._toolbar_divider)
            self.store_button.set_text("Магазин")
            self._store_visible = False
        else:
            self._library_panes.hide_all()
            self._toolbar.pack_forget()
            self._store_view.show()
            self.store_button.set_text("Библиотека")
            self._store_visible = True

    def _on_store_installed(self) -> None:
        def work() -> None:
            try:
                self._request("rescan")
            except SystemExit:
                pass
            self.root.after(0, self.reload)

        threading.Thread(target=work, name="rescan", daemon=True).start()

    def download_by_link(self) -> None:
        """Спрашивает ссылку Workshop и передаёт её Steam."""
        from .workshop import open_workshop_item

        dialog = PromptDialog(self.root, "Скачать обои",
                              "Вставьте ссылку на страницу Workshop или её id.",
                              "https://steamcommunity.com/sharedfiles/filedetails/?id=…")
        if not dialog.result:
            return
        _ok, message = open_workshop_item(dialog.result)
        self._set_status(message)

    def open_global_settings(self) -> None:
        try:
            info = self._request("get-global")
        except SystemExit as exc:
            self._set_status(str(exc) or "Не удалось прочитать настройки")
            return
        self._open_single(
            "global",
            lambda: GlobalSettingsDialog(self.root, self._request, info.get("settings") or {},
                                         self._after_global_saved,
                                         on_steam_key=self._on_steam_key_changed),
        )

    def _clear_props(self, text: str | None) -> None:
        import tkinter as tk

        for child in self._props_inner.winfo_children():
            child.destroy()
        self._props_form = None
        if text:
            tk.Label(self._props_inner, text=text, bg=SURFACE, fg=MUTED, wraplength=270,
                     justify="left", anchor="w", font=ui_font(-1)).grid(
                row=0, column=0, sticky="w", pady=4
            )

    def _load_props(self, entry: dict[str, Any]) -> None:
        ref = entry.get("ref") or entry.get("id")
        self._props_ref = ref
        self._clear_props("Загрузка свойств…")

        def work() -> None:
            try:
                info = self._request("wallpaper-settings", ref=ref)
            except SystemExit:
                info = None
            self._jobs.put(("props", ref, info))

        threading.Thread(target=work, name="props", daemon=True).start()

    def _build_props(self, info: dict[str, Any]) -> None:
        import tkinter as tk

        properties = info.get("properties") or {}
        stored = (info.get("settings") or {}).get("properties") or {}
        self._clear_props(None)
        if not properties:
            self._clear_props("У этих обоев нет настраиваемых свойств.")
            return
        form = FieldForm()
        row = 0
        for key, item in properties.items():
            item = item if isinstance(item, dict) else {"value": item}
            kind, extra = property_field(item)
            label = plain_text(str(item.get("text") or key)) or key
            if kind == "info":
                tk.Label(self._props_inner, text=label, bg=SURFACE, fg=MUTED, wraplength=270,
                         justify="left", anchor="w", font=ui_font(-1)).grid(
                    row=row, column=0, sticky="w", pady=(10, 2)
                )
                row += 1
                continue
            value = stored.get(key, item.get("value"))
            form.add(self._props_inner, row, key, label, kind, extra, value, stacked=True)
            row += 1
        self._props_form = form
        self._props_inner.update_idletasks()
        self._props_area.canvas.configure(scrollregion=self._props_area.canvas.bbox("all"))

    def save_props(self) -> None:
        if self._selected is None or self._props_form is None or self._props_ref is None:
            return
        ref = self._props_ref
        try:
            props = self._props_form.values()
        except ValueError as exc:
            self._set_status(f"Проверьте значения свойств: {exc}")
            return

        def work() -> None:
            try:
                result = self._request("set-wallpaper-settings", ref=ref, values={"properties": props})
                self._jobs.put(("props_saved", ref, result))
            except SystemExit as exc:
                self._jobs.put(("error", str(exc) or "Не удалось сохранить свойства"))

        threading.Thread(target=work, name="save-props", daemon=True).start()


    def _open_single(self, key: str, make) -> None:
        """Open a settings dialog at most once: a repeated click raises the open window instead."""
        existing = self._dialogs.get(key)
        if existing is not None:
            try:
                if existing.window.winfo_exists():
                    existing.window.deiconify()
                    existing.window.lift()
                    existing.window.focus_force()
                    return
            except self._tk.TclError:
                pass
        self._dialogs[key] = make()

    def _after_global_saved(self, result: dict) -> None:
        self._set_status("Общие настройки сохранены и применены.")

    def _on_steam_key_changed(self) -> None:
        # Если магазин открыт, перечитываем его с новым ключом; иначе он сам перечитается при показе.
        if self._store_visible and self._store_view is not None:
            self._store_view.reload()

    def _after_props_saved(self, result: dict) -> None:
        assigned = result.get("displays") or []
        if assigned:
            self._set_status(f"Свойства сохранены и применены на: {', '.join(assigned)}")
        else:
            self._set_status("Свойства сохранены. Они применятся при выборе этих обоев.")

    # ----- UI updates ---------------------------------------------------

    def _poll_jobs(self) -> None:
        try:
            while True:
                self._handle_job(self._jobs.get_nowait())
        except queue.Empty:
            pass
        try:
            self._poll_id = self.root.after(40, self._poll_jobs)
        except self._tk.TclError:
            self._poll_id = None

    def _on_destroy(self, event) -> None:
        if event.widget is self.root and self._poll_id is not None:
            try:
                self.root.after_cancel(self._poll_id)
            except self._tk.TclError:
                pass
            self._poll_id = None

    def _handle_job(self, job: tuple) -> None:
        kind = job[0]
        if kind == "loaded":
            _, listing, displays = job
            self._entries = listing.get("wallpapers") or []
            choices = display_choices(displays if isinstance(displays, list) else [])
            labels = [display_label(choice) for choice in choices]
            self._display_codes = {display_label(choice): choice for choice in choices}
            self.display_box.set_values(labels)
            if self.display_var.get() not in labels:
                self.display_var.set(labels[0])
            live = set()
            for entry in self._entries:
                live.add(_image_key("card", entry.get("preview")))
                live.add(_image_key("preview", entry.get("preview")))
            for key in [key for key in self._images if key not in live]:
                del self._images[key]
            self._refresh_grid()
            missing = len(listing.get("missing") or [])
            note = f"  ·  не скачано: {missing}" if missing else ""
            hint = "" if preview_backend_available() else "  ·  превью: установите python3-pillow"
            self._set_status(f"Обоев: {len(self._entries)}{note}{hint}")
        elif kind == "deleted":
            _, entry, result = job
            self._set_status(f"Удалено: {entry.get('title') or entry.get('ref')}")
            self._selected = None
            self.reload()
        elif kind == "applied":
            _, entry, result = job
            errors = result.get("errors") or {}
            if errors:
                self._set_status("Ошибка: " + "; ".join(f"{k}: {v}" for k, v in errors.items()))
            else:
                targets = ", ".join(result.get("displays") or [])
                self._set_status(f"Применено: {entry.get('title') or entry.get('ref')} → {targets}")
            self.apply_button.set_enabled(self._selected is not None)
        elif kind == "props":
            _, ref, info = job
            if ref == self._props_ref:
                if info is None:
                    self._clear_props("Не удалось загрузить свойства.")
                else:
                    self._build_props(info)
        elif kind == "props_saved":
            _, _ref, result = job
            self._after_props_saved(result)
        elif kind == "error":
            self._set_status(job[1])
            self.apply_button.set_enabled(self._selected is not None)

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)

    def _schedule_grid(self) -> None:
        """Typing in the search box refreshes the grid once typing pauses."""
        if self._grid_job is not None:
            try:
                self.root.after_cancel(self._grid_job)
            except self._tk.TclError:
                pass
        self._grid_job = self.root.after(150, self._run_scheduled_grid)

    def _run_scheduled_grid(self) -> None:
        self._grid_job = None
        self._refresh_grid()

    def _refresh_grid(self) -> None:
        previous = self._selected_entry()
        shown = filter_entries(self._entries, self.search_var.get())
        signature = tuple(_card_key(entry) for entry in shown)
        if signature == self._grid_signature:
            # Same cards as before (a reload that changed nothing): keep the grid as it is.
            return
        self._grid_signature = signature
        self._shown = shown
        self._selected = None
        self._layout_cards(previous)

    def _layout_cards(self, keep: dict | None = None) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self._cards = []
        width = self.canvas.winfo_width() or 900
        columns = max(1, (width - GAP) // (CARD_W + GAP))
        self._columns = columns
        used = min(columns, max(1, len(self._shown)))
        for column in range(40):
            self.inner.grid_columnconfigure(column, weight=0, uniform="")
        for column in range(used):
            self.inner.grid_columnconfigure(column, weight=1, uniform="card")
        for index, entry in enumerate(self._shown):
            photo = self._thumbnail(entry)
            card = WallpaperCard(self.inner, entry, index, photo, self._select,
                                 self._double_click, self._scroll)
            card.widget().grid(row=index // columns, column=index % columns,
                               padx=GAP // 2, pady=GAP // 2, sticky="n")
            self._cards.append(card)
        if not self._shown:
            empty = self._tk.Frame(self.inner, bg=BG)
            empty.grid(row=0, column=0, padx=30, pady=90)
            self._tk.Label(empty, text="Ничего не найдено", bg=BG, fg=TEXT,
                           font=ui_font(2, True)).pack()
            self._tk.Label(empty, text="Попробуйте изменить запрос", bg=BG, fg=MUTED,
                           font=ui_font(-1)).pack(pady=(8, 0))
            self._cards = []
        if keep is not None:
            for index, entry in enumerate(self._shown):
                if entry.get("ref") == keep.get("ref"):
                    self._select(index)
                    break
        self.canvas.yview_moveto(0)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._update_hint()

    def _double_click(self, index: int) -> None:
        self._select(index)
        self.apply_selected()

    def _thumbnail(self, entry: dict[str, Any]):
        key = _image_key("card", entry.get("preview"))
        if key not in self._images:
            self._images[key] = load_image(entry.get("preview"),
                                           (CARD_W - 4, THUMB_H - 4), fill=True, radius=11)
        return self._images[key]

    def _select(self, index: int) -> None:
        if index >= len(self._shown):
            return
        self._selected = index
        for position, card in enumerate(self._cards):
            card.set_selected(position == index)
        self._show_sidebar(self._shown[index])
        self._load_props(self._shown[index])
        self._set_selection_enabled(True)
        self._update_hint()

    def _show_sidebar(self, entry: dict[str, Any]) -> None:
        key = _image_key("preview", entry.get("preview"))
        if key not in self._images:
            self._images[key] = load_image(entry.get("preview"), (PREVIEW_W, PREVIEW_H),
                                           fill=True, radius=14)
        self._draw_sidebar_preview(self._images[key])
        self.title_label.configure(text=entry.get("title") or "Без названия")
        bits = [TYPE_NAMES.get(entry.get("type") or "", entry.get("type") or "?")]
        if entry.get("id"):
            bits.append(f"ID {entry['id']}")
        if entry.get("audio"):
            bits.append("со звуком")
        if not entry.get("supported"):
            bits.append("не поддерживается рендерером")
        self.meta_label.configure(text="  ·  ".join(bits))
        tags = entry.get("tags") or []
        self.tags_label.configure(text="  ·  ".join(tags[:6]))

    def _draw_sidebar_preview(self, photo) -> None:
        c = self._sidebar_preview
        c.delete("all")
        if photo is not None:
            c.create_image(0, 0, image=photo, anchor="nw")
        else:
            rounded_rect(c, 0, 0, PREVIEW_W, PREVIEW_H, 14, fill=FIELD, outline=BORDER, width=1)
            c.create_text(PREVIEW_W / 2, PREVIEW_H / 2 - 6, text="Превью",
                          fill=FAINT, font=ui_font(1, True))
            c.create_text(PREVIEW_W / 2, PREVIEW_H / 2 + 16, text="нажмите, чтобы открыть",
                          fill=FAINT, font=ui_font(-2))

    def _selected_entry(self) -> dict[str, Any] | None:
        if self._selected is None or self._selected >= len(self._shown):
            return None
        return self._shown[self._selected]

    def run(self) -> int:
        self.root.mainloop()
        return 0


def check_display() -> str | None:
    """Проверяет, что окно можно открыть. Возвращает текст ошибки или None."""
    import os

    if os.environ.get("DISPLAY"):
        return None
    if os.environ.get("WAYLAND_DISPLAY"):
        return (
            "На Wayland окно выбора работает через XWayland, но переменная DISPLAY не задана.\n"
            "Проверьте, что XWayland включён (в KDE: Параметры системы → Дисплей и монитор), "
            "и запускайте `wpe-linux picker` из терминала в графической сессии."
        )
    return "Не найден графический дисплей. Запускайте `wpe-linux picker` в графической сессии."


def _picker_choice() -> str:
    """Какое окно открывать: переменная WPE_PICKER, иначе ui.picker в конфиге."""
    env = os.environ.get("WPE_PICKER", "").strip().lower()
    if env in ("gtk", "tk"):
        return env
    try:
        from .config import Config

        value = str(Config.load(create=False).data.get("ui", {}).get("picker", "auto")).lower()
    except Exception:
        value = "auto"
    return value if value in ("gtk", "tk") else "auto"


def run_picker(request: Callable[..., dict]) -> int:
    """Окно выбора: GTK 4 по умолчанию, Tk — запасной вариант.

    WPE_PICKER=tk принудительно включает Tk. Если GTK или PyGObject недоступны,
    либо нет графического дисплея, открывается Tk.
    """
    choice = _picker_choice()
    if choice != "tk":
        from . import gtk_common

        if gtk_common.available() and gtk_common.display_problem() is None:
            from .gtk_picker import run_gtk_picker

            return run_gtk_picker(request)
        if choice == "gtk":
            print("Окно GTK 4 недоступно (нет PyGObject или дисплея), открываю Tk.")
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("Нужен tkinter. Установите его: sudo dnf install python3-tkinter")
        return 1
    problem = check_display()
    if problem:
        print(problem)
        return 1
    try:
        return PickerApp(request).run()
    except tkinter.TclError as exc:
        print(f"Не удалось открыть окно: {exc}")
        return 1
