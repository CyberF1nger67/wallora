"""Interface language: Russian (default) or English.

Russian text is the source language: the Russian string itself is the key, so a
string that has no English entry is shown as it is. ``tr`` reads the language at
call time, so strings must be translated inside functions, not at import time.
"""

from __future__ import annotations

LANGUAGES = ("ru", "en")
# Код выхода пикера, означающий «перезапустить на новом языке».
LANGUAGE_RESTART_CODE = 75
DEFAULT_LANGUAGE = "ru"

_language = DEFAULT_LANGUAGE


def _language_file():
    from . import paths

    return paths.CONFIG_DIR / "language"


def load_saved_language() -> str:
    """The language chosen in the settings window; Russian if nothing was saved.

    Kept in its own file, not in config.json: the daemon rewrites config.json
    from memory, which would silently undo the choice.
    """
    try:
        return normalise_language(_language_file().read_text(encoding="utf-8").strip())
    except OSError:
        return DEFAULT_LANGUAGE


def save_language(code) -> str:
    code = normalise_language(code)
    path = _language_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code + "\n", encoding="utf-8")
    set_language(code)
    return code


def normalise_language(value) -> str:
    code = str(value or DEFAULT_LANGUAGE).strip().lower()
    return code if code in LANGUAGES else DEFAULT_LANGUAGE


def set_language(code) -> str:
    global _language
    _language = normalise_language(code)
    return _language


def get_language() -> str:
    return _language


def tr(text: str) -> str:
    if _language == "en":
        return _EN.get(text, text)
    return text


