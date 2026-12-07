#!/usr/bin/env bash
#
# Единый установщик wpe-linux.
#
# Обёртка wpe-linux ставится всегда. Остальное выбирается из списка:
#   * движок linux-wallpaperengine (сборка из engine-src; нужен для показа обоев);
#   * окно выбора на GTK 4 (основное, нативно на Wayland);
#   * окно выбора на Tk (запасное, если GTK недоступен; ставит Pillow для превью).
# Для выбранного ставятся системные пакеты (dnf на Fedora, apt на Debian/Ubuntu).
#
# Патчи из patches/ применяются автоматически (уже применённые пропускаются).
#
# Usage:
#   ./install.sh                          # интерактивный выбор (в терминале)
#   ./install.sh --yes                    # без вопросов: значения по умолчанию
#   ./install.sh --components all         # всё сразу, без вопросов
#   ./install.sh --components gtk         # только обёртка и окно GTK 4
#   ./install.sh --components gtk,tk,engine
#   ./install.sh --render-scale 0.75      # плюс render_scale в конфиге
#   ./install.sh --skip-build             # движок не трогать
#   ./install.sh --rebuild                # пересобрать движок принудительно
#   ./install.sh --no-deps                # не ставить системные пакеты
#   ./install.sh --start                  # запустить демон после установки
#   ./install.sh --components gtk,tk --picker tk   # открывать окно Tk по умолчанию
#   ./install.sh --jobs 8                 # потоки сборки
#   ./install.sh --dry-run                # показать действия, ничего не менять
#
# Компоненты для --components: engine, gtk, tk (через запятую), или all, или none
# (none — только обёртка). Значения по умолчанию: движок, если его ещё нет; оба окна.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENGINE_SRC="$ROOT/engine-src"
WRAPPER="$ROOT/wpe-linux"
ENGINE_DIR="${WPE_ENGINE_PREFIX:-$HOME/.local/opt/wpe-linux/engine}"
CONFIG_FILE="${WPE_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/wpe-linux/config.json}"

RENDER_SCALE=""
DO_DEPS=1
SKIP_BUILD=0
FORCE_REBUILD=0
START=0
ASSUME_YES=0
DRY_RUN=0
COMPONENTS_ARG=""
PICKER_DEFAULT=""  # gtk или tk: какое окно открывать, если выбраны оба
JOBS="$(nproc 2>/dev/null || echo 4)"

# --- Оформление вывода ------------------------------------------------------
# Цвета выключаются, если вывод не в терминале, задан NO_COLOR или TERM=dumb.
# Значки заменяются ASCII-аналогами, если локаль не UTF-8.
if [[ -t 1 && -z "${NO_COLOR:-}" && "${TERM:-dumb}" != "dumb" ]]; then
    C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_DIM=$'\033[2m'
    C_RED=$'\033[31m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'
    C_BLUE=$'\033[34m'; C_CYAN=$'\033[36m'
else
    C_RESET=""; C_BOLD=""; C_DIM=""; C_RED=""; C_GREEN=""; C_YELLOW=""; C_BLUE=""; C_CYAN=""
fi
if [[ "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" == *[Uu][Tt][Ff]*8* ]]; then
    S_OK="✔"; S_FAIL="✖"; S_WARN="⚠"; S_STEP="▸"; S_RULE="─"
else
    S_OK="+"; S_FAIL="x"; S_WARN="!"; S_STEP=">"; S_RULE="-"
fi

