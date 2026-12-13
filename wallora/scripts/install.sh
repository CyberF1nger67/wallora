#!/usr/bin/env bash
#
# Install Wallpaper Engine for Linux (Steam Edition) for the current user.
#
# Wrapper and service stage. The main entry point is ./install.sh in the project root:
# it installs packages, builds the engine, and then calls this script.
# Run this file directly only to reinstall the service or the wrapper.
#
# It does NOT copy or re-download wallpapers.  It installs:
#   * the linux-wallpaperengine renderer under ~/.local/opt/wallora/engine
#   * the wallora / wallora commands under ~/.local/bin
#   * the XWayland desktop helper
#   * a systemd user service (login/reboot restore)
#   * the optional GNOME Shell extension
#
# Usage:
#   ./scripts/install.sh                 # build renderer if needed, install
#   ./scripts/install.sh --install-deps  # also run the dnf commands with sudo
#   ./scripts/install.sh --install-deps --no-picker-deps  # without picker packages (install.sh in the root installs them)
#   ./scripts/install.sh --skip-engine   # use an existing renderer
#   ./scripts/install.sh --engine-dir DIR
#   ./scripts/install.sh --start         # start the service immediately
#   ./scripts/install.sh --uninstall
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/wallora"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/wallora"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/wallora.service"
EXT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/wallora@local"
CINNAMON_EXT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cinnamon/extensions/wallora@local"
ENGINE_DIR="${WPE_ENGINE_PREFIX:-$HOME/.local/opt/wallora/engine}"

DO_DEPS=0
NO_PICKER_DEPS=0
SKIP_ENGINE=0
START=0
UNINSTALL=0
PURGE=0
GNOME_EXT="auto"
CINNAMON_EXT="auto"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-deps) DO_DEPS=1 ;;
        --no-picker-deps) NO_PICKER_DEPS=1 ;;
        --skip-engine) SKIP_ENGINE=1 ;;
        --engine-dir) [[ $# -ge 2 ]] || { echo "--engine-dir requires an argument" >&2; exit 2; }; ENGINE_DIR="$2"; shift ;;
        --start) START=1 ;;
        --uninstall) UNINSTALL=1 ;;
        --purge) PURGE=1 ;;
        --gnome) GNOME_EXT="yes" ;;
        --no-gnome) GNOME_EXT="no" ;;
        --cinnamon) CINNAMON_EXT="yes" ;;
        --no-cinnamon) CINNAMON_EXT="no" ;;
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
# shared package lists and helpers (also used by the root install.sh)
source "$(dirname "${BASH_SOURCE[0]}")/lib/packages.sh"

if [[ "$(uname -s)" != "Linux" ]]; then
    die "This application only runs on Linux."
fi

# Cinnamon keeps the list of enabled extensions in gsettings.  These helpers add
# or remove wallora@local there and keep every other entry as it is.
cinnamon_set_enabled() {
    local action="$1" current updated
    current="$(gsettings get org.cinnamon enabled-extensions 2>/dev/null)" || return 1
    updated="$(python3 - "$action" "$current" <<'PY'
import ast, sys
action, raw = sys.argv[1], sys.argv[2].strip()
if raw.startswith("@as"):
    raw = raw[3:].strip()
try:
    items = [str(item) for item in ast.literal_eval(raw)]
except (ValueError, SyntaxError):
    items = []
items = [item for item in items if item != "wallora@local"]
if action == "enable":
    items.append("wallora@local")
print(repr(items))
PY
)" || return 1
    gsettings set org.cinnamon enabled-extensions "$updated"
}

cinnamon_disable_extension() {
    cinnamon_set_enabled disable
}

