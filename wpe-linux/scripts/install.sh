#!/usr/bin/env bash
#
# Install Wallpaper Engine for Linux (Steam Edition) for the current user.
#
# It does NOT copy or re-download wallpapers.  It installs:
#   * the linux-wallpaperengine renderer under ~/.local/opt/wpe-linux/engine
#   * the wpe-linux / wpe-linux commands under ~/.local/bin
#   * the XWayland desktop helper
#   * a systemd user service (login/reboot restore)
#   * the optional GNOME Shell extension
#
# Usage:
#   ./scripts/install.sh                 # build renderer if needed, install
#   ./scripts/install.sh --install-deps  # also run the dnf commands with sudo
#   ./scripts/install.sh --install-deps --no-picker-deps  # без пакетов окна выбора (их ставит install.sh в корне)
#   ./scripts/install.sh --skip-engine   # use an existing renderer
#   ./scripts/install.sh --engine-dir DIR
#   ./scripts/install.sh --start         # start the service immediately
#   ./scripts/install.sh --uninstall
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/wpe-linux"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/wpe-linux"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/wpe-linux.service"
EXT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/wpe-linux@local"
ENGINE_DIR="${WPE_ENGINE_PREFIX:-$HOME/.local/opt/wpe-linux/engine}"

DO_DEPS=0
NO_PICKER_DEPS=0
SKIP_ENGINE=0
START=0
UNINSTALL=0
PURGE=0
GNOME_EXT="auto"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-deps) DO_DEPS=1 ;;
        --no-picker-deps) NO_PICKER_DEPS=1 ;;
        --skip-engine) SKIP_ENGINE=1 ;;
        --engine-dir) ENGINE_DIR="$2"; shift ;;
        --start) START=1 ;;
        --uninstall) UNINSTALL=1 ;;
        --purge) PURGE=1 ;;
        --gnome) GNOME_EXT="yes" ;;
        --no-gnome) GNOME_EXT="no" ;;
        --help|-h)
            sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

if [[ -t 1 && -z "${NO_COLOR:-}" && "${TERM:-dumb}" != "dumb" ]]; then
    C_RESET=$'\033[0m'; C_RED=$'\033[31m'; C_YELLOW=$'\033[33m'; C_BLUE=$'\033[34m'
else
    C_RESET=""; C_RED=""; C_YELLOW=""; C_BLUE=""
fi
if [[ "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" == *[Uu][Tt][Ff]*8* ]]; then S_STEP="▸"; S_WARN="⚠"; S_FAIL="✖"; else S_STEP=">"; S_WARN="!"; S_FAIL="x"; fi
say()  { printf '  %s%s%s %s\n' "$C_BLUE" "$S_STEP" "$C_RESET" "$*"; }
warn() { printf '  %s%s warning:%s %s\n' "$C_YELLOW" "$S_WARN" "$C_RESET" "$*" >&2; }
die()  { printf '\n  %s%s error:%s %s\n' "$C_RED" "$S_FAIL" "$C_RESET" "$*" >&2; exit 1; }

have() { command -v "$1" >/dev/null 2>&1; }

if [[ "$(uname -s)" != "Linux" ]]; then
    die "This application only runs on Linux."
fi

if [[ "$UNINSTALL" == "1" ]]; then
    say "Stopping and disabling the user service"
    systemctl --user stop wpe-linux.service 2>/dev/null || true
    systemctl --user disable wpe-linux.service 2>/dev/null || true
    rm -f "$UNIT" "$PREFIX/bin/wpe-linux" "$PREFIX/bin/wpe-x11-helper"
    systemctl --user daemon-reload 2>/dev/null || true
    rm -rf "$DATA_DIR" "$EXT_DIR"
    if [[ "$PURGE" == "1" ]]; then
        rm -rf "$CONFIG_DIR" "${XDG_STATE_HOME:-$HOME/.local/state}/wpe-linux"
        say "Removed configuration and state as well."
    else
        say "Kept $CONFIG_DIR (use --purge to remove it)."
    fi
    say "Uninstalled. The renderer in $ENGINE_DIR was left untouched."
    exit 0
fi

# ---------------------------------------------------------------------------
# distribution packages

RUNTIME_PACKAGES=(
    python3
    python3-tkinter
    python3-pillow
    python3-gobject
    python3-dbus
    wayland-utils
    kscreen
    pipewire-utils
    mesa-libGL
    mesa-libEGL
    mesa-libgbm
    libdrm
    libX11
    libXext
    libXfixes
    libXrandr
    libXinerama
    libXcursor
    libXi
    libXxf86vm
    libXScrnSaver
    glew
    glfw
    sdl2-compat
    lz4-libs
    mpv-libs
    pulseaudio-libs
    fftw-libs-double
    gmp
    freetype
    zlib-ng-compat
    dbus-libs
    gtk3
    nss
    nspr
    alsa-lib
    freeglut
)

