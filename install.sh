#!/usr/bin/env bash
#
# Unified installer for wallora.
#
# The wallora wrapper is always installed. Everything else is chosen from a list:
#   * the linux-wallpaperengine engine (built from the fork; required to show wallpapers);
#   * the GTK 4 picker (the main UI, native on Wayland);
# System packages for the selected components are installed (dnf on Fedora, apt on Debian/Ubuntu).
#
# Usage:
#   ./install.sh                          # interactive selection (in a terminal)
#   ./install.sh --yes                    # no prompts: default values
#   ./install.sh --components all         # everything at once, no prompts
#   ./install.sh --components gtk         # only the wrapper and the GTK 4 picker
#   ./install.sh --components gtk,engine
#   ./install.sh --render-scale 0.75      # also sets render_scale in the config
#   ./install.sh --skip-build             # leave the engine alone
#   ./install.sh --rebuild                # force a rebuild of the engine
#   ./install.sh --no-deps                # don't install system packages
#   ./install.sh --start                  # start the daemon after installation
#   ./install.sh --jobs 8                 # build threads
#   ./install.sh --dry-run                # show actions without changing anything
#
# Components for --components: engine, gtk (comma-separated), or all, or none
# (none: wrapper only). Defaults: the engine if it is not installed yet; the GTK 4 picker.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shared package lists and helpers (also used by wallora/scripts/install.sh)
source "$ROOT/wallora/scripts/lib/packages.sh"
WRAPPER="$ROOT/wallora"
ENGINE_REPO="https://github.com/CyberF1nger67/linux-wallpaperengine.git"
ENGINE_PIN="183eea7d3d5e11800c235f34ee57941ceb872664"
ENGINE_SRC="${WPE_ENGINE_SRC:-$WRAPPER/vendor/linux-wallpaperengine}"
ENGINE_DIR="${WPE_ENGINE_PREFIX:-$HOME/.local/opt/wallora/engine}"
CONFIG_FILE="${WPE_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/wallora/config.json}"

RENDER_SCALE=""
DO_DEPS=1
SKIP_BUILD=0
FORCE_REBUILD=0
START=0
ASSUME_YES=0
DRY_RUN=0
COMPONENTS_ARG=""
JOBS="$(nproc 2>/dev/null || echo 4)"

# --- Output styling ------------------------------------------------------
# Colors are disabled when output is not a terminal, NO_COLOR is set, or TERM=dumb.
# Icons are replaced with ASCII equivalents when the locale is not UTF-8.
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
    printf '  %swallora%s  %sinstallation%s\n' "$C_BOLD$C_CYAN" "$C_RESET" "$C_DIM" "$C_RESET"
    printf '  %s' "$C_DIM"; rule 40; printf '%s' "$C_RESET"
}
# step NUM TOTAL TITLE: step header, e.g. [2/7] System packages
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
        --render-scale) [[ $# -ge 2 ]] || die "--render-scale requires an argument"; RENDER_SCALE="$2"; shift ;;
        --components) [[ $# -ge 2 ]] || die "--components requires an argument"; COMPONENTS_ARG="$2"; shift ;;
        --yes|-y) ASSUME_YES=1 ;;
        --dry-run) DRY_RUN=1 ;;
        --skip-build) SKIP_BUILD=1 ;;
        --rebuild) FORCE_REBUILD=1 ;;
        --no-deps) DO_DEPS=0 ;;
        --start) START=1 ;;
        --jobs|-j) [[ $# -ge 2 ]] || die "--jobs requires an argument"; JOBS="$2"; shift ;;
        --help|-h) sed -n '2,31p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "Unknown option: $1" ;;
    esac
    shift
done

if [[ -n "$RENDER_SCALE" ]]; then
    python3 -c 'import sys; v=float(sys.argv[1]); sys.exit(0 if 0.25 <= v <= 1.0 else 1)' "$RENDER_SCALE" \
        || die "--render-scale must be a number from 0.25 to 1.0"
fi

[[ -f "$WRAPPER/scripts/install.sh" ]] || die "wallora folder not found next to install.sh"

engine_installed() { [[ -x "$ENGINE_DIR/linux-wallpaperengine" ]]; }

# set_config_value SECTION KEY VALUE: writes one value into config.json and keeps the rest.
# The write is atomic (temporary file, then rename). An unreadable config is kept aside
# as config.json.broken-<time>, so a bad file never blocks the installation.
set_config_value() {
    python3 - "$CONFIG_FILE" "$1" "$2" "$3" <<'PY'
import json, os, sys, tempfile, time
path, section, key, raw = sys.argv[1:5]
try:
    value = json.loads(raw)
except ValueError:
    value = raw
if isinstance(value, float):
    value = round(value, 3)
data = {}
if os.path.exists(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError):
        backup = f"{path}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
        os.replace(path, backup)
        print(f"  ! config.json was unreadable; kept it as {backup}", file=sys.stderr)
        data = {}
if not isinstance(data.get(section), dict):
    data[section] = {}
data[section][key] = value
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".config-", suffix=".tmp")
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
os.replace(tmp, path)
PY
}

