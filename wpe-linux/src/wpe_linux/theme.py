"""Палитра и размеры интерфейса пикера.

Без зависимостей от Tk: одинаковые значения используют и Tk-версия
(widgets.py), и GTK-версия (gtk_picker.py).
"""

from __future__ import annotations

# ----- палитра -----------------------------------------------------------
#
# Один нейтральный тёмный фон, несколько уровней поверхностей и один акцент.
# Никаких градиентов и лишних цветов: интерфейс должен уступать обоям.

BG = "#0a0c10"
SURFACE = "#11141a"
PANEL = SURFACE  # совместимость со старыми именами
SURFACE_2 = "#161a22"
CARD_HOVER = "#1c212b"
FIELD = "#151922"
BORDER = "#242a36"
BORDER_HOVER = "#333b4c"
TEXT = "#eef1f7"
MUTED = "#8a93a7"
FAINT = "#5c6478"
ACCENT = "#4d8dff"
ACCENT_HOVER = "#6ea3ff"
ACCENT_SOFT = "#172844"
ACCENT_TEXT = "#07101e"
GOOD = "#4cc38a"
DANGER = "#ff6b72"

RADIUS = 12

# One height for every control in a row (buttons, fields, selects, icon buttons),
# so toolbars and footers line up.
CONTROL_H = 36
# Every text button is at least this wide, so short labels do not look cramped.
BUTTON_MIN_W = 112
BUTTON_GAP = 8  # одинаковый зазор между кнопками во всех панелях
