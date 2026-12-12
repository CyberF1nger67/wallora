"""Single registry of user-facing settings.

Every setting is described once here.  The key sets used by the config,
the daemon, the CLI and the picker (WALLPAPER_KEYS, GLOBAL_KEYS, CHOICES, ...)
and the value validation are all derived from this table, so adding an option
means adding one line.

Scopes:
    engine     engine-wide setting, edited in the picker's "General settings"
               window (the wallpaper settings are also global defaults)
    wallpaper  stored per wallpaper, follows the wallpaper to any monitor
    display    may be overridden for a single display

Kinds:
    bool       True/False, accepts "true"/"off"/1 and similar strings
    int        integer clamped to [lo, hi]
    scale      float in [lo, hi]; out-of-range values are rejected, not clamped
    choice     one of ``choices``
    text       free string, stripped
    object     mapping of property name -> value (wallpaper properties)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Option:
    name: str
    kind: str
    label: str = ""                              # text shown next to the control
    choices: tuple[str, ...] = ()
    choice_labels: tuple[tuple[str, str], ...] = ()   # (value, text) pairs for choice options
    lo: float | None = None
    hi: float | None = None
    engine: bool = False
    wallpaper: bool = False
    display: bool = False


def _bool(name: str, label: str, *, engine: bool = True, wallpaper: bool = False, display: bool = False) -> Option:
    return Option(name, "bool", label=label, engine=engine, wallpaper=wallpaper, display=display)


def _choice(name: str, label: str, pairs: tuple[tuple[str, str], ...], *, engine: bool = True,
            wallpaper: bool = False, display: bool = False) -> Option:
    return Option(name, "choice", label=label, choices=tuple(code for code, _ in pairs), choice_labels=pairs,
                  engine=engine, wallpaper=wallpaper, display=display)


def _int(name: str, label: str, lo: int, hi: int, *, engine: bool = True, wallpaper: bool = False,
         display: bool = False) -> Option:
    return Option(name, "int", label=label, lo=lo, hi=hi, engine=engine, wallpaper=wallpaper, display=display)


SCALING = (("fill", "Заполнить"), ("fit", "Вписать"), ("stretch", "Растянуть"), ("default", "По умолчанию"))
CLAMP = (("clamp", "Clamp"), ("border", "Border"), ("repeat", "Repeat"))
HWDEC = (("auto", "Авто"), ("no", "Выключено"), ("nvdec-copy", "NVDEC (copy)"))
TEXTURE_QUALITY = (("full", "Полное"), ("half", "Половина (1/2, экономия VRAM)"), ("quarter", "Четверть (1/4)"))
TEXTURE_FILTER = (("default", "Как в движке"), ("linear", "Линейная, без анизотропии"),
                  ("nearest", "Ближайший пиксель (резко, как в пиксель-арте)"))
COLOR_SCHEME = (("default", "Как в обоях"), ("grayscale", "Оттенки серого"),
                ("sepia", "Сепия"), ("invert", "Негатив"))
LAYER = (("auto", "Авто"), ("background", "Фон"), ("bottom", "Ниже окон"), ("top", "Выше окон"),
         ("overlay", "Поверх всего"))
FULLSCREEN = (("pause", "Пауза (память остаётся занятой)"), ("unload", "Выгрузить (освободить видеопамять)"),
              ("none", "Ничего не делать"))
BATTERY = (("none", "Ничего не делать"), ("limit_fps", "Снизить FPS"), ("pause", "Поставить на паузу"))
WINDOW = (("none", "Не реагировать"), ("maximized", "Окно развёрнуто на весь монитор"), ("any", "Любое открытое окно"))
BACKEND = (("auto", "Авто"), ("layer-shell", "Layer-shell (KWin, Niri, wlroots)"),
           ("x11-desktop", "XWayland-окно (GNOME)"), ("x11-root", "Чистый X11"))


# Wallpaper settings are also engine-wide defaults and may be overridden per display.
_WALLPAPER_OPTIONS = (
    _int("fps", "Лимит FPS", 1, 480, wallpaper=True, display=True),
    _int("volume", "Громкость", 0, 100, wallpaper=True, display=True),
    _choice("scaling", "Масштабирование", SCALING, wallpaper=True, display=True),
    _choice("clamping", "Края изображения", CLAMP, wallpaper=True, display=True),
    _choice("hwdec", "Аппаратное декодирование", HWDEC, wallpaper=True, display=True),
    _choice("fullscreen_action", "Что делать при полноэкранном окне (фулскрин)", FULLSCREEN,
            wallpaper=True, display=True),
    _choice("layer", "Слой", LAYER, wallpaper=True, display=True),
    _choice("color_scheme", "Цветовая схема", COLOR_SCHEME, wallpaper=True, display=True),
    _int("color_temperature", "Температура (холодные ↔ тёплые)", -100, 100, wallpaper=True, display=True),
    _int("brightness", "Яркость", -100, 100, wallpaper=True, display=True),
    _int("contrast", "Контраст", -100, 100, wallpaper=True, display=True),
    _int("saturation", "Насыщенность", -100, 100, wallpaper=True, display=True),
    _bool("muted", "Без звука", wallpaper=True, display=True),
    _bool("audio_reactive", "Реакция на звук", wallpaper=True, display=True),
    _bool("automute", "Выключать звук, когда окно не активно", wallpaper=True, display=True),
    _bool("interactive", "Реакция на мышь", wallpaper=True, display=True),
    _bool("parallax", "Параллакс", wallpaper=True, display=True),
    _bool("particles", "Частицы", wallpaper=True, display=True),
    _bool("pause_on_fullscreen", "Реагировать на полноэкранные окна", wallpaper=True, display=True),
    _bool("fullscreen_pause_only_active", "Только на активном мониторе", wallpaper=True, display=True),
    Option("properties", "object", wallpaper=True, display=True, engine=False),
)

# Settings that only exist engine-wide.
_ENGINE_OPTIONS = (
    _bool("pause_on_battery", "Пауза при работе от батареи", display=True),
    _choice("battery_action", "При работе от батареи", BATTERY),
    _int("battery_fps", "FPS на батарее", 1, 240),
    _bool("pause_on_lock", "Пауза, когда экран заблокирован"),
    _int("pause_on_idle", "Пауза при простое, минут (0 — выключено)", 0, 1440),
    _bool("low_priority", "Низкий приоритет процесса (меньше мешает играм и работе)"),
    _choice("pause_on_window", "Пауза, когда открыто обычное окно (GNOME, Niri)", WINDOW),
    _bool("kde_icons", "KDE: показывать значки рабочего стола поверх обоев (экспериментально)"),
    _bool("desktop_icons", "Значки на рабочем столе (включать расширение GNOME автоматически)"),
    _choice("backend", "Бэкенд отображения", BACKEND),
    Option("fullscreen_check", "text", label="Команда-детектор полноэкранного окна", engine=True),
    Option("render_scale", "scale", label="Масштаб рендера (меньше VRAM, мягче картинка)",
           lo=0.25, hi=1.0, engine=True),
    _bool("transcode_video", "Перекодировать видео под разрешение монитора"),
    _choice("texture_quality", "Качество текстур", TEXTURE_QUALITY),
    _choice("texture_filter", "Фильтрация текстур (сглаживание)", TEXTURE_FILTER),
)

OPTIONS: dict[str, Option] = {opt.name: opt for opt in (*_WALLPAPER_OPTIONS, *_ENGINE_OPTIONS)}

# Keys that are stored on a display entry but are not user settings.
DISPLAY_EXTRA_KEYS = frozenset({"enabled", "extra_args", "env"})

# Keys whose stored value is a boolean; normalise() coerces them.
BOOLEAN_EXTRA_KEYS = frozenset({"enabled"})

WALLPAPER_KEYS = frozenset(o.name for o in OPTIONS.values() if o.wallpaper)
GLOBAL_KEYS = frozenset(o.name for o in OPTIONS.values() if o.engine)
GLOBAL_EXTRA_KEYS = GLOBAL_KEYS - WALLPAPER_KEYS
DISPLAY_OVERRIDES = frozenset(o.name for o in OPTIONS.values() if o.display) | DISPLAY_EXTRA_KEYS
BOOLEAN_KEYS = frozenset(o.name for o in OPTIONS.values() if o.kind == "bool") | BOOLEAN_EXTRA_KEYS
CHOICES: dict[str, set[str]] = {o.name: set(o.choices) for o in OPTIONS.values() if o.kind == "choice"}


def to_bool(value: Any, default: bool = False) -> bool:
    """Setting value as a bool. None → default; strings "1/true/yes/on" → True.

    The only function of its kind: both the registry and the engine use it.
    """
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def coerce_option(option: Option, value: Any) -> Any:
    """Validate ``value`` against ``option`` and return it in its stored type."""
    kind = option.kind
    if kind == "bool":
        return to_bool(value)
    if kind == "int":
        return max(int(option.lo), min(int(option.hi), int(value)))
    if kind == "scale":
        scale = float(value)
        if not option.lo <= scale <= option.hi:
            raise ValueError(f"{option.name} must be between {option.lo} and {option.hi}")
        return round(scale, 3)
    if kind == "choice":
        text = str(value)
        if text not in option.choices:
            raise ValueError(f"{option.name} must be one of {', '.join(sorted(option.choices))}")
        return text
    if kind == "text":
        return str(value or "").strip()
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{option.name} must be an object")
        result: dict[str, Any] = {}
        for prop, item in value.items():
            if isinstance(item, (bool, int, float)):
                result[str(prop)] = item
            elif item is not None:
                result[str(prop)] = str(item)
        return result
    raise ValueError(f"Unsupported setting {option.name!r}")