_EN: dict[str, str] = {
    "  ·  не скачано: ": "  ·  not downloaded: ",
    " (будет снято).": " (will be removed).",
    " из ": " of ",
    " на этой странице": " on this page",
    " подписок": " subscriptions",
    " — просмотр": " — preview",
    "Enter — применить": "Enter — apply",
    "Enter — применить   ·   ← / → — листать   ·   Esc — закрыть": "Enter — apply   ·   ← / → — browse   ·   Esc — close",
    "FPS на батарее": "FPS on battery",
    "KDE: показывать значки рабочего стола поверх обоев (экспериментально)": "KDE: show desktop icons over the wallpaper (experimental)",
    "Wallpaper Engine для Linux": "Wallpaper Engine for Linux",
    "XWayland-окно (GNOME)": "XWayland window (GNOME)",
    "» на ": "» on ",
    "» с диска?": "» from disk?",
    "Авто": "Auto",
    "Аппаратное декодирование": "Hardware decoding",
    "Баланс": "Balanced",
    "Без звука": "Muted",
    "Без названия": "Untitled",
    "Библиотека": "Library",
    "Ближайший пиксель (резко, как в пиксель-арте)": "Nearest pixel (sharp, like pixel art)",
    "Бэкенд отображения": "Display backend",
    "В библиотеке": "In library",
    "Ваши собственные значения на вкладках слева.": "Your own values on the tabs on the left.",
    "Воспроизведение": "Playback",
    "Вписать": "Fit",
    "Все мониторы": "All monitors",
    "Вставьте ссылку или id.": "Paste a link or id.",
    "Вставьте ссылку на страницу Workshop или её id.": "Paste a Workshop page link or its id.",
    "Выберите обои": "Choose a wallpaper",
    "Выберите обои для рабочего стола": "Choose a wallpaper for the desktop",
    "Выберите обои из библиотеки": "Choose a wallpaper from the library",
    "Выгрузить (освободить видеопамять)": "Unload (free video memory)",
    "Выключать звук, когда окно не активно": "Mute when the window is not active",
    "Выключено": "Off",
    "Выше окон": "Above windows",
    "Громкость": "Volume",
    "Дальше": "Next",
    "Для окна на GTK нужен PyGObject и GTK 4: ": "The GTK window needs PyGObject and GTK 4: ",
    "Добавить": "Add",
    "Жанры": "Genres",
    "Загрузка библиотеки…": "Loading library…",
    "Загрузка свойств…": "Loading properties…",
    "Загрузка…": "Loading…",
    "Закрыть": "Close",
    "Заполнить": "Fill",
    "Звук": "Sound",
    "Значки на рабочем столе (включать расширение GNOME автоматически)": "Desktop icons (enable the GNOME extension automatically)",
    "Золотая середина: 30 FPS, звук и эффекты включены; на батарее 20 FPS, пауза при блокировке и развёрнутом окне, низкий приоритет.": "Middle ground: 30 FPS, sound and effects on; on battery 20 FPS, paused when locked and when a window is maximized, low priority.",
    "Изменения сохраняются сразу для всех обоев": "Changes are saved immediately for all wallpapers",
    "Интерактивность": "Interactivity",
    "Как в движке": "As in the engine",
    "Качество": "Quality",
    "Качество и память": "Quality and memory",
    "Качество текстур": "Texture quality",
    "Ключ Steam": "Steam key",
    "Ключ Steam Web API": "Steam Web API key",
    "Ключ не задан. Без него магазин Workshop не работает.": "No key set. The Workshop store does not work without one.",
    "Ключ работает: Steam принял запрос.": "The key works: Steam accepted the request.",
    "Ключ сохраняется кнопкой «Сохранить» на этой странице": "The key is saved with the «Save» button on this page",
    "Ключ сохранён. Магазин Workshop обновится.": "Key saved. The Workshop store will refresh.",
    "Ключ сохранён: •••• ": "Key saved: •••• ",
    "Команда-детектор полноэкранного окна": "Fullscreen window detector command",
    "Края изображения": "Image edges",
    "Лимит FPS": "FPS limit",
    "Линейная, без анизотропии": "Linear, no anisotropy",
    "Любое открытое окно": "Any open window",
    "Магазин": "Store",
    "Магазин Workshop": "Workshop store",
    "Максимум красоты: 60 FPS, все эффекты, без ограничений на батарее и без пауз при блокировке, простое и открытых окнах.": "Maximum quality: 60 FPS, all effects, no battery limits and no pauses on lock, idle or open windows.",
    "Масштаб рендера (меньше VRAM, мягче картинка)": "Render scale (less VRAM, softer image)",
    "Масштабирование": "Scaling",
    "Минимум нагрузки: 30 FPS, без звука и эффектов; на батарее 15 FPS, пауза при блокировке, простое (10 мин) и развёрнутом окне, низкий приоритет.": "Minimum load: 30 FPS, no sound or effects; on battery 15 FPS, paused when locked, idle (10 min) or with a maximized window, low priority.",
    "Монитор": "Monitor",
    "Назад": "Back",
    "Найдено: ": "Found: ",
    "Найти": "Search",
    "Настройки": "Settings",
    "Не найден графический дисплей. Запустите `wpe-linux picker` в графической сессии.": "No graphical display found. Run `wpe-linux picker` in a graphical session.",
    "Не реагировать": "Ignore",
    "Не удалось выполнить команду": "The command failed",
    "Не удалось загрузить свойства.": "Could not load properties.",
    "Не удалось сохранить": "Could not save",
    "Не удалось сохранить ключ: ": "Could not save the key: ",
    "Не удалось удалить обои": "Could not delete the wallpaper",
    "Ниже окон": "Below windows",
    "Низкий приоритет процесса (меньше мешает играм и работе)": "Low process priority (interferes less with games and work)",
    "Ничего не выбрано": "Nothing selected",
    "Ничего не делать": "Do nothing",
    "Ничего не найдено": "Nothing found",
    "Новый ключ": "New key",
    "Нужен, чтобы в приложении работал магазин Workshop. Ключ бесплатный и привязан к вашему аккаунту Steam: получите его на steamcommunity.com/dev/apikey, войдя в Steam. Ключ хранится только на этом компьютере.": "Needed for the Workshop store to work in the app. The key is free and tied to your Steam account: get it at steamcommunity.com/dev/apikey while signed in to Steam. The key is stored only on this computer.",
    "Обновить библиотеку": "Refresh library",
    "Обоев: ": "Wallpapers: ",
    "Общие настройки сохранены и применены.": "General settings saved and applied.",
    "Общие параметры для всех обоев": "General settings for all wallpapers",
    "Окно выбора недоступно: ": "Picker unavailable: ",
    "Окно развёрнуто на весь монитор": "Window maximized to the whole monitor",
    "Основной": "Primary",
    "Отмена": "Cancel",
    "Ошибка: ": "Error: ",
    "Папка: ": "Folder: ",
    "Параллакс": "Parallax",
    "Пауза (память остаётся занятой)": "Pause (memory stays in use)",
    "Пауза при простое, минут (0 — выключено)": "Pause when idle, minutes (0 — off)",
    "Пауза при работе от батареи": "Pause on battery",
    "Пауза, когда открыто обычное окно (GNOME, Niri)": "Pause when a regular window is open (GNOME, Niri)",
    "Пауза, когда экран заблокирован": "Pause when the screen is locked",
    "Паузы": "Pauses",
    "Перекодировать видео под разрешение монитора": "Re-encode video to the monitor's resolution",
    "Период": "Period",
    "По ссылке": "By link",
    "По умолчанию": "Default",
    "Поверх всего": "Always on top",
    "Поддерживаемые": "Supported",
    "Поиск в Workshop…": "Search Workshop…",
    "Поиск по названию или тегу…": "Search by title or tag…",
    "Полное": "Full",
    "Половина (1/2, экономия VRAM)": "Half (1/2, saves VRAM)",
    "Получить ключ": "Get key",
    "Попробуйте изменить запрос или снять фильтры.": "Try changing the query or clearing the filters.",
    "Поставить на паузу": "Pause",
    "Превью недоступно": "Preview unavailable",
    "При работе от батареи": "On battery",
    "Применено: ": "Applied: ",
    "Применить": "Apply",
    "Применяю «": "Applying «",
    "Проверить": "Check",
    "Проверьте значения свойств: ": "Check the property values: ",
    "Проверьте значения: ": "Check the values: ",
    "Проверяю ключ…": "Checking key…",
    "Производительность": "Performance",
    "Просмотр обоев": "Wallpaper preview",
    "РАЗДЕЛЫ": "SECTIONS",
    "Растянуть": "Stretch",
    "Реагировать на полноэкранные окна": "React to fullscreen windows",
    "Реакция на звук": "Audio reaction",
    "Реакция на мышь": "Mouse reaction",
    "Режим": "Mode",
    "Режим производительности": "Performance mode",
    "СВОЙСТВА": "PROPERTIES",
    "Сбросить фильтры": "Clear filters",
    "Свой": "Custom",
    "Свойства сохранены и применены на: ": "Properties saved and applied to: ",
    "Свойства сохранены. Они применятся при выборе этих обоев.": "Properties saved. They apply when these wallpapers are chosen.",
    "Сейчас действует ключ из переменной WPE_STEAM_API_KEY. Он важнее ключа, сохранённого здесь.": "The key from the WPE_STEAM_API_KEY variable is in use. It takes priority over the key saved here.",
    "Сейчас показывается на: ": "Currently showing on: ",
    "Система": "System",
    "Скачать": "Download",
    "Скачать обои": "Download wallpaper",
    "Скачивается в Steam…": "Downloading in Steam…",
    "Скрыть 18+": "Hide 18+",
    "Слой": "Layer",
    "Сначала вставьте ключ.": "Paste the key first.",
    "Снизить FPS": "Lower FPS",
    "Содержимое": "Content",
    "Сохранить": "Save",
    "Сохранить свойства": "Save properties",
    "Сохранённый ключ удалён.": "Saved key deleted.",
    "Сохранённый файл с ключом повреждён. Введите ключ заново.": "The saved key file is corrupted. Enter the key again.",
    "Страница ": "Page ",
    "Тип": "Type",
    "Только на активном мониторе": "Only on the active monitor",
    "Тысячи обоев из Steam": "Thousands of wallpapers from Steam",
    "У этих обоев нет настраиваемых свойств.": "These wallpapers have no adjustable properties.",
    "Удалено: ": "Deleted: ",
    "Удалить": "Delete",
    "Удалить «": "Delete «",
    "Удалить обои": "Delete wallpaper",
    "Удаляю «": "Deleting «",
    "Установите GTK 4: sudo dnf install gtk4 python3-gobject  (Debian/Ubuntu: sudo apt install gir1.2-gtk-4.0 python3-gi)": "Install GTK 4: sudo dnf install gtk4 python3-gobject  (Debian/Ubuntu: sudo apt install gir1.2-gtk-4.0 python3-gi)",
    "Фильтрация текстур (сглаживание)": "Texture filtering (smoothing)",
    "Фильтры": "Filters",
    "Фон": "Background",
    "Частицы": "Particles",
    "Четверть (1/4)": "Quarter (1/4)",
    "Чистый X11": "Plain X11",
    "Что делать при полноэкранном окне (фулскрин)": "What to do with a fullscreen window",
    "Экономия ресурсов": "Resource saving",
    "веб": "web",
    "видео": "video",
    "звук": "audio",
    "не поддерживается": "unsupported",
    "не поддерживается рендерером": "not supported by the renderer",
    "нет PyGObject (GTK 4)": "no PyGObject (GTK 4)",
    "обои": "wallpapers",
    "приложение": "application",
    "со звуком": "with audio",
    "сцена": "scene",
    "✓ Уже в библиотеке": "✓ Already in library",
    "Язык интерфейса": "Interface language",
    "Не удалось перезапустить окно: ": "Could not restart the window: ",
}