rule() {
    local width="${1:-48}" i
    for ((i = 0; i < width; i++)); do printf '%s' "$S_RULE"; done
    printf '\n'
}
banner() {
    echo
    printf '  %swpe-linux%s  %sустановка%s\n' "$C_BOLD$C_CYAN" "$C_RESET" "$C_DIM" "$C_RESET"
    printf '  %s' "$C_DIM"; rule 40; printf '%s' "$C_RESET"
}
# step НОМЕР ВСЕГО НАЗВАНИЕ — заголовок шага: [2/7] Системные пакеты
step() {
    echo
    printf '%s[%s/%s]%s %s%s%s\n' "$C_CYAN" "$1" "$2" "$C_RESET" "$C_BOLD" "$3" "$C_RESET"
}
say()  { printf '  %s%s%s %s\n' "$C_BLUE" "$S_STEP" "$C_RESET" "$*"; }
ok()   { printf '  %s%s%s %s\n' "$C_GREEN" "$S_OK" "$C_RESET" "$*"; }
dry()  { printf '  %s[dry-run]%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
warn() { printf '  %s%s warning:%s %s\n' "$C_YELLOW" "$S_WARN" "$C_RESET" "$*" >&2; }
die()  { printf '\n  %s%s error:%s %s\n' "$C_RED" "$S_FAIL" "$C_RESET" "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --render-scale) [[ $# -ge 2 ]] || die "--render-scale нужен аргумент"; RENDER_SCALE="$2"; shift ;;
        --components) [[ $# -ge 2 ]] || die "--components нужен аргумент"; COMPONENTS_ARG="$2"; shift ;;
        --yes|-y) ASSUME_YES=1 ;;
        --dry-run) DRY_RUN=1 ;;
        --skip-build) SKIP_BUILD=1 ;;
        --rebuild) FORCE_REBUILD=1 ;;
        --no-deps) DO_DEPS=0 ;;
        --start) START=1 ;;
        --picker) [[ $# -ge 2 ]] || die "--picker нужен аргумент (gtk или tk)"; PICKER_DEFAULT="$2"; shift ;;
        --jobs|-j) [[ $# -ge 2 ]] || die "--jobs нужен аргумент"; JOBS="$2"; shift ;;
        --help|-h) sed -n '2,31p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "Неизвестный параметр: $1" ;;
    esac
    shift
done

if [[ -n "$RENDER_SCALE" ]]; then
    python3 -c 'import sys; v=float(sys.argv[1]); sys.exit(0 if 0.25 <= v <= 1.0 else 1)' "$RENDER_SCALE" \
        || die "--render-scale должен быть числом от 0.25 до 1.0"
fi

[[ -d "$ENGINE_SRC/src" ]] || die "Не найдена папка engine-src рядом с install.sh"
[[ -f "$WRAPPER/scripts/install.sh" ]] || die "Не найдена папка wpe-linux рядом с install.sh"

engine_installed() { [[ -x "$ENGINE_DIR/linux-wallpaperengine" ]]; }

# run CMD... : в обычном режиме выполняет, в --dry-run только печатает.
run() {
    if [[ "$DRY_RUN" == "1" ]]; then
        dry "$*"
    else
        "$@"
    fi
}

SUDO=""
[[ "$(id -u)" != "0" ]] && SUDO="sudo"

if [[ -n "${WPE_PKG_FAMILY:-}" ]]; then
    PKG_FAMILY="$WPE_PKG_FAMILY"  # для проверки: dnf, apt или none
elif [[ -f /etc/fedora-release ]]; then
    PKG_FAMILY="dnf"
elif command -v apt-get >/dev/null 2>&1; then
    PKG_FAMILY="apt"
else
    PKG_FAMILY="none"
fi

# ---------------------------------------------------------------------------
# Пакеты по компонентам

ENGINE_BUILD_PACKAGES=(
    alsa-lib-devel cmake dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel
    freetype-devel gcc gcc-c++ git glew-devel glfw-devel glm-devel gmp-devel gtk3
    libX11-devel libXcursor-devel libXext-devel libXi-devel libXinerama-devel
    libXrandr-devel libXScrnSaver-devel libXxf86vm-devel libdrm-devel lz4-devel make
    mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss pkgconf-pkg-config
    pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel which
    zlib-ng-compat-devel
)

# Пакеты окон выбора по семейству дистрибутива.
declare -A PICKER_DNF=(
    [gtk]="gtk4 python3-gobject"
    [tk]="python3-tkinter python3-pillow"
)
declare -A PICKER_APT=(
    [gtk]="gir1.2-gtk-4.0 python3-gi"
    [tk]="python3-tk python3-pil"
)

# ---------------------------------------------------------------------------
# Выбор компонентов

# Порядок и подписи пунктов меню. Обёртка — всегда, поэтому в списке её нет.
MENU_KEYS=(engine gtk tk)
declare -A CHOSEN=()

short_of() {
    case "$1" in
        engine) echo "движок linux-wallpaperengine" ;;
        gtk) echo "окно выбора на GTK 4" ;;
        tk) echo "окно выбора на Tk (запасное)" ;;
    esac
}

