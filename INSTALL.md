# wpe-render-scale: полный проект, сборка и установка

## Быстрый путь (один скрипт)

    tar -xzf wpe-render-scale-full.tar.gz
    cd wpe-render-scale
    ./install.sh --render-scale 0.75 --start

Скрипт в терминале сам спрашивает, что установить, и ставит выбранные пакеты (dnf на Fedora, apt на Debian/Ubuntu), собирает движок, переносит старый движок в backup, устанавливает обёртку и пишет `render_scale` в конфиг. Без `--render-scale` значение остаётся 1.0. Для проверки откройте лог и найдите строку `render size ... (scale ...)`.

### Выбор компонентов

Обёртка `wpe-linux` ставится всегда. Остальное выбирается:

| Компонент | Что ставит |
|---|---|
| `engine` | сборка движка `linux-wallpaperengine` из `engine-src` (нужен для показа обоев; CEF ~1 ГБ, 10–30 минут; пакеты для сборки — только Fedora) |
| `gtk` | окно выбора на GTK 4 (основное, нативно на Wayland): `gtk4`, `python3-gobject` / `gir1.2-gtk-4.0`, `python3-gi` |

В меню номера через пробел переключают пункт, Enter — продолжить, `a` — все, `n` — ничего.

Без вопросов:

    ./install.sh --yes                       # значения по умолчанию
    ./install.sh --components all            # всё
    ./install.sh --components gtk            # только окно GTK 4 (движок, если уже есть, не трогается)
    ./install.sh --components gtk,engine     # несколько компонентов
    ./install.sh --components none           # только обёртка

Проверить выбор, ничего не ставя: `./install.sh --components gtk --dry-run`.

Если пакеты уже стоят: `./install.sh --no-deps --render-scale 0.75`.

Ручной путь ниже, если хотите делать шаги самостоятельно.

---

Внутри:
- engine-src/   исходники linux-wallpaperengine (коммит a0ddce5, сабмодули уже внутри; правка render_scale накладывается из patches/ при установке)
- wpe-linux/    обёртка с ключом render_scale (патч уже применён)

## Какой установщик запускать

- `./install.sh` в корне проекта — основной. Ставит системные пакеты, применяет патчи из `patches/`, собирает движок, выбирает окна и затем сам вызывает этап обёртки.
- `wpe-linux/scripts/install.sh` — внутренний этап обёртки и службы systemd. Вызывается из `./install.sh`. Напрямую нужен только для переустановки службы или обёртки, например `./wpe-linux/scripts/install.sh --skip-engine`.

## 1. Системные пакеты (Fedora)

    sudo dnf install -y cmake gcc gcc-c++ make pkgconf-pkg-config git which \
      alsa-lib-devel dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel freetype-devel \
      glew-devel glfw-devel glm-devel gmp-devel gtk3 libX11-devel libXcursor-devel libXext-devel \
      libXi-devel libXinerama-devel libXrandr-devel libXScrnSaver-devel libXxf86vm-devel \
      libdrm-devel lz4-devel mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss \
      pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel zlib-ng-compat-devel

Для mpv и libavcodec с декодерами H.264/HEVC нужен RPM Fusion:

    sudo dnf install -y "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
    sudo dnf install -y --allowerasing libavcodec-freeworld mpv mpv-devel

## 2. Собрать движок

Нужен интернет: CMake при первом запуске скачает CEF (около 1 ГБ).

    cd wpe-render-scale
    ./patches/apply.sh
    cd engine-src
    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
    cmake --build build -j$(nproc)

Готовый бинарник: `build/output/linux-wallpaperengine`.

Если сборка упала в `src/WallpaperEngine/Render/RenderContext.cpp` или `src/WallpaperEngine/Application/WallpaperApplication.cpp`, пришлите текст ошибки: эти два файла в моей среде не компилировались (нет CEF), так что это первые места, где возможна поправка.

## 3. Установить движок

