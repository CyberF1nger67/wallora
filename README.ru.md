# wallora

**Живые обои Wallpaper Engine на Linux.** Используйте библиотеку Steam и Workshop как фон рабочего
стола и управляйте всем из терминала или графического окна.

wallora не связана с Valve, Steam или Wallpaper Engine. Чтобы пользоваться обоями, нужна лицензия
Wallpaper Engine в Steam.

English version: [README.md](README.md).

## О проекте

wallora позволяет использовать библиотеку Wallpaper Engine из Steam на Linux. Проект состоит из трёх
частей:

- **Пакет `wallora`** (Python 3.10+): демон, интерфейс командной строки и окно выбора. Демон держит
  по одному процессу рендера на монитор. CLI и окна управляют им через локальный сокет с JSON-протоколом.
- **Движок `linux-wallpaperengine`**: вендорная копия upstream-проекта с локальной правкой
  `--render-scale`. Именно он рисует обои.
- **Окно выбора на GTK 4**: сетка обоев, магазин Workshop, свойства обоев и общие настройки.

Проект рассчитан на личное использование на рабочем столе Linux. Он не распространяет обои и не
обходит лицензирование: библиотека берётся из вашего аккаунта Steam, а для обоев из Workshop нужна
лицензия Wallpaper Engine.

**Что нужно:** Linux с Wayland (layer-shell; GNOME через XWayland) или X11, Steam, лицензия
Wallpaper Engine, Python 3.10+. Для окна выбора нужен GTK 4 с PyGObject. Сборка движка занимает
10–30 минут и около 1 ГБ на CEF.

**Статус:** проект в активной разработке. Работают библиотека, несколько мониторов, пресеты и масштаб
рендера. Значки KDE поверх обоев и часть функций движка остаются экспериментальными или не
поддерживаются.

---

## Возможности

- **Библиотека Steam и Workshop.** Находит установленные и подписанные обои, показывает превью,
  описания и свойства.
  Встроенные обои, которые поставляются с Wallpaper Engine, не показываются и не используются. Если
  монитор всё ещё указывает на один из них, в статусе появится ошибка: выберите другие обои.
- **Несколько мониторов.** Каждый монитор получает свой процесс рендера и свои настройки; любую
  настройку можно переопределить для отдельного экрана.
- **Окно выбора на GTK 4.** Сетка обоев, поиск, карточка с подробностями, свойства обоев и общие
  настройки.
- **Цвет.** Ряд кнопок цветовой схемы (как в обоях, оттенки серого, сепия, негатив) и ползунки
  температуры, яркости, контраста и насыщенности. Ноль — без изменений.
- **Фильтр и сортировка.** Фильтрация библиотеки по дате установки и размеру, сортировка по новым или старым установкам, названию или размеру. Дата установки — время создания папки обоев на диске.
- **Остаётся на рабочем столе.** После разблокировки, выхода из сна или запуска оболочки рабочего стола (DankMaterialShell, Plasma) поверхность обоев пересоздаётся, чтобы не оказаться под собственными обоями оболочки.
- **Экономия ресурсов.** Пауза при полноэкранном окне, блокировке экрана, простое, работе от батареи
  или открытом обычном окне. Регулируются частота кадров, масштаб рендера и качество текстур.
- **Пресеты** `performance`, `balanced` и `quality` одной командой.
- **Масштаб рендера** от 0.25 до 1.0: меньше видеопамяти и нагрузки ценой чёткости.
- **Команда для Workshop.** `wallora get` открывает обои в Steam, чтобы подписаться и скачать их.
- **Диагностика.** `wallora doctor` проверяет окружение и подсказывает, что не так.

## Поддерживаемые окружения

| Окружение | Как работает |
|---|---|
| KDE Plasma (Wayland) | нативный слой Wayland (`layer-shell`); значки KDE поверх обоев — экспериментально |
| Niri и wlroots-композиторы | нативный слой Wayland (`layer-shell`) |
| GNOME (Wayland) | XWayland: окно рендера становится фоновым через `wallora-x11-helper`; значки рабочего стола — через расширение Desktop Icons NG |
| X11 | рендер рисует прямо в корневое окно |