label_of() {
    case "$1" in
        engine) echo "Движок linux-wallpaperengine — сборка из engine-src (CEF ~1 ГБ, 10–30 минут). Без него обои не показываются." ;;
        gtk) echo "Окно выбора на GTK 4 — основное, нативно на Wayland (gtk4, python3-gobject)" ;;
        tk) echo "Окно выбора на Tk — запасное, если GTK недоступен (python3-tkinter, python3-pillow)" ;;
    esac
}

default_engine() {
    if [[ "$SKIP_BUILD" == "1" ]]; then echo 0; return; fi
    if [[ "$FORCE_REBUILD" == "1" ]] || ! engine_installed; then echo 1; else echo 0; fi
}

set_defaults() {
    CHOSEN[engine]="$(default_engine)"
    CHOSEN[gtk]=1
    CHOSEN[tk]=1
}

# --components: список из engine, gtk, tk; либо all, none.
apply_components_arg() {
    local item
    for item in "${MENU_KEYS[@]}"; do CHOSEN[$item]=0; done
    IFS=',' read -r -a items <<< "$COMPONENTS_ARG"
    for item in "${items[@]}"; do
        case "$item" in
            all) for key in "${MENU_KEYS[@]}"; do CHOSEN[$key]=1; done ;;
            none) ;;
            engine|gtk|tk) CHOSEN[$item]=1 ;;
            picker-gtk) CHOSEN[gtk]=1 ;;
            picker-tk) CHOSEN[tk]=1 ;;
            *) die "Неизвестный компонент: $item (нужны engine, gtk, tk, all, none)" ;;
        esac
    done
}

print_menu() {
    echo
    echo "  Что установить ${C_DIM}(обёртка wpe-linux ставится всегда)${C_RESET}:"
    local i=1 key mark
    for key in "${MENU_KEYS[@]}"; do
        mark=" "; [[ "${CHOSEN[$key]}" == "1" ]] && mark="x"
        printf '  %s%d)%s [%s] %s\n' "$C_CYAN" "$i" "$C_RESET" "$mark" "$(label_of "$key")"
        if [[ "$key" == "engine" ]] && engine_installed && [[ "$FORCE_REBUILD" == "0" ]]; then
            printf '      %s%s%s\n' "$C_DIM" "движок уже установлен в $ENGINE_DIR — сборка не нужна (--rebuild пересоберёт)" "$C_RESET"
        fi
        i=$((i + 1))
    done
    echo
    echo "  ${C_DIM}Номера через пробел переключают пункт; Enter — далее; a — все; n — ничего.${C_RESET}"
}

