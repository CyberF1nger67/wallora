"""Разделы и подписи общих настроек: одна таблица для Tk и GTK.

Чистые данные (без tkinter): группы полей, подписи режимов и подсказки. Порядок
полей и тексты совпадают с Tk-версией; ключи настроек — те же, что у демона
(set-global / get-global).
"""

from __future__ import annotations

from typing import Any

from .options import OPTIONS

# Подписи полей и вариантов выбора берутся из реестра options.py.
FIELD_LABELS: dict[str, str] = {name: option.label for name, option in OPTIONS.items()}
CHOICE_LABELS: dict[str, list[tuple[str, str]]] = {
    name: list(option.choice_labels) for name, option in OPTIONS.items() if option.kind == "choice"
}

# Разделы и порядок полей на странице настроек.
LAYOUT: list[tuple[str, list[str]]] = [
    ("Качество и память", ["render_scale", "transcode_video", "texture_quality", "texture_filter"]),
    ("Воспроизведение", ["fps", "scaling", "clamping", "hwdec", "layer"]),
    ("Звук", ["muted", "volume", "audio_reactive", "automute"]),
    ("Интерактивность", ["interactive", "parallax", "particles"]),
    ("Паузы", ["pause_on_fullscreen", "pause_on_window", "fullscreen_action", "fullscreen_pause_only_active"]),
    ("Экономия ресурсов", ["battery_action", "battery_fps", "pause_on_lock", "pause_on_idle", "low_priority"]),
    ("Система", ["backend", "desktop_icons", "kde_icons", "fullscreen_check"]),
]


def _build_groups() -> list[tuple[str, list[tuple]]]:
    """Собирает GROUPS в прежнем виде: (ключ, подпись, вид, параметры)."""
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
    """Определяет, какому режиму соответствуют текущие общие настройки."""
    from .config import PRESETS

    for name, values in PRESETS.items():
        if all(current.get(key) == value for key, value in values.items()):
            return name
    return "custom"


STEAM_PAGE = "steam"
SETTINGS_NOTE = "Изменения сохраняются сразу для всех обоев"
STEAM_NOTE = "Ключ сохраняется кнопкой «Сохранить» на этой странице"