BUILD_PACKAGES=(
    gcc
    gcc-c++
    cmake
    git
    make
    pkgconf-pkg-config
    alsa-lib-devel
    dbus-devel
    ffmpeg-free-devel
    fftw-devel
    freeglut-devel
    freetype-devel
    glew-devel
    glfw-devel
    glm-devel
    gmp-devel
    gtk3
    libX11-devel
    libXcursor-devel
    libXext-devel
    libXi-devel
    libXinerama-devel
    libXrandr-devel
    libXScrnSaver-devel
    libXxf86vm-devel
    libdrm-devel
    lz4-devel
    mesa-libEGL-devel
    mesa-libGL-devel
    mesa-libgbm-devel
    nspr
    nss
    pulseaudio-libs-devel
    SDL2-devel
    wayland-devel
    wayland-protocols-devel
    zlib-ng-compat-devel
)

# Пакеты окна выбора ставит установщик в корне (он спрашивает, какие окна нужны).
if [[ "$NO_PICKER_DEPS" == "1" ]]; then
    PICKER_PACKAGES=(python3-tkinter python3-pillow python3-gobject)
    _filtered=()
    for _pkg in "${RUNTIME_PACKAGES[@]}"; do
        _keep=1
        for _skip in "${PICKER_PACKAGES[@]}"; do [[ "$_pkg" == "$_skip" ]] && _keep=0; done
        [[ "$_keep" == "1" ]] && _filtered+=("$_pkg")
    done
    RUNTIME_PACKAGES=("${_filtered[@]}")
fi

if [[ -f /etc/fedora-release ]]; then
    RPMFUSION_URL="https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
    if [[ "$DO_DEPS" == "1" ]]; then
        SUDO=""
        [[ "$(id -u)" != "0" ]] && SUDO="sudo"
        say "Installing runtime packages"
        $SUDO dnf -y install --setopt=install_weak_deps=False "${RUNTIME_PACKAGES[@]}"
        if [[ "$SKIP_ENGINE" != "1" ]]; then
            say "Installing build packages"
            $SUDO dnf -y install --setopt=install_weak_deps=False "${BUILD_PACKAGES[@]}"
            $SUDO dnf -y install "$RPMFUSION_URL"
            # Full H.264/HEVC decoding for video wallpapers and mpv headers.
            $SUDO dnf -y install --allowerasing --setopt=install_weak_deps=False \
                libavcodec-freeworld mpv mpv-devel
        fi
    else
        cat <<EOF
Distribution packages are not installed automatically.

On Fedora run:

  sudo dnf install ${RUNTIME_PACKAGES[*]}

For a source build also run:

  sudo dnf install ${BUILD_PACKAGES[*]}
  sudo dnf install $RPMFUSION_URL
  sudo dnf install --allowerasing libavcodec-freeworld mpv mpv-devel

Then re-run: ./scripts/install.sh --skip-engine (or let it build the engine).
EOF
    fi
elif have apt-get; then
    warn "Debian/Ubuntu is not the primary target. Install the equivalents of:"
    warn "  libx11-dev libxext-dev libxfixes-dev libglew-dev libglfw3-dev libmpv-dev"
    warn "  libsdl2-dev liblz4-dev libavcodec-dev libavformat-dev libswscale-dev"
    warn "  libglm-dev libpulse-dev libfftw3-dev libgmp-dev libfreetype-dev"
    warn "  python3-gi wayland-utils"
fi

# ---------------------------------------------------------------------------
# renderer

ENGINE_BIN=""
if [[ -x "$ENGINE_DIR/linux-wallpaperengine" ]]; then
    ENGINE_BIN="$ENGINE_DIR/linux-wallpaperengine"
elif have linux-wallpaperengine; then
    ENGINE_BIN="$(command -v linux-wallpaperengine)"
fi

if [[ "$SKIP_ENGINE" != "1" ]] && [[ -z "$ENGINE_BIN" ]]; then
    say "Renderer not found; building it now (this can take 10-30 minutes)"
    "$ROOT/scripts/build-engine.sh" --prefix "$ENGINE_DIR"
    ENGINE_BIN="$ENGINE_DIR/linux-wallpaperengine"