interactive_select() {
    while true; do
        print_menu
        local line=""
        read -r -p "> " line || die "Ввод прерван"
        case "$line" in
            "") return 0 ;;
            a|A) for key in "${MENU_KEYS[@]}"; do CHOSEN[$key]=1; done ;;
            n|N) for key in "${MENU_KEYS[@]}"; do CHOSEN[$key]=0; done ;;
            *)
                for token in $line; do
                    if [[ "$token" =~ ^[1-9]$ ]] && (( token <= ${#MENU_KEYS[@]} )); then
                        local key="${MENU_KEYS[$((token - 1))]}"
                        CHOSEN[$key]=$(( 1 - CHOSEN[$key] ))
                    fi
                done
                ;;
        esac
    done
}

summary() {
    echo
    echo "  ${C_BOLD}Будет установлено:${C_RESET}"
    ok "обёртка wpe-linux (CLI, демон, сервис)"
    local key
    for key in "${MENU_KEYS[@]}"; do
        [[ "${CHOSEN[$key]}" == "1" ]] && ok "$(short_of "$key")"
    done
    if [[ "${CHOSEN[engine]}" == "0" ]] && ! engine_installed; then
        warn "Движок не выбран и не установлен: обои показываться не будут. Выберите его позже: ./install.sh --components engine"
    fi
    if [[ "${CHOSEN[gtk]}" == "0" && "${CHOSEN[tk]}" == "0" ]]; then
        warn "Ни одно окно выбора не выбрано: пикер не откроется (команды apply, status и т. д. работают)."
    fi
}

banner
step 1 7 "Выбор компонентов"
if [[ -n "$COMPONENTS_ARG" ]]; then
    set_defaults
    apply_components_arg
elif [[ "$ASSUME_YES" == "1" || ! -t 0 ]]; then
    set_defaults
else
    set_defaults
    interactive_select
fi

# Окно выбора по умолчанию: если выбраны оба, спрашиваем (или берём --picker).
# Это значение записывается в конфиг и решает, что откроет `wpe-linux picker`.
if [[ -n "$PICKER_DEFAULT" && "$PICKER_DEFAULT" != "gtk" && "$PICKER_DEFAULT" != "tk" ]]; then
    die "--picker должен быть gtk или tk"
fi
if [[ "${CHOSEN[gtk]}" == "1" && "${CHOSEN[tk]}" == "1" && -z "$PICKER_DEFAULT" ]]; then
    if [[ "$ASSUME_YES" == "0" && -t 0 && -z "$COMPONENTS_ARG" ]]; then
        echo
        echo "Выбраны оба окна. Какое открывать по умолчанию?"
        echo "  1) GTK 4 (рекомендуется)"
        echo "  2) Tk"
        read -r -p "> [1] " pick || pick="1"
        case "${pick:-1}" in 2) PICKER_DEFAULT="tk" ;; *) PICKER_DEFAULT="gtk" ;; esac
    else
        PICKER_DEFAULT="gtk"
    fi
elif [[ -z "$PICKER_DEFAULT" ]]; then
    if [[ "${CHOSEN[gtk]}" == "1" ]]; then PICKER_DEFAULT="gtk"; fi
    if [[ "${CHOSEN[tk]}" == "1" ]]; then PICKER_DEFAULT="tk"; fi
fi
if [[ "${CHOSEN[gtk]}" == "1" && "${CHOSEN[tk]}" == "0" && "$PICKER_DEFAULT" == "tk" ]]; then
    die "--picker tk, но окно Tk не выбрано"
fi
if [[ "${CHOSEN[tk]}" == "1" && "${CHOSEN[gtk]}" == "0" && "$PICKER_DEFAULT" == "gtk" ]]; then
    die "--picker gtk, но окно GTK 4 не выбрано"
fi

summary
echo
if [[ "$ASSUME_YES" == "0" && -t 0 && -z "$COMPONENTS_ARG" ]]; then
    read -r -p "Продолжить? [Y/n] " answer || answer="n"
    case "${answer:-y}" in y|Y|д|Д|"") ;; *) echo "Отменено."; exit 0 ;; esac
fi

# Сборка движка нужна, если он выбран и либо его нет, либо просят пересборку.
BUILD_ENGINE=0
if [[ "${CHOSEN[engine]}" == "1" ]] && { [[ "$FORCE_REBUILD" == "1" ]] || ! engine_installed; }; then
    BUILD_ENGINE=1
fi

# ---------------------------------------------------------------------------
# 1. Системные пакеты по выбору