# run CMD...: executes the command normally; with --dry-run it only prints it.
run() {
    if [[ "$DRY_RUN" == "1" ]]; then
        dry "$*"
    else
        "$@"
    fi
}

SUDO=""
[[ "$(id -u)" != "0" ]] && SUDO="sudo"

PKG_FAMILY="$(pkg_family)"  # dnf, apt or none (WPE_PKG_FAMILY overrides it for tests)

# ---------------------------------------------------------------------------
# Packages per component

# Picker packages per distribution family.
declare -A PICKER_DNF=(
    [gtk]="gtk4 python3-gobject"
)
declare -A PICKER_APT=(
    [gtk]="gir1.2-gtk-4.0 python3-gi"
)

# ---------------------------------------------------------------------------
# Component selection

# Order and labels of menu items. The wrapper is always installed, so it is not in the list.
MENU_KEYS=(engine gtk)
declare -A CHOSEN=()

short_of() {
    case "$1" in
        engine) echo "linux-wallpaperengine engine" ;;
        gtk) echo "GTK 4 picker" ;;
    esac
}

label_of() {
    case "$1" in
        engine) echo "linux-wallpaperengine engine — built from the fork at a pinned commit (CEF ~1 GB, 10–30 minutes). Wallpapers are not shown without it." ;;
        gtk) echo "GTK 4 picker — the main UI, native on Wayland (gtk4, python3-gobject)" ;;
    esac
}

default_engine() {
    if [[ "$SKIP_BUILD" == "1" ]]; then echo 0; return; fi
    if [[ "$FORCE_REBUILD" == "1" ]] || ! engine_installed; then echo 1; else echo 0; fi
}

set_defaults() {
    CHOSEN[engine]="$(default_engine)"
    CHOSEN[gtk]=1
}

# --components: a list of engine, gtk (picker-gtk also works); or all, none.
apply_components_arg() {
    local item
    for item in "${MENU_KEYS[@]}"; do CHOSEN[$item]=0; done
    IFS=',' read -r -a items <<< "$COMPONENTS_ARG"
    for item in "${items[@]}"; do
        case "$item" in
            all) for key in "${MENU_KEYS[@]}"; do CHOSEN[$key]=1; done ;;
            none) ;;
            engine|gtk) CHOSEN[$item]=1 ;;
            picker-gtk) CHOSEN[gtk]=1 ;;
            *) die "Unknown component: $item (expected engine, gtk, all, none)" ;;
        esac
    done
}

print_menu() {
    echo
    echo "  What to install ${C_DIM}(the wallora wrapper is always installed)${C_RESET}:"
    local i=1 key mark
    for key in "${MENU_KEYS[@]}"; do
        mark=" "; [[ "${CHOSEN[$key]}" == "1" ]] && mark="x"
        printf '  %s%d)%s [%s] %s\n' "$C_CYAN" "$i" "$C_RESET" "$mark" "$(label_of "$key")"
        if [[ "$key" == "engine" ]] && engine_installed && [[ "$FORCE_REBUILD" == "0" ]]; then
            printf '      %s%s%s\n' "$C_DIM" "engine already installed in $ENGINE_DIR — no build needed (--rebuild will rebuild it)" "$C_RESET"
        fi
        i=$((i + 1))
    done
    echo
    echo "  ${C_DIM}Numbers separated by spaces toggle an item; Enter — continue; a — all; n — none.${C_RESET}"
}

interactive_select() {
    while true; do
        print_menu
        local line=""
        read -r -p "> " line || die "Input aborted"
        case "$line" in
            "") return 0 ;;
            a|A) for key in "${MENU_KEYS[@]}"; do CHOSEN[$key]=1; done ;;
            n|N) for key in "${MENU_KEYS[@]}"; do CHOSEN[$key]=0; done ;;
            *)
                read -r -a tokens <<< "$line"
                for token in "${tokens[@]}"; do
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
    echo "  ${C_BOLD}Will be installed:${C_RESET}"
    ok "wallora wrapper (CLI, daemon, service)"
    local key
    for key in "${MENU_KEYS[@]}"; do
        [[ "${CHOSEN[$key]}" == "1" ]] && ok "$(short_of "$key")"
    done
    if [[ "${CHOSEN[engine]}" == "0" ]] && ! engine_installed; then
        warn "Engine is not selected and not installed: wallpapers will not be shown. Select it later with: ./install.sh --components engine"
    fi
    if [[ "${CHOSEN[gtk]}" == "0" ]]; then
        warn "No picker window is selected: the picker will not open (apply, status, etc. still work)."
    fi
}