Ровно то же, что делает скрипт установки в проекте:

    PREFIX=~/.local/opt/wpe-linux/engine
    mkdir -p "$PREFIX"
    cp -a engine-src/build/output/. "$PREFIX/"
    cp -a engine-src/build/lib/libkissfft* "$PREFIX/" 2>/dev/null || true
    chmod +x "$PREFIX/linux-wallpaperengine"

Для сохранения старой версии перед этим: `cp -a ~/.local/opt/wpe-linux/engine ~/wpe-engine-backup`.

## 4. Обёртка

Обёртка `wpe-linux` уже входит в проект (папка `wpe-linux/`), отдельных действий не требуется.

## 5. Включить render_scale

В `~/.config/wpe-linux/config.json`, в блок `engine`:

    "render_scale": 0.75

Диапазон 0.25–1.0. По умолчанию 1.0 (как раньше). Разово: `WPE_RENDER_SCALE=0.75` или флаг `--render-scale 0.75`.

Перезапустите обои.

## 6. Проверить

- В логе при старте: `render size 1440x810 (scale 0.75) for <монитор>` (на FullHD).
- VRAM: `nvidia-smi --query-gpu=memory.used --format=csv -l 2` (NVIDIA) или `radeontop` (AMD). Сравните 1.0 и 0.75.
- Картинка: мелкий текст станет мягче, видео меняется слабо. Мышь и span работают как раньше.

## Откат

`"render_scale": 1.0` в конфиге. Старый движок вернуть из `~/wpe-engine-backup`.

## Патчи

Всё, что лежит в `patches/*.patch`, применяется к исходникам автоматически: `./install.sh` сам вызывает `patches/apply.sh` до сборки движка. Патч ищется в `engine-src` или `wpe-linux`, уже применённые пропускаются, так что повторный запуск безопасен. Если патч не подходит (исходники правили вручную), установка остановится с сообщением.

Применить вручную: `./patches/apply.sh`.

## Окно выбора на Wayland (GTK 4)

Окно на GTK 4 работает нативно на Wayland, без XWayland, и открывается по умолчанию. Магазин Workshop, свойства обоев, настройки, предпросмотр и «Скачать по ссылке» есть в GTK-версии.

Зависимости: Fedora — `sudo dnf install gtk4 python3-gobject`; Debian/Ubuntu — `sudo apt install gir1.2-gtk-4.0 python3-gi`.

Окно выбора — только GTK 4. Если PyGObject или дисплей недоступны, `wpe-linux picker` выводит причину и завершается с ошибкой. Старое значение `ui.picker = "tk"` в конфиге игнорируется и заменяется на `auto`.

## Тесты

`wpe-linux/scripts/test.sh` запускает каждый модуль тестов в отдельном процессе с жёстким таймаутом (`timeout -s KILL`), чтобы зависший тест не блокировал прогон.

- `wpe-linux/scripts/test.sh` — быстрые тесты, без GTK и дисплея.
- `wpe-linux/scripts/test.sh gui` — GUI-тесты GTK 4 под `xvfb-run` (нужны `gir1.2-gtk-4.0`, `python3-gi`, `xvfb`). Без `xvfb-run` они пропускаются с сообщением.
- `wpe-linux/scripts/test.sh all` — всё вместе.

## Исходники движка

`engine-src/` вендорен: сборка работает офлайн. Базовый коммит upstream и порядок обновления записаны в `engine-src/VENDORED.md`. Папка занимает несколько десятков мегабайт в git; `git gc` уменьшает `.git`, но сами исходники остаются.

## Чек-лист ручной проверки (Fedora, dnf)

Автоматический CI проверяет только выбор пакетов в `--dry-run`. Перед релизом на чистой Fedora пройдите:

1. `./install.sh --yes --components all` без ошибок, пакеты ставятся через dnf.
2. `wpe-linux status` показывает демон и движок.
3. `wpe-linux picker` открывает окно GTK 4 на Wayland.
4. Применить обои из библиотеки, перезагрузить систему: обои восстанавливаются через systemd.
5. `./install.sh --components none` не трогает движок и окна.
