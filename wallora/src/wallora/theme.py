"""Palette and sizes of the picker UI.

No GUI-library dependencies: the GTK window (gtk_picker.py) and shared logic use these values.
"""

from __future__ import annotations

# ----- palette -----------------------------------------------------------
#
# One neutral dark background, several surface levels and one accent color.
# No gradients or extra colors: the UI should stay out of the way of the wallpapers.

BG = "#0a0c10"
SURFACE = "#11141a"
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
BUTTON_GAP = 8  # same gap between buttons in all panels
PAD_X = 14      # horizontal text padding inside every text button, chip, dropdown and nav row
ICON_GAP = 8    # gap between an icon and its text inside a button