if [[ "$UNINSTALL" == "1" ]]; then
    # Stop the daemon first: a daemon started by hand (not by the service) would keep running.
    if [[ -x "$PREFIX/bin/wallora" ]]; then
        say "Stopping wallora"
        "$PREFIX/bin/wallora" stop >/dev/null 2>&1 || true
    fi
    say "Stopping and disabling the user service"
    systemctl --user stop wallora.service 2>/dev/null || true
    systemctl --user disable wallora.service 2>/dev/null || true
    rm -f "$UNIT" "$PREFIX/bin/wallora" "$PREFIX/bin/wallora-x11-helper"
    systemctl --user daemon-reload 2>/dev/null || true
    rm -rf "$DATA_DIR" "$EXT_DIR" "$CINNAMON_EXT_DIR"
    if have gsettings; then
        cinnamon_disable_extension || true
    fi
    if [[ "$PURGE" == "1" ]]; then
        rm -rf "$CONFIG_DIR" "${XDG_STATE_HOME:-$HOME/.local/state}/wallora"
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


# The root installer installs the picker packages (it asks which windows are needed).
if [[ "$NO_PICKER_DEPS" == "1" ]]; then
    PICKER_PACKAGES=(python3-gobject)
    _filtered=()
    for _pkg in "${RUNTIME_PACKAGES[@]}"; do
        _keep=1
        for _skip in "${PICKER_PACKAGES[@]}"; do [[ "$_pkg" == "$_skip" ]] && _keep=0; done
        [[ "$_keep" == "1" ]] && _filtered+=("$_pkg")
    done
    RUNTIME_PACKAGES=("${_filtered[@]}")
fi

if [[ -f /etc/fedora-release ]]; then
    if [[ "$DO_DEPS" == "1" ]]; then
        SUDO=""
        [[ "$(id -u)" != "0" ]] && SUDO="sudo"
        say "Installing runtime packages"
        $SUDO dnf -y install --setopt=install_weak_deps=False "${RUNTIME_PACKAGES[@]}"
        if [[ "$SKIP_ENGINE" != "1" ]]; then
            say "Installing build packages"
            $SUDO dnf -y install --setopt=install_weak_deps=False "${ENGINE_BUILD_PACKAGES[@]}"
            # RPM Fusion: full H.264/HEVC decoding for video wallpapers and mpv headers.
            dnf_install_rpmfusion_codecs
        fi
    else
        cat <<EOF
Distribution packages are not installed automatically.

On Fedora run:

  sudo dnf install ${RUNTIME_PACKAGES[*]}

For a source build also run:

  sudo dnf install ${ENGINE_BUILD_PACKAGES[*]}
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

# Reinstalling stops everything related to wallora: the daemon, renderers,
# the helper, and open picker windows (GTK). They keep the old
# code in memory, so without stopping the update does not take effect. If the daemon
# was running, it is started again so the wallpapers come back. Picker windows are not opened automatically.
WAS_RUNNING=0

# Processes are matched by the program's argv, not by the command-line text: searching
# with `pkill -f "wallora"` would also hit the shell that runs the installer.
# Arguments: an optional command (daemon, picker, ...); without it, any command matches.
wallora_pids() {
    local want="${1:-}" dir pid i name next
    local -a args
    for dir in /proc/[0-9]*; do
        pid="${dir#/proc/}"
        [[ "$pid" == "$$" ]] && continue
        { mapfile -d '' -t args < "$dir/cmdline"; } 2>/dev/null || continue
        for i in 0 1 2; do
            name="${args[$i]:-}"
            name="${name##*/}"
            if [[ "$name" == "wallora" ]] \
                || [[ "$name" == "wallora" && $i -ge 1 && "${args[$((i - 1))]:-}" == "-m" ]]; then
                next="${args[$((i + 1))]:-}"
                if [[ -z "$want" || "$next" == "$want" ]]; then echo "$pid"; fi
                break
            fi
        done
    done
    return 0
}

# Processes by program name (renderer, helper): the file name of the first argument.
named_pids() {
    local want="$1" dir pid a0 a1
    for dir in /proc/[0-9]*; do
        pid="${dir#/proc/}"
        [[ "$pid" == "$$" ]] && continue
        a0="$(tr '\0' '\n' < "$dir/cmdline" 2>/dev/null | sed -n 1p)" || continue
        a1="$(tr '\0' '\n' < "$dir/cmdline" 2>/dev/null | sed -n 2p)" || continue
        # Binary: name in argv[0]. Script (#!/usr/bin/env bash): name in argv[1].
        if [[ "${a0##*/}" == "$want" || "${a1##*/}" == "$want" ]]; then echo "$pid"; fi
    done
    return 0
}