banner
step 1 6 "Component selection"
if [[ -n "$COMPONENTS_ARG" ]]; then
    set_defaults
    apply_components_arg
elif [[ "$ASSUME_YES" == "1" || ! -t 0 ]]; then
    set_defaults
else
    set_defaults
    interactive_select
fi

# Default picker: the only picker is GTK 4. Written to the config (ui.picker).
PICKER_DEFAULT=""
if [[ "${CHOSEN[gtk]}" == "1" ]]; then PICKER_DEFAULT="gtk"; fi

summary
echo
if [[ "$ASSUME_YES" == "0" && -t 0 && -z "$COMPONENTS_ARG" ]]; then
    read -r -p "Continue? [Y/n] " answer || answer="n"
    case "${answer:-y}" in y|Y|"") ;; *) echo "Cancelled."; exit 0 ;; esac
fi

# The engine build is needed if it is selected and either missing or a rebuild was requested.
BUILD_ENGINE=0
if [[ "${CHOSEN[engine]}" == "1" ]] && { [[ "$FORCE_REBUILD" == "1" ]] || ! engine_installed; }; then
    BUILD_ENGINE=1
fi

# ---------------------------------------------------------------------------
# 1. System packages for the selection

install_packages() {
    local family="$1"; shift
    local packages=("$@")
    [[ ${#packages[@]} -gt 0 ]] || return 0
    if [[ "$DO_DEPS" != "1" ]]; then
        say "Packages skipped (--no-deps): ${packages[*]}"
        return 0
    fi
    case "$family" in
        dnf)
            say "Installing packages (dnf): ${packages[*]}"
            run $SUDO dnf -y install --setopt=install_weak_deps=False "${packages[@]}"
            ;;
        apt)
            say "Installing packages (apt): ${packages[*]}"
            run $SUDO apt-get install -y "${packages[@]}"
            ;;
    esac
}

step 2 6 "System packages"
if [[ "$PKG_FAMILY" == "apt" && "$DO_DEPS" == "1" && "$DRY_RUN" == "0" ]]; then
    say "Updating package list (apt)"
    run $SUDO apt-get update -qq
fi

PICKER_PACKAGES=()
for key in gtk; do
    [[ "${CHOSEN[$key]}" == "1" ]] || continue
    case "$PKG_FAMILY" in
        dnf) read -r -a pkgs <<< "${PICKER_DNF[$key]}" ;;
        apt) read -r -a pkgs <<< "${PICKER_APT[$key]}" ;;
        *) pkgs=(); warn "Not Fedora or Debian/Ubuntu: install the packages for the $key picker manually." ;;
    esac
    PICKER_PACKAGES+=("${pkgs[@]}")
done
if [[ "$PKG_FAMILY" == "dnf" || "$PKG_FAMILY" == "apt" ]]; then
    install_packages "$PKG_FAMILY" "${PICKER_PACKAGES[@]+"${PICKER_PACKAGES[@]}"}"
fi

if [[ "$BUILD_ENGINE" == "1" && "$DO_DEPS" == "1" ]]; then
    if [[ "$PKG_FAMILY" == "dnf" ]]; then
        install_packages dnf "${ENGINE_BUILD_PACKAGES[@]}"
        say "Enabling RPM Fusion and installing mpv/libavcodec"
        dnf_install_rpmfusion_codecs
    else
        warn "Engine build packages are installed automatically on Fedora only. You need the system packages from README.md (section 'System packages (Fedora)')."
    fi
fi

# ---------------------------------------------------------------------------
# 3. Engine

step 3 6 "Engine"
if [[ "${CHOSEN[engine]}" == "1" && "$BUILD_ENGINE" == "0" ]]; then
    say "Engine already installed, skipping the build: $ENGINE_DIR/linux-wallpaperengine"
