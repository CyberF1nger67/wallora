#!/usr/bin/env bash
#
# Build the linux-wallpaperengine renderer and install it under
# ~/.local/opt/wallora/engine.
#
# The default mode builds inside a Fedora container, which keeps the host
# clean and makes the build reproducible.  Pass --native to build with the
# host toolchain instead.
#
# Usage:
#   ./scripts/build-engine.sh                  # container build (Fedora host)
#   ./scripts/build-engine.sh --native         # host build
#   ./scripts/build-engine.sh --source DIR     # use an existing checkout
#   ./scripts/build-engine.sh --ref HASH       # pin another upstream commit
#   ./scripts/build-engine.sh --prefix DIR     # install somewhere else
#   ./scripts/build-engine.sh --cef-tarball F  # offline: CEF archive already downloaded
#                                              # (also WPE_CEF_TARBALL=F)
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM="https://github.com/Almamu/linux-wallpaperengine.git"
# Tested upstream revision (2026-10-30).  Update deliberately.
DEFAULT_REF="${WPE_ENGINE_REF:-a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe}"
FEDORA_VERSION="${WPE_FEDORA_VERSION:-$(rpm -E %fedora 2>/dev/null || echo 45)}"
IMAGE="${WPE_BUILD_IMAGE:-wallora-build:${FEDORA_VERSION}}"
# The renderer source is the engine-src folder next to the wallora folder
# (the layout of the full project).  Fall back to the vendor/ location used
# by a standalone checkout.
if [[ -d "$ROOT/../engine-src/src" ]]; then
    DEFAULT_SOURCE="$ROOT/../engine-src"
else
    DEFAULT_SOURCE="$ROOT/vendor/linux-wallpaperengine"
fi
SOURCE="${WPE_ENGINE_SRC:-$DEFAULT_SOURCE}"
PREFIX="${WPE_ENGINE_PREFIX:-$HOME/.local/opt/wallora/engine}"
REF="$DEFAULT_REF"
MODE="container"
JOBS="$(nproc 2>/dev/null || echo 4)"
INSTALL=1
CLEAN=0
# Local CEF archive (cef_binary_<version>_<platform>.tar.bz2): makes the build run without the network.
CEF_TARBALL="${WPE_CEF_TARBALL:-}"

# need_arg OPTION [VALUE]: an option that takes a value must not be the last argument.
need_arg() {
    [[ $# -ge 2 ]] || { echo "$1 requires an argument" >&2; exit 2; }
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --native) MODE="native" ;;
        --container) MODE="container" ;;
        --source) need_arg "$@"; SOURCE="$2"; shift ;;
        --ref) need_arg "$@"; REF="$2"; shift ;;
        --prefix) need_arg "$@"; PREFIX="$2"; shift ;;
        --jobs|-j) need_arg "$@"; JOBS="$2"; shift ;;
        --no-install) INSTALL=0 ;;
        --clean) CLEAN=1 ;;
        --cef-tarball) need_arg "$@"; CEF_TARBALL="$2"; shift ;;
        --help|-h)
            sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m warning:\033[0m %s\n' "$*" >&2; }

need() {
    command -v "$1" >/dev/null 2>&1 || { echo "Missing required command: $1" >&2; exit 1; }
}

# shellcheck source=lib/engine_source.sh
source "$ROOT/scripts/lib/engine_source.sh"

build_native() {
    need cmake
    need gcc
    need g++
    say "Configuring native build"
    if [[ "$CLEAN" == "1" ]]; then rm -rf "$SOURCE/build"; fi
    stage_cef
    cmake -S "$SOURCE" -B "$SOURCE/build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
    say "Building with $JOBS jobs"
    cmake --build "$SOURCE/build" -j "$JOBS"
}

build_container() {
    if command -v podman >/dev/null 2>&1; then
        RUNTIME="podman"
    elif command -v docker >/dev/null 2>&1; then
        RUNTIME="docker"
    else
        echo "Neither podman nor docker is available. Install one or use --native." >&2
        exit 1
    fi

    if ! $RUNTIME image exists "$IMAGE" >/dev/null 2>&1; then
        say "Building build environment image $IMAGE (this downloads CEF later)"
        $RUNTIME build -t "$IMAGE" -f "$ROOT/packaging/container/Containerfile" "$ROOT/packaging/container"
    fi

    local user_args=()
    if [[ "$RUNTIME" == "podman" ]] && [[ "$(id -u)" != "0" ]]; then
        user_args=(--userns=keep-id --security-opt label=disable)
    fi

    say "Configuring and building inside $RUNTIME"
    if [[ "$CLEAN" == "1" ]]; then rm -rf "$SOURCE/build"; fi
    stage_cef
    $RUNTIME run --rm -i "${user_args[@]}" \
        -v "$SOURCE":/work:Z \
        -w /work \
        -e "CMAKE_BUILD_PARALLEL_LEVEL=$JOBS" \
        "$IMAGE" \
        bash -lc '
            set -euo pipefail
            if [ ! -f build/CMakeCache.txt ]; then
                cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
            fi
            cmake --build build -j"${CMAKE_BUILD_PARALLEL_LEVEL}"
        '
}

install_engine() {
    local output="$SOURCE/build/output"
    local libdir="$SOURCE/build/lib"
    if [[ ! -x "$output/linux-wallpaperengine" ]]; then
        echo "Build did not produce $output/linux-wallpaperengine" >&2
        exit 1
    fi
    if [[ ! -f "$output/libcef.so" ]]; then
        warn "build/output/libcef.so is missing; web wallpapers will not work"
    fi
    say "Installing renderer to $PREFIX"
    # Build the new copy next to the old one, then swap: a failed copy never leaves
    # a mix of old and new files in $PREFIX.
    local staging="${PREFIX%/}.new" old="${PREFIX%/}.old"
    rm -rf "$staging"
    mkdir -p "$staging"
    cp -a "$output/." "$staging/"
    # kissfft is linked with an absolute build runpath, so ship it next to the
    # binary and prepend the directory to LD_LIBRARY_PATH (done by wallora).
    if [[ -d "$libdir" ]]; then
        cp -a "$libdir"/libkissfft* "$staging/" 2>/dev/null || true
    fi
    chmod +x "$staging/linux-wallpaperengine" 2>/dev/null || true
    # Drop the absolute build runpath from the wrapper if patchelf exists;
    # LD_LIBRARY_PATH is the portable fallback.
    if command -v patchelf >/dev/null 2>&1; then
        patchelf --set-rpath '$ORIGIN' "$staging/linux-wallpaperengine" 2>/dev/null || true
        patchelf --set-rpath '$ORIGIN' "$staging/liblinux-wallpaperengine-lib.so" 2>/dev/null || true
    fi
    rm -rf "$old"
    if [[ -e "$PREFIX" ]]; then mv "$PREFIX" "$old"; fi
    mkdir -p "$(dirname "$PREFIX")"
    mv "$staging" "$PREFIX"
    rm -rf "$old"
    say "Renderer installed: $PREFIX/linux-wallpaperengine"
}

prepare_source
if [[ "$MODE" == "native" ]]; then
    build_native
else
    build_container
fi
if [[ "$INSTALL" == "1" ]]; then
    install_engine
fi

say "Done."
say "Set engine.binary in ~/.config/wallora/config.json only if auto-detection fails."
