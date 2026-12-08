"""Picker logic that does not depend on the widget set.

Filtering the list, monitor labels, text shortening and keys for comparing
cards. No GUI imports here.
"""

from __future__ import annotations
from .i18n import tr

from typing import Any

def cover_geometry(src_w: int, src_h: int, target_w: int, target_h: int) -> tuple[int, int, int, int]:
    """Size of the scaled image and the crop offset to fill the area.

    Works like CSS cover: keeps proportions and crops the excess at the center.
    Returns (scaled_w, scaled_h, left, top). Pure arithmetic, no GUI, which is
    why the GTK window uses it.
    """
    scale = max(target_w / src_w, target_h / src_h)
    scaled_w = max(target_w, round(src_w * scale))
    scaled_h = max(target_h, round(src_h * scale))
    return scaled_w, scaled_h, (scaled_w - target_w) // 2, (scaled_h - target_h) // 2


TYPE_NAMES = {"scene": "сцена", "video": "видео", "web": "веб", "application": "приложение"}

def filter_entries(entries: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Filters wallpapers by substring in the name, id, ref or tags."""
    needle = query.strip().lower()
    if not needle:
        return list(entries)
    result = []
    for entry in entries:
        haystack = " ".join(
            str(part or "")
            for part in (entry.get("title"), entry.get("id"), entry.get("ref"), *(entry.get("tags") or []))
        ).lower()
        if needle in haystack:
            result.append(entry)
    return result


def display_choices(displays: list[dict[str, Any]]) -> list[str]:
    names = ["all"]
    if any(d.get("primary") for d in displays):
        names.append("primary")
    names.extend(d["name"] for d in displays if d.get("name"))
    return names


def display_label(code: str) -> str:
    """Human-readable monitor name for a dropdown list."""
    if code == "all":
        return tr("Все мониторы")
    if code == "primary":
        return tr("Основной")
    return code


def short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ----- form field values ------------------------------------------------
#
# Logic for GTK (gtk_forms.py): how to show
# a value in a field and how to turn the field text back into a value.

def field_text(kind: str, extra, value) -> str:
    """Text for a text field, or the label of the selected item for a choice."""
    if kind == "choice":
        pairs = list(extra)
        labels = dict(pairs)
        if value is None:
            return pairs[0][1] if pairs else ""
        return labels.get(str(value), str(value))
    if kind in ("int", "float"):
        return str(value if value is not None else extra[0])
    return "" if value is None else str(value)


def parse_field(kind: str, extra, raw):
    """Field value from raw input: bool for bool, label (choice) or text.

    For int and float raises ValueError if the input is not a number.
    """
    if kind == "bool":
        return bool(raw)
    if kind == "int":
        return int(float(raw))
    if kind == "float":
        text = str(raw).strip()
        return int(float(text)) if extra[3] else float(text)
    if kind == "choice":
        return next((code for code, label in extra if label == raw), raw)
    return raw


# ----- wallpaper properties from project.json ----------------------------

# Long ASCII blocks without spaces (links, base64 chunks from the author's description)
# are unreadable and only bloat the label. Chinese text is not caught by this filter.
_OPAQUE_BLOB = None


def plain_text(text: str) -> str:
    """Turn a Wallpaper Engine description (it may hold HTML) into readable plain text."""
    import html
    import re

    global _OPAQUE_BLOB
    if _OPAQUE_BLOB is None:
        _OPAQUE_BLOB = re.compile(r"[A-Za-z0-9+/=_.%?&:#\-]{40,}")

    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = _OPAQUE_BLOB.sub("…", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def property_field(item: dict[str, Any]) -> tuple[str, Any]:
    """Kind and parameters of the field for a wallpaper property from project.json."""
    kind = str(item.get("type") or "")
    if kind == "bool":
        return "bool", None
    if kind == "slider":
        low = item.get("min", 0)
        high = item.get("max", 1)
        step = item.get("step", 1 if isinstance(low, int) and isinstance(high, int) else 0.01)
        as_int = isinstance(low, int) and isinstance(step, int)
        return "float", (low, high, step, as_int)
    if kind == "combo":
        options = item.get("options") or []
        pairs = [(str(o.get("value")), str(o.get("label") or o.get("value"))) for o in options if isinstance(o, dict)]
        return "choice", pairs
    if kind in {"", "text", "group", "info"}:
        return "info", None
    # textinput, color (hex text), file and directory paths: editable as text.
    return "text", None