install_packages() {
    local family="$1"; shift
    local packages=("$@")
    [[ ${#packages[@]} -gt 0 ]] || return 0
    if [[ "$DO_DEPS" != "1" ]]; then
        say "Пакеты пропущены (--no-deps): ${packages[*]}"
        return 0
    fi
    case "$family" in
        dnf)
            say "Ставлю пакеты (dnf): ${packages[*]}"
            run $SUDO dnf -y install --setopt=install_weak_deps=False "${packages[@]}"
            ;;
        apt)
            say "Ставлю пакеты (apt): ${packages[*]}"
            run $SUDO apt-get install -y "${packages[@]}"
            ;;
    esac
}

step 2 7 "Системные пакеты"
if [[ "$DO_DEPS" == "1" && "$PKG_FAMILY" == "dnf" ]]; then
    if [[ "$DRY_RUN" == "0" ]] && ! command -v patch >/dev/null 2>&1; then
        say "Ставлю patch (нужен для патчей)"
        run $SUDO dnf -y install patch
    fi
fi

if [[ "$PKG_FAMILY" == "apt" && "$DO_DEPS" == "1" && "$DRY_RUN" == "0" ]]; then
    say "Обновляю список пакетов (apt)"
    run $SUDO apt-get update -qq
fi

PICKER_PACKAGES=()
for key in gtk tk; do
    [[ "${CHOSEN[$key]}" == "1" ]] || continue
    case "$PKG_FAMILY" in
        dnf) read -r -a pkgs <<< "${PICKER_DNF[$key]}" ;;
        apt) read -r -a pkgs <<< "${PICKER_APT[$key]}" ;;
        *) pkgs=(); warn "Не Fedora и не Debian/Ubuntu: установите вручную пакеты для окна $key." ;;
    esac
    PICKER_PACKAGES+=("${pkgs[@]}")
done
if [[ "$PKG_FAMILY" == "dnf" || "$PKG_FAMILY" == "apt" ]]; then
    install_packages "$PKG_FAMILY" "${PICKER_PACKAGES[@]+"${PICKER_PACKAGES[@]}"}"
fi

if [[ "$BUILD_ENGINE" == "1" && "$DO_DEPS" == "1" ]]; then
    if [[ "$PKG_FAMILY" == "dnf" ]]; then
        install_packages dnf "${ENGINE_BUILD_PACKAGES[@]}"
        say "Подключаю RPM Fusion и ставлю mpv/libavcodec"
        run $SUDO dnf -y install "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora 2>/dev/null || echo 40).noarch.rpm" || true
        run $SUDO dnf -y install --allowerasing --setopt=install_weak_deps=False libavcodec-freeworld mpv mpv-devel
    else
        warn "Пакеты для сборки движка автоматически ставятся только на Fedora. Нужны пакеты из INSTALL.md (раздел 1)."
    fi
fi

# ---------------------------------------------------------------------------
# 2. Патчи из patches/

step 3 7 "Патчи"
if [[ "$DRY_RUN" == "1" ]]; then
    dry "Применяю патчи из patches/"
else
    say "Применяю патчи из patches/"
    "$ROOT/patches/apply.sh"
fi

# ---------------------------------------------------------------------------
# 3. Движок

step 4 7 "Движок"
if [[ "${CHOSEN[engine]}" == "1" && "$BUILD_ENGINE" == "0" ]]; then
    say "Движок уже установлен, сборку пропускаю: $ENGINE_DIR/linux-wallpaperengine"
elif [[ "$BUILD_ENGINE" == "1" ]]; then
    say "Собираю движок (первый раз долго: CEF ~1 ГБ)"
    run cmake -S "$ENGINE_SRC" -B "$ENGINE_SRC/build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
    run cmake --build "$ENGINE_SRC/build" -j"$JOBS"
    if [[ "$DRY_RUN" == "0" ]]; then
        [[ -x "$ENGINE_SRC/build/output/linux-wallpaperengine" ]] \
            || die "Сборка не дала build/output/linux-wallpaperengine. Пришлите лог сборки."
        if [[ -e "$ENGINE_DIR" ]]; then
            BACKUP="${ENGINE_DIR%/}-backup-$(date +%Y%m%d-%H%M%S)"
            say "Старый движок переношу: $BACKUP"
            mv "$ENGINE_DIR" "$BACKUP"
        fi
        say "Устанавливаю движок в $ENGINE_DIR"
        mkdir -p "$ENGINE_DIR"
        cp -a "$ENGINE_SRC/build/output/." "$ENGINE_DIR/"
        cp -a "$ENGINE_SRC/build/lib/"libkissfft* "$ENGINE_DIR/" 2>/dev/null || true
        chmod +x "$ENGINE_DIR/linux-wallpaperengine"
    else
        dry "копирую движок в $ENGINE_DIR"
    fi
else
    say "Движок не выбран, пропускаю (--components engine, чтобы добавить)"
fi

