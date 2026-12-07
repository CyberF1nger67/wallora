"""Разделы и подписи общих настроек: одна таблица для Tk и GTK.

Чистые данные (без tkinter): группы полей, подписи режимов и подсказки. Порядок
полей и тексты совпадают с Tk-версией; ключи настроек — те же, что у демона
(set-global / get-global).
"""

from __future__ import annotations

from typing import Any

SCALING_LABELS = [("fill", "Заполнить"), ("fit", "Вписать"), ("stretch", "Растянуть"), ("default", "По умолчанию")]
CLAMP_LABELS = [("clamp", "Clamp"), ("border", "Border"), ("repeat", "Repeat")]
HWDEC_LABELS = [("auto", "Авто"), ("no", "Выключено"), ("nvdec-copy", "NVDEC (copy)")]
TEXTURE_QUALITY_LABELS = [("full", "Полное"), ("half", "Половина (1/2, экономия VRAM)"), ("quarter", "Четверть (1/4)")]
TEXTURE_FILTER_LABELS = [("default", "Как в движке"), ("linear", "Линейная, без анизотропии"),
                         ("nearest", "Ближайший пиксель (резко, как в пиксель-арте)")]
LAYER_LABELS = [("auto", "Авто"), ("background", "Фон"), ("bottom", "Ниже окон"), ("top", "Выше окон"), ("overlay", "Поверх всего")]
FULLSCREEN_LABELS = [
    ("pause", "Пауза (память остаётся занятой)"),
    ("unload", "Выгрузить (освободить видеопамять)"),
    ("none", "Ничего не делать"),
]
BATTERY_LABELS = [
    ("none", "Ничего не делать"),
    ("limit_fps", "Снизить FPS"),
    ("pause", "Поставить на паузу"),
]
WINDOW_LABELS = [
    ("none", "Не реагировать"),
    ("maximized", "Окно развёрнуто на весь монитор"),
    ("any", "Любое открытое окно"),
]
BACKEND_LABELS = [
    ("auto", "Авто"),
    ("layer-shell", "Layer-shell (KWin, Niri, wlroots)"),
    ("x11-desktop", "XWayland-окно (GNOME)"),
    ("x11-root", "Чистый X11"),
]

# (ключ, подпись, вид, параметры). Вид: int, bool, choice, text.
GROUPS: list[tuple[str, list[tuple]]] = [
    ("Качество и память", [
        ("render_scale", "Масштаб рендера (меньше VRAM, мягче картинка)", "float", (0.25, 1.0, 0.05, False)),
        ("transcode_video", "Перекодировать видео под разрешение монитора", "bool", None),
        ("texture_quality", "Качество текстур", "choice", TEXTURE_QUALITY_LABELS),
        ("texture_filter", "Фильтрация текстур (сглаживание)", "choice", TEXTURE_FILTER_LABELS),
    ]),
    ("Воспроизведение", [
        ("fps", "Лимит FPS", "int", (1, 480)),
        ("scaling", "Масштабирование", "choice", SCALING_LABELS),
        ("clamping", "Края изображения", "choice", CLAMP_LABELS),
        ("hwdec", "Аппаратное декодирование", "choice", HWDEC_LABELS),
        ("layer", "Слой", "choice", LAYER_LABELS),
    ]),
    ("Звук", [
        ("muted", "Без звука", "bool", None),
        ("volume", "Громкость", "int", (0, 100)),
        ("audio_reactive", "Реакция на звук", "bool", None),
        ("automute", "Выключать звук, когда окно не активно", "bool", None),
    ]),
    ("Интерактивность", [
        ("interactive", "Реакция на мышь", "bool", None),
        ("parallax", "Параллакс", "bool", None),
        ("particles", "Частицы", "bool", None),
    ]),
    ("Паузы", [
        ("pause_on_fullscreen", "Реагировать на полноэкранные окна", "bool", None),
        ("pause_on_window", "Пауза, когда открыто обычное окно (GNOME, Niri)", "choice", WINDOW_LABELS),
        ("fullscreen_action", "Что делать при полноэкранном окне (фулскрин)", "choice", FULLSCREEN_LABELS),
        ("fullscreen_pause_only_active", "Только на активном мониторе", "bool", None),
    ]),
    ("Экономия ресурсов", [
        ("battery_action", "При работе от батареи", "choice", BATTERY_LABELS),
        ("battery_fps", "FPS на батарее", "int", (1, 240)),
        ("pause_on_lock", "Пауза, когда экран заблокирован", "bool", None),
        ("pause_on_idle", "Пауза при простое, минут (0 — выключено)", "int", (0, 1440)),
        ("low_priority", "Низкий приоритет процесса (меньше мешает играм и работе)", "bool", None),
    ]),
    ("Система", [
        ("backend", "Бэкенд отображения", "choice", BACKEND_LABELS),
        ("desktop_icons", "Значки на рабочем столе (включать расширение GNOME автоматически)", "bool", None),
        ("kde_icons", "KDE: показывать значки рабочего стола поверх обоев (экспериментально)", "bool", None),
        ("fullscreen_check", "Команда-детектор полноэкранного окна", "text", None),
    ]),
]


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
