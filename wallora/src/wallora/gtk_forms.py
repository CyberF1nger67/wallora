"""Поля формы для GTK 4: свойства обоев и общие настройки.

Логика значений лежит в pickerlogic (field_text / parse_field), поэтому
число, bool, выбор и текст читаются и записываются одинаково во всех окнах.
Два режима раскладки: stacked — подпись над контролом (панель свойств),
inline — подпись слева, контрол справа, под строкой разделитель (настройки).
"""

from __future__ import annotations

from typing import Any

from . import theme
from .gtk_common import Gtk, Pango, dropdown_from_strings, hairline
from .i18n import tr
from .pickerlogic import field_text, parse_field

CONTROL_W = {"int": 110, "float": 110, "choice": 240, "text": 240}
INLINE_CONTROL_W = {"int": 110, "float": 110, "choice": 220, "text": 220}


class GtkFieldForm:
    """Набор полей; умеет собрать значения обратно в словарь."""

    def __init__(self, stacked: bool) -> None:
        self.stacked = stacked
        self._fields: list[tuple[str, str, Any, Any, Any]] = []  # key, kind, widget, extra, getter

    def add(self, box: Gtk.Box, key: str, label: str, kind: str, extra: Any, value: Any) -> None:
        """Добавляет поле в box. Для kind == info вызывайте add_info."""
        # Подписи приходят из options.py на русском: переводим один раз, здесь,
        # чтобы выбор, чтение и разбор значения видели одни и те же строки.
        label = tr(label)
        if kind == "choice":
            extra = [(code, tr(text)) for code, text in extra]
        widget = _control(kind, extra, value, stacked=self.stacked)
        getter = _getter(kind, extra, widget)
        if self.stacked:
            caption = Gtk.Label(label=label, xalign=0)
            caption.set_wrap(True)
            caption.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            caption.set_max_width_chars(34)
            caption.add_css_class("muted" if kind != "bool" else "heading")
            caption.set_margin_top(10)
            caption.set_margin_bottom(4)
            box.append(caption)
            if kind == "bool":
                widget.set_halign(Gtk.Align.START)
                widget.set_margin_bottom(8)
            box.append(widget)
        else:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            row.set_margin_top(12)
            row.set_margin_bottom(12)
            caption = Gtk.Label(label=label, xalign=0)
            caption.set_wrap(True)
            caption.set_hexpand(True)
            caption.set_max_width_chars(44)
            row.append(caption)
            widget.set_valign(Gtk.Align.CENTER)
            row.append(widget)
            box.append(row)
            box.append(hairline())
        self._fields.append((key, kind, widget, extra, getter))

    def add_info(self, box: Gtk.Box, text: str) -> None:
        label = Gtk.Label(label=text, xalign=0)
        label.set_wrap(True)
        # Перенос по символам: строка без пробелов (ссылка, код) тоже переносится
        # и не раздвигает панель.
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_max_width_chars(34)
        label.add_css_class("muted")
        label.set_margin_top(10)
        label.set_margin_bottom(2)
        box.append(label)

    def set_value(self, key: str, value: Any) -> None:
        """Программно меняет значение поля (например, при выборе режима)."""
        for field_key, kind, widget, extra, _getter_fn in self._fields:
            if field_key != key:
                continue
            if kind == "bool":
                widget.set_active(bool(value))
            elif kind == "choice":
                labels = [label for _code, label in extra]
                text = field_text(kind, extra, value)
                if text in labels:
                    widget.set_selected(labels.index(text))
            else:
                widget.set_text(field_text(kind, extra, value))
            return

    def values(self) -> dict[str, Any]:
        """Значения всех полей; ValueError, если число введено неверно."""
        result: dict[str, Any] = {}
        for key, kind, _widget, extra, getter in self._fields:
            result[key] = parse_field(kind, extra, getter())
        return result


def _control(kind: str, extra: Any, value: Any, stacked: bool):
    if kind == "bool":
        switch = Gtk.Switch()
        switch.set_active(bool(value))
        switch.set_valign(Gtk.Align.CENTER)  # иначе растягивается на всю строку
        return switch
    if kind == "choice":
        pairs = list(extra)
        labels = [label for _code, label in pairs]
        # Кнопка показывает подпись с многоточием (иначе минимальная ширина равна
        # самой длинной подписи и панель вылезает за край); список полный.
        dropdown = dropdown_from_strings(labels)
        dropdown.set_size_request(CONTROL_W["choice"] if stacked else INLINE_CONTROL_W["choice"],
                                  theme.CONTROL_H)
        text = field_text(kind, extra, value)
        if text in labels:
            dropdown.set_selected(labels.index(text))
        return dropdown
    entry = Gtk.Entry()
    entry.set_text(field_text(kind, extra, value))
    width = (CONTROL_W if stacked else INLINE_CONTROL_W).get(kind, 240)
    entry.set_size_request(width, theme.CONTROL_H)
    return entry


def _getter(kind: str, extra: Any, widget):
    if kind == "bool":
        return widget.get_active
    if kind == "choice":
        labels = [label for _code, label in extra]
        return lambda: labels[widget.get_selected()] if widget.get_selected() < len(labels) else ""
    return lambda: widget.get_text()