if [[ "$DRY_RUN" == "0" ]] && ! engine_installed; then
    die "Движок не найден в $ENGINE_DIR. Выберите движок в списке или запустите: ./install.sh --components engine,gtk"
fi

# ---------------------------------------------------------------------------
# 4. Обёртка wpe-linux (движок уже на месте, поэтому --skip-engine)

step 5 7 "Обёртка wpe-linux"
say "Устанавливаю wpe-linux"
WRAP_ARGS=(--skip-engine --engine-dir "$ENGINE_DIR" --no-picker-deps)
[[ "$DO_DEPS" == "1" ]] && WRAP_ARGS+=(--install-deps)
if [[ "$DRY_RUN" == "1" ]]; then
    dry "$WRAPPER/scripts/install.sh ${WRAP_ARGS[*]}"
else
    WPE_ENGINE_REPLACED="$BUILD_ENGINE" "$WRAPPER/scripts/install.sh" "${WRAP_ARGS[@]}"
fi

# ---------------------------------------------------------------------------
step 6 7 "Настройки"
# 5. render_scale в конфиг

if [[ -n "$RENDER_SCALE" ]]; then
    say "Пишу render_scale=$RENDER_SCALE в $CONFIG_FILE"
    if [[ "$DRY_RUN" == "0" ]]; then
        mkdir -p "$(dirname "$CONFIG_FILE")"
        python3 - "$CONFIG_FILE" "$RENDER_SCALE" <<'PY'
import json, os, sys
path, value = sys.argv[1], float(sys.argv[2])
data = {}
if os.path.exists(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
data.setdefault("engine", {})["render_scale"] = round(value, 3)
with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
    fi
fi

# ---------------------------------------------------------------------------
# 5b. Окно выбора по умолчанию в конфиг (ui.picker)

if [[ -n "$PICKER_DEFAULT" ]]; then
    say "Окно выбора по умолчанию: $PICKER_DEFAULT (ui.picker в $CONFIG_FILE)"
    if [[ "$DRY_RUN" == "0" ]]; then
        mkdir -p "$(dirname "$CONFIG_FILE")"
        python3 - "$CONFIG_FILE" "$PICKER_DEFAULT" <<'PY'
import json, os, sys
path, value = sys.argv[1], sys.argv[2]
data = {}
if os.path.exists(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
data.setdefault("ui", {})["picker"] = value
with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
    fi
fi

# ---------------------------------------------------------------------------
# 6. Запуск

step 7 7 "Запуск"
if [[ "$START" == "1" ]]; then
    say "Запускаю wpe-linux"
    if [[ "$DRY_RUN" == "1" ]]; then
        dry "$HOME/.local/bin/wpe-linux start"
    else
        "$HOME/.local/bin/wpe-linux" start || say "Демон не запустился: смотрите ~/.local/state/wpe-linux/logs/daemon.log"
    fi
else
    say "Запуск пропущен (добавьте --start, чтобы запустить сразу)"
fi

if [[ "$DRY_RUN" == "1" ]]; then
    echo
    ok "Проверка (--dry-run) завершена: ничего не установлено."
    exit 0
fi

echo
rule 40 | sed "s/^/  ${C_GREEN}/;s/$/${C_RESET}/"
printf '  %s%s Готово%s\n' "$C_BOLD$C_GREEN" "$S_OK" "$C_RESET"
echo
kv() { printf '  %s%s%s  %s\n' "$C_DIM" "$1" "$C_RESET" "$2"; }
kv "движок:      " "$ENGINE_DIR/linux-wallpaperengine"
kv "конфиг:      " "$CONFIG_FILE"
kv "render_scale:" "${RENDER_SCALE:-не менялся}"
windows=""
[[ "${CHOSEN[gtk]}" == "1" ]] && windows="GTK 4"
[[ "${CHOSEN[tk]}" == "1" ]] && windows="${windows:+$windows + }Tk"
kv "окна:        " "$windows"
kv "по умолчанию:" "${PICKER_DEFAULT:-не выбрано}  (сменить: ui.picker в конфиге или WPE_PICKER=gtk|tk)"
kv "лог демона:  " "~/.local/state/wpe-linux/logs/daemon.log"
echo