stop_everything() {
    systemctl --user stop wallora.service 2>/dev/null || true
    local pids
    pids="$( { wallora_pids; named_pids linux-wallpaperengine; named_pids wallora-x11-helper; } | sort -u || true )"
    [[ -n "$pids" ]] || return 0
    say "Останавливаю запущенное от wallora (демон, рендереры, окна выбора): $(echo $pids)"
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

if systemctl --user is-active --quiet wallora.service 2>/dev/null || [[ -n "$(wallora_pids daemon)" ]]; then
    WAS_RUNNING=1
fi
stop_everything

mkdir -p "$DATA_DIR"
say "Installing Python package to $DATA_DIR"
rm -rf "$DATA_DIR/wallora"
cp -a "$ROOT/src/wallora" "$DATA_DIR/"
find "$DATA_DIR/wallora" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

mkdir -p "$PREFIX/bin"
write_launcher() {
    local name="$1"
    cat > "$PREFIX/bin/$name" <<EOF
#!/usr/bin/env python3
import os
import sys

# Child processes (the daemon re-executes itself with -m wallora) inherit PYTHONPATH.
os.environ["PYTHONPATH"] = os.pathsep.join(p for p in ["$DATA_DIR", os.environ.get("PYTHONPATH", "")] if p)
sys.path.insert(0, "$DATA_DIR")
from wallora.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
EOF
    chmod 755 "$PREFIX/bin/$name"
}
write_launcher wallora
# The old second command name is gone; remove a launcher left by an earlier install.
rm -f "$PREFIX/bin/wallpaperctl"

# Application menu entry ("Start" / app launcher) that opens the picker.
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS_DIR"
cat > "$APPS_DIR/wallora.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=wallora
Comment=Обои Wallpaper Engine из Steam
Exec=$PREFIX/bin/wallora picker
Icon=preferences-desktop-wallpaper
Terminal=false
Categories=Settings;DesktopSettings;
StartupNotify=false
DESKTOP
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true

# ---------------------------------------------------------------------------
# X11 helper

HELPER="$ROOT/native/wallora-x11-helper"
if [[ ! -x "$HELPER" ]]; then
    if have make && have cc; then
        say "Building the XWayland desktop helper"
        make -C "$ROOT/native" >/dev/null
    fi
fi
if [[ -x "$HELPER" ]]; then
    install -Dm755 "$HELPER" "$PREFIX/bin/wallora-x11-helper"
    say "XWayland helper: $PREFIX/bin/wallora-x11-helper"
else
    warn "Could not build wallora-x11-helper (missing libX11/libXfixes headers)."
    warn "GNOME and the KDE desktop-window fallback need it."
fi

# ---------------------------------------------------------------------------
# systemd user service

say "Installing systemd user service"
mkdir -p "$UNIT_DIR"
sed "s|@WALLORA_BIN@|$PREFIX/bin/wallora|g" \
    "$ROOT/packaging/systemd/wallora.service.in" > "$UNIT"
systemctl --user daemon-reload 2>/dev/null || true
# Make the graphical session environment visible to the user manager so the
# daemon can find the Wayland socket even when it starts with the session.
systemctl --user import-environment \
    WAYLAND_DISPLAY DISPLAY XDG_SESSION_TYPE XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR NIRI_SOCKET \
    2>/dev/null || true
if systemctl --user enable wallora.service >/dev/null 2>&1; then
    say "Enabled wallora.service (starts on login)"
else
    warn "Could not enable the user service. Start it manually with:"
    warn "  systemctl --user start wallora.service"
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
    cp -a "$ROOT/gnome_extension/wallora@local/." "$EXT_DIR/"
    if have gnome-extensions; then
        gnome-extensions enable wallora@local 2>/dev/null || true
        warn "Log out and back in (on Wayland) so GNOME Shell loads the extension."
    else
        warn "Install gnome-shell's gnome-extensions tool, then enable wallora@local."
    fi
fi

# ---------------------------------------------------------------------------
# Cinnamon extension (reports open windows so the wallpaper can pause)

# Cinnamon is detected from the session variables, and as a fallback from a running
# cinnamon process, so the check also works under sudo or when the variables are cleared.
cinnamon_detected() {
    local hint="${XDG_CURRENT_DESKTOP:-}:${XDG_SESSION_DESKTOP:-}:${DESKTOP_SESSION:-}"
    [[ "${hint,,}" == *cinnamon* ]] && return 0
    pgrep -x cinnamon >/dev/null 2>&1 && return 0
    return 1
}

if [[ "$CINNAMON_EXT" == "auto" ]]; then
    if cinnamon_detected; then CINNAMON_EXT="yes"; else CINNAMON_EXT="no"; fi
fi
if [[ "$CINNAMON_EXT" == "yes" ]]; then
    say "Installing Cinnamon extension"
    rm -rf "$CINNAMON_EXT_DIR"
    mkdir -p "$(dirname "$CINNAMON_EXT_DIR")"
    cp -a "$ROOT/cinnamon_extension/wallora@local" "$CINNAMON_EXT_DIR"
    # Cinnamon refuses an extension whose cinnamon-version list does not contain the
    # running release. Without the field the extension loads on any version.
    python3 - "$CINNAMON_EXT_DIR/metadata.json" <<'PYMETA'
import json, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as f:
    meta = json.load(f)
meta.pop("cinnamon-version", None)
with open(path, "w", encoding="utf-8") as f:
    json.dump(meta, f, indent=2, ensure_ascii=False)
    f.write("\n")
PYMETA
    enabled=""
    if have gsettings && cinnamon_set_enabled enable; then
        enabled="$(gsettings get org.cinnamon enabled-extensions 2>/dev/null || true)"
    fi
    if [[ "$enabled" == *"wallora@local"* ]]; then
        say "Enabled wallora@local in Cinnamon"
        warn "Log out and back in so Cinnamon loads the extension (Wayland cannot restart it)."
    else
        warn "Could not enable the Cinnamon extension automatically."
        warn "Open System Settings -> Extensions, enable 'wallora', then log out and back in."
    fi
else
    say "Not a Cinnamon session: Cinnamon extension skipped"
fi

# ---------------------------------------------------------------------------
# Desktop icons (GNOME draws none by itself; an extension is required)

if [[ "$GNOME_EXT" == "yes" ]]; then
    say "Checking GNOME desktop icons extension"
    "$PREFIX/bin/wallora" icons || warn "Desktop icons are not active yet (see the message above)."
fi

# ---------------------------------------------------------------------------
# configuration and final checks

mkdir -p "$CONFIG_DIR"
if [[ ! -f "$CONFIG_DIR/config.json" ]]; then
    "$PREFIX/bin/wallora" info >/dev/null 2>&1 || true
fi

if [[ "$START" == "1" ]]; then
    say "Starting the daemon"
    "$PREFIX/bin/wallora" start || warn "The daemon did not start; run `wallora doctor`."
elif [[ "$WAS_RUNNING" == "1" ]]; then
    say "Возвращаю демон (он был запущен до переустановки)"
    systemctl --user start wallora.service 2>/dev/null \
        || "$PREFIX/bin/wallora" start \
        || warn "Демон не запустился; запустите вручную: wallora start"
fi

cat <<EOF

$(say "Installation complete")

Next steps:
  1. Subscribe to wallpapers in Steam -> Wallpaper Engine Workshop.
  2. Let Steam download them (Steam -> Downloads).  Check with:
       wallora list --missing
  3. Assign a wallpaper to every monitor:
       wallora apply <workshop-id-or-title> --display all
  4. Check the result:
       wallora status
       wallora doctor

The daemon is enabled as a systemd user service and restores your assignments
at login.  Log files: ${XDG_STATE_HOME:-$HOME/.local/state}/wallora/logs/
EOF
