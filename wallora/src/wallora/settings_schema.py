"""Sections and labels of the global settings for the GTK window.

Pure data (no GUI libraries): field groups, mode labels and hints. Setting keys are the same as in the daemon
(set-global / get-global).
"""

from __future__ import annotations

from typing import Any, Callable

from .i18n import tr
from .options import OPTIONS

# Field and choice labels come from the options.py registry.
FIELD_LABELS: dict[str, str] = {name: option.label for name, option in OPTIONS.items()}
CHOICE_LABELS: dict[str, list[tuple[str, str]]] = {
    name: list(option.choice_labels) for name, option in OPTIONS.items() if option.kind == "choice"
}

# Sections and field order on the settings page.
LAYOUT: list[tuple[str, list[str]]] = [
    ("Качество и память", ["render_scale", "transcode_video", "texture_quality", "texture_filter"]),
    ("Цвет", ["color_scheme", "color_temperature", "brightness", "contrast", "saturation"]),
    ("Воспроизведение", ["fps", "scaling", "clamping", "hwdec", "layer"]),
    ("Звук", ["muted", "volume", "audio_reactive", "automute"]),
    ("Интерактивность", ["interactive", "parallax", "particles"]),
    ("Паузы", ["pause_on_fullscreen", "pause_on_window", "fullscreen_action", "fullscreen_pause_only_active"]),
    ("Экономия ресурсов", ["battery_action", "battery_fps", "pause_on_lock", "pause_on_idle", "low_priority"]),
    ("Система", ["backend", "desktop_icons", "fullscreen_check"]),  # kde_icons: experimental, see CLI/config
]


def _build_groups() -> list[tuple[str, list[tuple]]]:
    """Builds GROUPS in their previous form: (key, label, kind, parameters)."""
    groups: list[tuple[str, list[tuple]]] = []
    for title, keys in LAYOUT:
        rows: list[tuple] = []
        for key in keys:
            option = OPTIONS[key]
            label = FIELD_LABELS[key]
            if option.kind == "scale":
                rows.append((key, label, "float", (option.lo, option.hi, 0.05, False)))
            elif option.kind == "int":
                rows.append((key, label, "int", (option.lo, option.hi)))
            elif option.kind == "choice":
                rows.append((key, label, "choice", CHOICE_LABELS[key]))
            elif option.kind == "bool":
                rows.append((key, label, "bool", None))
            elif option.kind == "text":
                rows.append((key, label, "text", None))
            else:
                raise ValueError(f"No form control for {key!r} ({option.kind})")
        groups.append((title, rows))
    return groups


GROUPS: list[tuple[str, list[tuple]]] = _build_groups()

MODE_LABELS = [
    ("performance", "Производительность"),
    ("balanced", "Баланс"),
    ("quality", "Качество"),
    ("custom", "Свой"),
]
MODE_HINTS = {
    "performance": "Минимум нагрузки: 30 FPS, без звука и эффектов; на батарее 15 FPS, пауза при блокировке, простое (10 мин) и развёрнутом окне, низкий приоритет.",
    "balanced": "Золотая середина: 30 FPS, звук и эффекты включены; на батарее 20 FPS, пауза при блокировке и развёрнутом окне, низкий приоритет.",
    "quality": "Максимум красоты: 60 FPS, все эффекты, без ограничений на батарее и без пауз при блокировке, простое и открытых окнах.",
    "custom": "Ваши собственные значения на вкладках слева.",
}


def detect_mode(current: dict[str, Any]) -> str:
    """Determines which mode matches the current global settings."""
    from .config import PRESETS

    for name, values in PRESETS.items():
        if all(current.get(key) == value for key, value in values.items()):
            return name
    return "custom"


def mode_changes(mode: str) -> tuple[str, dict[str, Any]]:
    """What choosing a performance mode does: the hint text and the values it sets.

    "custom" sets nothing.  Both settings windows call this, so the presets and
    their descriptions live in one place.
    """
    from .config import PRESETS

    return MODE_HINTS.get(mode, ""), dict(PRESETS.get(mode, {}))


def save_global(read_values: Callable[[], dict[str, Any]],
                request: Callable[..., dict]) -> tuple[dict | None, str | None]:
    """Read the form and send it to the daemon.

    Returns (result, None) on success or (None, message for the user).  The
    windows show the message however they like (label or dialog).
    """
    try:
        values = read_values()
    except ValueError as exc:
        return None, f"{tr('Проверьте значения: ')}{exc}"
    try:
        return request("set-global", values=values), None
    except SystemExit as exc:
        return None, str(exc) or tr("Не удалось сохранить")


def save_language(request: Callable[..., dict], code: str) -> tuple[str | None, str | None]:
    """Ask the daemon to store the language; returns (code, None) or (None, message)."""
    try:
        result = request("set-language", language=code)
    except SystemExit as exc:
        return None, str(exc) or tr("Не удалось сохранить")
    return (result or {}).get("language", code), None


STEAM_PAGE = "steam"
SETTINGS_NOTE = "Изменения сохраняются сразу для всех обоев"
STEAM_NOTE = "Ключ сохраняется кнопкой «Сохранить» на этой странице"