elif [[ "$BUILD_ENGINE" == "1" ]]; then
    say "Building the engine (the first build takes a long time: CEF ~1 GB)"
    if [[ ! -d "$ENGINE_SRC/src" ]]; then
        command -v git >/dev/null || die "git is needed to fetch the engine"
        run git clone --quiet "$ENGINE_REPO" "$ENGINE_SRC"
        run git -C "$ENGINE_SRC" checkout --quiet "$ENGINE_PIN"
        run git -C "$ENGINE_SRC" submodule update --init --recursive --quiet
    fi
    run cmake -S "$ENGINE_SRC" -B "$ENGINE_SRC/build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
    run cmake --build "$ENGINE_SRC/build" -j"$JOBS"
    if [[ "$DRY_RUN" == "0" ]]; then
        [[ -x "$ENGINE_SRC/build/output/linux-wallpaperengine" ]] \
            || die "Build did not produce build/output/linux-wallpaperengine. Please send the build log."
        # Copy into a staging folder first: if the copy fails, the old engine is still in place.
        STAGING="${ENGINE_DIR%/}.new"
        rm -rf "$STAGING"
        mkdir -p "$STAGING"
        cp -a "$ENGINE_SRC/build/output/." "$STAGING/"
        cp -a "$ENGINE_SRC/build/lib/"libkissfft* "$STAGING/" 2>/dev/null || true
        chmod +x "$STAGING/linux-wallpaperengine"
        if [[ -e "$ENGINE_DIR" ]]; then
            BACKUP="${ENGINE_DIR%/}-backup-$(date +%Y%m%d-%H%M%S)"
            say "Moving the old engine to: $BACKUP"
            mv "$ENGINE_DIR" "$BACKUP"
        fi
        say "Installing the engine to $ENGINE_DIR"
        mv "$STAGING" "$ENGINE_DIR"
    else
        dry "copying the engine to $ENGINE_DIR"
    fi
else
    say "Engine not selected, skipping (use --components engine to add it)"
fi

if [[ "$DRY_RUN" == "0" ]] && ! engine_installed; then
    die "Engine not found in $ENGINE_DIR. Select the engine in the list or run: ./install.sh --components engine,gtk"
fi

# ---------------------------------------------------------------------------
# 4. wallora wrapper (the engine is already in place, hence --skip-engine)

step 4 6 "wallora wrapper"
say "Installing wallora"
WRAP_ARGS=(--skip-engine --engine-dir "$ENGINE_DIR" --no-picker-deps)
[[ "$DO_DEPS" == "1" ]] && WRAP_ARGS+=(--install-deps)
if [[ "$DRY_RUN" == "1" ]]; then
    dry "$WRAPPER/scripts/install.sh ${WRAP_ARGS[*]}"
else
    WPE_ENGINE_REPLACED="$BUILD_ENGINE" "$WRAPPER/scripts/install.sh" "${WRAP_ARGS[@]}"
fi

# ---------------------------------------------------------------------------
step 5 6 "Settings"
# 5. render_scale into the config

if [[ -n "$RENDER_SCALE" ]]; then
    say "Writing render_scale=$RENDER_SCALE to $CONFIG_FILE"
    if [[ "$DRY_RUN" == "0" ]]; then
        mkdir -p "$(dirname "$CONFIG_FILE")"
        set_config_value engine render_scale "$RENDER_SCALE"
    fi
fi

# ---------------------------------------------------------------------------
# 5b. Default picker into the config (ui.picker)

if [[ -n "$PICKER_DEFAULT" ]]; then
    say "Default picker: $PICKER_DEFAULT (ui.picker in $CONFIG_FILE)"
    if [[ "$DRY_RUN" == "0" ]]; then
        mkdir -p "$(dirname "$CONFIG_FILE")"
        set_config_value ui picker "$PICKER_DEFAULT"
    fi
fi

# ---------------------------------------------------------------------------
# 6. Start

step 6 6 "Start"
if [[ "$START" == "1" ]]; then
    say "Starting wallora"
    if [[ "$DRY_RUN" == "1" ]]; then
        dry "$HOME/.local/bin/wallora start"
    else
        "$HOME/.local/bin/wallora" start || say "The daemon did not start: see ~/.local/state/wallora/logs/daemon.log"
    fi
else
    say "Start skipped (add --start to start right away)"
fi

if [[ "$DRY_RUN" == "1" ]]; then
    echo
    ok "Check (--dry-run) finished: nothing was installed."
    exit 0
fi

echo
rule 40 | sed "s/^/  ${C_GREEN}/;s/$/${C_RESET}/"
printf '  %s%s Done%s\n' "$C_BOLD$C_GREEN" "$S_OK" "$C_RESET"
echo
kv() { printf '  %s%s%s  %s\n' "$C_DIM" "$1" "$C_RESET" "$2"; }
kv "engine:       " "$ENGINE_DIR/linux-wallpaperengine"
kv "config:       " "$CONFIG_FILE"
kv "render_scale:" "${RENDER_SCALE:-unchanged}"
windows=""
[[ "${CHOSEN[gtk]}" == "1" ]] && windows="GTK 4"
kv "windows:      " "$windows"
kv "default:      " "${PICKER_DEFAULT:-not selected}  (change: ui.picker in the config or WPE_PICKER=gtk)"
kv "daemon log:  " "~/.local/state/wallora/logs/daemon.log"
echo