fi
if [[ ! -x "$ENGINE_BIN" ]]; then
    die "No renderer at $ENGINE_DIR/linux-wallpaperengine. Run scripts/build-engine.sh first."
fi
say "Renderer: $ENGINE_BIN"

# ---------------------------------------------------------------------------
# python package and launchers

# Переустановка останавливает всё, что связано с wpe-linux: демон, рендереры,
# вспомогательный помощник и открытые окна выбора (GTK и Tk). Они держат старый
# код в памяти, поэтому без остановки обновление не вступает в силу. Если демон
# работал, он запускается снова, чтобы обои вернулись. Окна выбора сами не открываются.
WAS_RUNNING=0

# Процессы ищем по argv программы, а не по тексту командной строки: поиск
# `pkill -f "wpe-linux"` задевает и оболочку, в которой выполняется установщик.
# Аргументы: необязательная команда (daemon, picker, ...) — без неё совпадает любая.
wpe_linux_pids() {
    local want="${1:-}" dir pid i name next
    local -a args
    for dir in /proc/[0-9]*; do
        pid="${dir#/proc/}"
        [[ "$pid" == "$$" ]] && continue
        { mapfile -d '' -t args < "$dir/cmdline"; } 2>/dev/null || continue
        for i in 0 1 2; do
            name="${args[$i]:-}"
            name="${name##*/}"
            if [[ "$name" == "wpe-linux" ]] \
                || [[ "$name" == "wpe_linux" && $i -ge 1 && "${args[$((i - 1))]:-}" == "-m" ]]; then
                next="${args[$((i + 1))]:-}"
                if [[ -z "$want" || "$next" == "$want" ]]; then echo "$pid"; fi
                break
            fi
        done
    done
    return 0
}

# Процессы по имени программы (рендерер, помощник): имя файла первого аргумента.
named_pids() {
    local want="$1" dir pid a0 a1
    for dir in /proc/[0-9]*; do
        pid="${dir#/proc/}"
        [[ "$pid" == "$$" ]] && continue
        a0="$(tr '\0' '\n' < "$dir/cmdline" 2>/dev/null | sed -n 1p)" || continue
        a1="$(tr '\0' '\n' < "$dir/cmdline" 2>/dev/null | sed -n 2p)" || continue
        # Бинарник: имя в argv[0]. Скрипт (#!/usr/bin/env bash): имя в argv[1].
        if [[ "${a0##*/}" == "$want" || "${a1##*/}" == "$want" ]]; then echo "$pid"; fi
    done
    return 0
}

stop_everything() {
    systemctl --user stop wpe-linux.service 2>/dev/null || true
    local pids
    pids="$( { wpe_linux_pids; named_pids linux-wallpaperengine; named_pids wpe-x11-helper; } | sort -u || true )"
    [[ -n "$pids" ]] || return 0
    say "Останавливаю запущенное от wpe-linux (демон, рендереры, окна выбора): $(echo $pids)"
    kill -TERM $pids 2>/dev/null || true
    local _ alive
    for _ in $(seq 1 30); do
        alive=""
        for pid in $pids; do kill -0 "$pid" 2>/dev/null && alive="$alive $pid"; done
        [[ -z "$alive" ]] && break
        sleep 0.1
    done
    for pid in $alive; do kill -KILL "$pid" 2>/dev/null || true; done
}

if systemctl --user is-active --quiet wpe-linux.service 2>/dev/null || [[ -n "$(wpe_linux_pids daemon)" ]]; then
    WAS_RUNNING=1
fi
stop_everything

mkdir -p "$DATA_DIR"
say "Installing Python package to $DATA_DIR"
rm -rf "$DATA_DIR/wpe_linux"
cp -a "$ROOT/src/wpe_linux" "$DATA_DIR/"
find "$DATA_DIR/wpe_linux" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

mkdir -p "$PREFIX/bin"
write_launcher() {
    local name="$1"
    cat > "$PREFIX/bin/$name" <<EOF
#!/usr/bin/env python3
import os
import sys

# Child processes (the daemon re-executes itself with -m wpe_linux) inherit PYTHONPATH.
os.environ["PYTHONPATH"] = os.pathsep.join(p for p in ["$DATA_DIR", os.environ.get("PYTHONPATH", "")] if p)
sys.path.insert(0, "$DATA_DIR")
from wpe_linux.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
EOF
    chmod 755 "$PREFIX/bin/$name"
}
write_launcher wpe-linux
# The old second command name is gone; remove a launcher left by an earlier install.
rm -f "$PREFIX/bin/wallpaperctl"