Основная платформа для сборки движка — Fedora: пакеты для сборки подобраны только под dnf. На Debian
и Ubuntu установщик ставит остальные пакеты (GTK 4, Python), но движок нужно собрать вручную, см.
раздел [Установка](#установка).

## Быстрый старт

Самый короткий путь — один скрипт из корня проекта:

```bash
./install.sh --render-scale 0.75 --start
```

Скрипт спрашивает, какие компоненты поставить, ставит системные пакеты (через `dnf` или `apt`),
собирает движок, устанавливает обёртку `wallora`, записывает настройки и при `--start` запускает
фоновый процесс.

Без вопросов:

```bash
./install.sh --yes                          # значения по умолчанию
./install.sh --components gtk,engine        # выбрать компоненты
./install.sh --components gtk --dry-run     # показать, что будет установлено, ничего не ставя
```

## Установка

### Выбор компонентов

Обёртка `wallora` ставится всегда. Остальное выбирается:

| Компонент | Что ставит |
|---|---|
| `engine` | сборка движка `linux-wallpaperengine` из форка на зафиксированном коммите (нужен для показа обоев; CEF ~1 ГБ, 10–30 минут; пакеты для сборки — только Fedora) |
| `gtk` | окно выбора на GTK 4 (основное, нативно на Wayland): `gtk4`, `python3-gobject` / `gir1.2-gtk-4.0`, `python3-gi` |

В меню номер пункта переключает его пробелом, Enter — продолжить, `a` — выбрать всё, `n` — ничего.

Без вопросов:

```bash
./install.sh --yes                          # значения по умолчанию
./install.sh --components all               # всё
./install.sh --components gtk               # только окно GTK 4 (готовый движок не трогается)
./install.sh --components gtk,engine        # несколько компонентов
./install.sh --components none              # только обёртка
```

Проверить выбор, ничего не ставя: `./install.sh --components gtk --dry-run`.

Если пакеты уже стоят: `./install.sh --no-deps --render-scale 0.75`.

Установщик в корне проекта — основной. Он ставит системные пакеты, собирает движок, выбирает окна и
затем сам запускает этап обёртки. Файл `wallora/scripts/install.sh` — внутренний этап обёртки и службы
systemd. Запускать его напрямую нужно только для переустановки службы или обёртки, например
`./wallora/scripts/install.sh --skip-engine`.

### Удаление

```bash
./wallora/scripts/install.sh --uninstall           # удаляет обёртку, службу пользователя и расширение GNOME
./wallora/scripts/install.sh --uninstall --purge   # дополнительно удаляет настройки и состояние
```

Движок в `~/.local/opt/wallora/engine` при `--uninstall` остаётся на месте.

### Системные пакеты (Fedora)

```bash
sudo dnf install -y cmake gcc gcc-c++ make pkgconf-pkg-config git which \
  alsa-lib-devel dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel freetype-devel \
  glew-devel glfw-devel glm-devel gmp-devel gtk3 libX11-devel libXcursor-devel libXext-devel \
  libXi-devel libXinerama-devel libXrandr-devel libXScrnSaver-devel libXxf86vm-devel \
  libdrm-devel lz4-devel mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss \
  pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel zlib-ng-compat-devel
```

Для mpv и libavcodec с декодерами H.264/HEVC нужен RPM Fusion:

```bash
sudo dnf install -y "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
sudo dnf install -y --allowerasing libavcodec-freeworld mpv mpv-devel
```

### Сборка движка вручную

Исходники движка клонируются из форка на зафиксированный коммит в `wallora/vendor/linux-wallpaperengine`
(вместе с сабмодулями). Сеть нужна для этого клона и для CEF (около 1 ГБ). Чтобы собрать без сети, скачайте архив `cef_binary_<версия>_<платформа>.tar.bz2`
заранее и передайте его: `wallora/scripts/build-engine.sh --cef-tarball FILE` (или переменная
`WPE_CEF_TARBALL`). Без архива CMake скачает его сам; повреждённый архив определяется по SHA-1 и
скачивается заново. Контейнерная сборка тоже берёт образ из сети; для полностью оффлайн-сборки
используйте `--native`.

```bash
git clone https://github.com/CyberF1nger67/linux-wallpaperengine.git wallora/vendor/linux-wallpaperengine
git -C wallora/vendor/linux-wallpaperengine checkout 183eea7d3d5e11800c235f34ee57941ceb872664
git -C wallora/vendor/linux-wallpaperengine submodule update --init --recursive
cd wallora/vendor/linux-wallpaperengine
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build build -j$(nproc)
```

Готовый бинарник: `build/output/linux-wallpaperengine`.

Если сборка упала в `src/WallpaperEngine/Render/RenderContext.cpp` или
`src/WallpaperEngine/Application/WallpaperApplication.cpp`, см. раздел [Известные ограничения](#известные-ограничения).

### Установка движка вручную

Ровно то же, что делает установщик проекта:

```bash
PREFIX=~/.local/opt/wallora/engine
mkdir -p "$PREFIX"
cp -a wallora/vendor/linux-wallpaperengine/build/output/. "$PREFIX/"
cp -a wallora/vendor/linux-wallpaperengine/build/lib/libkissfft* "$PREFIX/" 2>/dev/null || true
chmod +x "$PREFIX/linux-wallpaperengine"
```

Чтобы сохранить старую версию: `cp -a ~/.local/opt/wallora/engine ~/wallora-engine-backup`.

### Обёртка

Обёртка `wallora` входит в проект (папка `wallora/`), отдельных действий не требуется.

### Включить render_scale

В `~/.config/wallora/config.json`, в блок `engine`:

```json
"render_scale": 0.75
```

Диапазон 0.25–1.0, по умолчанию 1.0. Разово: `WPE_RENDER_SCALE=0.75` или флаг `--render-scale 0.75`.

После изменения перезапустите обои.

### Проверка

- В логе при старте: `render size 1440x810 (scale 0.75) for <монитор>` (на Full HD).
- Видеопамять: `nvidia-smi --query-gpu=memory.used --format=csv -l 2` (NVIDIA) или `radeontop` (AMD).
  Сравните 1.0 и 0.75.
- Картинка: мелкий текст станет мягче, видео меняется слабо. Мышь и растяжение по мониторам работают
  как раньше.

### Откат

Укажите `"render_scale": 1.0` в конфигурации. Старый движок можно вернуть из `~/wallora-engine-backup`.

### Правка движка

Локальные правки движка — коммиты поверх upstream в форке движка (см. `docs/ENGINE.md`).
Установка и сборка не меняют исходники.

### Окно выбора на Wayland (GTK 4)

Окно на GTK 4 работает нативно на Wayland, без XWayland, и открывается по умолчанию. Магазин Workshop,
свойства обоев, настройки, предпросмотр и «Скачать по ссылке» есть в окне GTK 4.

Зависимости: Fedora — `sudo dnf install gtk4 python3-gobject`; Debian/Ubuntu —
`sudo apt install gir1.2-gtk-4.0 python3-gi`.

Окно выбора — только GTK 4. Если PyGObject или дисплей недоступны, `wallora picker` выводит причину и
завершается с ошибкой. Старое значение `ui.picker = "tk"` в конфигурации игнорируется и заменяется на `auto`.

## Использование

Открыть окно выбора обоев:

```bash
wallora picker
```

Основные команды:

```bash
wallora list                    # обои из Steam и Workshop
wallora displays                # подключённые мониторы
wallora apply <обои> --display DP-1
wallora auto                    # случайные обои на каждом мониторе
wallora preset balanced         # performance | balanced | quality
wallora fps 30
wallora set render_scale 0.75
wallora pause
wallora resume
wallora status
wallora doctor
```

Полный список: `wallora --help`.

## Настройки

Большинство настроек можно менять глобально (`wallora set <имя> <значение>`) или для одного монитора.
Основные:

| Настройка | Что делает |
|---|---|
| `fps` | ограничение частоты кадров |
| `render_scale` | масштаб рендера, 0.25–1.0 |
| `texture_quality`, `texture_filter` | качество и фильтрация текстур |
| `color_scheme`, `color_temperature`, `brightness`, `contrast`, `saturation` | цвет обоев: схема (как в обоях, оттенки серого, сепия, негатив), температура (−100 холодные … 100 тёплые), яркость, контраст и насыщенность (−100…100, 0 — без изменений) |
| `transcode_video` | перекодировать видео под разрешение монитора |
| `pause_on_fullscreen`, `pause_on_lock`, `pause_on_idle` | когда ставить паузу |
| `pause_on_battery`, `battery_action`, `battery_fps` | поведение от батареи |
| `low_priority` | низкий приоритет процесса рендера |
| `volume`, `muted`, `audio_reactive` | звук обоев |
| `backend`, `layer` | бэкенд отображения (выбирается автоматически) и слой |

Конфигурация лежит в `~/.config/wallora/config.json` (с учётом `XDG_CONFIG_HOME`) и создаётся при
первом запуске. Состояние хранится в `~/.local/state/wallora`, кэш — в `~/.cache/wallora`.

## Как устроено

```
 CLI (wallora) ──┐
 окно GTK ───────┼──► control socket (JSON) ──► демон
 расширение GNOME┘                               │
                       ┌─────────────────────────┼───────────────┐
                       ▼                         ▼               ▼
              рендерер для монитора 1   рендерер для монитора 2  …
              (linux-wallpaperengine)   (linux-wallpaperengine)
                       │
                       ▼
              бэкенд: layer-shell | x11-desktop | x11-root
```

- **Демон** держит по одному процессу рендера на монитор, перезапускает упавшие и следит за
  подключением мониторов и полноэкранными окнами.
- **Движок** — [linux-wallpaperengine](https://github.com/Almamu/linux-wallpaperengine) на коммите
  `a0ddce5` с локальными правками (масштаб рендера, цвет, качество текстур, проверка CEF). Движок клонируется из форка
  при сборке, закреплён на коммите `183eea7`; правки — коммиты поверх upstream в форке, см.
  `docs/ENGINE.md`.
- **Протокол** между CLI, окнами и демоном описан одной таблицей в `protocol.py`. Настройки описаны
  одним реестром в `options.py`, поэтому новая настройка — это одна строка.

## Структура репозитория

| Путь | Что внутри |
|---|---|
| `wallora/src/wallora/` | Python-пакет: демон, CLI, окна GTK, движок, бэкенды |
| `wallora/tests/` | тесты (`unittest`) |
| `wallora/scripts/` | сборка движка, установка службы, запуск тестов |
| `wallora/native/` | `wallora-x11-helper` (C) |
| `wallora/gnome_extension/` | расширение GNOME для значков рабочего стола |
| `wallora/vendor/` | linux-wallpaperengine, клонируется при сборке (не в git) |
| `install.sh` | установщик |
| `THIRD_PARTY_NOTICES.md` | лицензии стороннего кода в репозитории |

## Разработка

Быстрые тесты (без GTK и дисплея):

```bash
wallora/scripts/test.sh
```

GUI-тесты GTK 4 под Xvfb:

```bash
wallora/scripts/test.sh gui
```

Все тесты: `wallora/scripts/test.sh all`.

`test.sh` запускает каждый модуль тестов в отдельном процессе с жёстким таймаутом (`timeout -s KILL`),
чтобы зависший тест не блокировал прогон. GUI-тестам нужны `gir1.2-gtk-4.0`, `python3-gi` и `xvfb`;
без `xvfb-run` они пропускаются с сообщением.

Линтер и CI: `.github/workflows/ci.yml`. CI запускает pyflakes, проверяет синтаксис shell-скриптов и
наличие флага `--render-scale` в зафиксированном коммите форка, прогоняет быстрые и GUI-тесты и проверяет выбор пакетов
для пути dnf (Fedora) через `--dry-run`.

### Ручная проверка перед релизом (Fedora, dnf)

1. `./install.sh --yes --components all` проходит без ошибок, пакеты ставятся через dnf.
2. `wallora status` показывает демон и движок.
3. `wallora picker` открывает окно GTK 4 на Wayland.
4. Применить обои из библиотеки и перезагрузить систему: обои восстанавливаются через systemd.
5. `./install.sh --components none` не трогает движок и окна.

## Исходники движка

Исходники движка не хранятся в этом репозитории. `wallora/scripts/build-engine.sh` и `install.sh` клонируют форк
`CyberF1nger67/linux-wallpaperengine` на коммит `183eea7` в `wallora/vendor/` (папка в `.gitignore`). Базовый коммит,
список локальных правок и порядок обновления — в [docs/ENGINE.md](docs/ENGINE.md).

## Известные ограничения

- Сборка движка требует CEF (около 1 ГБ) и занимает 10–30 минут. Нужен интернет, если архив CEF не скачан
  заранее (см. выше).
- Некоторые обои используют функции, которые движок ещё не поддерживает. Такие обои помечаются как
  неподдерживаемые.
- Значки KDE поверх обоев — экспериментальная функция.
- Удержание обоев над оболочкой рабочего стола (см. «Возможности») проверено только модульными тестами. На живой сессии DankMaterialShell/Niri или Plasma это не проверялось, поэтому тайминги могут потребовать настройки.
- Файлы `RenderContext.cpp` и `WallpaperApplication.cpp` в среде разработки не компилировались (CEF там
  недоступен). Если сборка упала на них, пришлите текст ошибки: это первые места, где возможна правка.

## Лицензия

wallora распространяется по GNU General Public License v3.0 или новее. См. [LICENSE](LICENSE). Тот же текст
лицензии лежит в `wallora/LICENSE` для Python-пакета.

Движок `linux-wallpaperengine`, который клонируется из форка при сборке, распространяется по GPL-3.0, см.
[LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/LICENSE). Остальной сторонний код с лицензиями перечислен в
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