# Application menu entry ("Пуск" / app launcher) that opens the picker.
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS_DIR"
cat > "$APPS_DIR/wpe-linux.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=wpe-linux
Comment=Обои Wallpaper Engine из Steam
Exec=$PREFIX/bin/wpe-linux picker
Icon=preferences-desktop-wallpaper
Terminal=false
Categories=Settings;DesktopSettings;
StartupNotify=false
DESKTOP
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true

# ---------------------------------------------------------------------------
# X11 helper

HELPER="$ROOT/native/wpe-x11-helper"
if [[ ! -x "$HELPER" ]]; then
    if have make && have cc; then
        say "Building the XWayland desktop helper"
        make -C "$ROOT/native" >/dev/null
    fi
fi
if [[ -x "$HELPER" ]]; then
    install -Dm755 "$HELPER" "$PREFIX/bin/wpe-x11-helper"
    say "XWayland helper: $PREFIX/bin/wpe-x11-helper"
else
    warn "Could not build wpe-x11-helper (missing libX11/libXfixes headers)."
    warn "GNOME and the KDE desktop-window fallback need it."
fi

# ---------------------------------------------------------------------------
# systemd user service

say "Installing systemd user service"
mkdir -p "$UNIT_DIR"
sed "s|@WPE_BIN@|$PREFIX/bin/wpe-linux|g" \
    "$ROOT/packaging/systemd/wpe-linux.service.in" > "$UNIT"
systemctl --user daemon-reload 2>/dev/null || true
# Make the graphical session environment visible to the user manager so the
# daemon can find the Wayland socket even when it starts with the session.
systemctl --user import-environment \
    WAYLAND_DISPLAY DISPLAY XDG_SESSION_TYPE XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR NIRI_SOCKET \
    2>/dev/null || true
if systemctl --user enable wpe-linux.service >/dev/null 2>&1; then
    say "Enabled wpe-linux.service (starts on login)"
else
    warn "Could not enable the user service. Start it manually with:"
    warn "  systemctl --user start wpe-linux.service"
fi

# ---------------------------------------------------------------------------
# GNOME extension

if [[ "$GNOME_EXT" == "auto" ]]; then
    case "${XDG_CURRENT_DESKTOP:-}" in
        *GNOME*|*Unity*) GNOME_EXT="yes" ;;
        *) GNOME_EXT="no" ;;
    esac
fi
if [[ "$GNOME_EXT" == "yes" ]]; then
    say "Installing GNOME Shell extension"
    mkdir -p "$EXT_DIR"
    cp -a "$ROOT/gnome_extension/wpe-linux@local/." "$EXT_DIR/"
    if have gnome-extensions; then
        gnome-extensions enable wpe-linux@local 2>/dev/null || true
        warn "Log out and back in (on Wayland) so GNOME Shell loads the extension."
    else
        warn "Install gnome-shell's gnome-extensions tool, then enable wpe-linux@local."
    fi
fi

# ---------------------------------------------------------------------------
# Desktop icons (GNOME draws none by itself; an extension is required)

if [[ "$GNOME_EXT" == "yes" ]]; then
    say "Checking GNOME desktop icons extension"
    "$PREFIX/bin/wpe-linux" icons || warn "Desktop icons are not active yet (see the message above)."
fi

# ---------------------------------------------------------------------------
# configuration and final checks

mkdir -p "$CONFIG_DIR"
if [[ ! -f "$CONFIG_DIR/config.json" ]]; then
    "$PREFIX/bin/wpe-linux" info >/dev/null 2>&1 || true
fi

if [[ "$START" == "1" ]]; then
    say "Starting the daemon"
    "$PREFIX/bin/wpe-linux" start || warn "The daemon did not start; run `wpe-linux doctor`."
elif [[ "$WAS_RUNNING" == "1" ]]; then
    say "Возвращаю демон (он был запущен до переустановки)"
    systemctl --user start wpe-linux.service 2>/dev/null \
        || "$PREFIX/bin/wpe-linux" start \
        || warn "Демон не запустился; запустите вручную: wpe-linux start"
fi

cat <<EOF

$(say "Installation complete")

Next steps:
  1. Subscribe to wallpapers in Steam -> Wallpaper Engine Workshop.
  2. Let Steam download them (Steam -> Downloads).  Check with:
       wpe-linux list --missing
  3. Assign a wallpaper to every monitor:
       wpe-linux apply <workshop-id-or-title> --display all
  4. Check the result:
       wpe-linux status
       wpe-linux doctor

The daemon is enabled as a systemd user service and restores your assignments
at login.  Log files: ${XDG_STATE_HOME:-$HOME/.local/state}/wpe-linux/logs/
EOF
